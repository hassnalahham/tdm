"""SQLite storage for the download list, queues and settings."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

MAIN_QUEUE = 1
SYNC_QUEUE = 2

MIGRATIONS: list[list[str]] = [
    # v1 — schema from the project plan, plus queue position / per-download options.
    [
        """CREATE TABLE downloads (
            id INTEGER PRIMARY KEY,
            url TEXT NOT NULL,
            final_url TEXT,
            filename TEXT NOT NULL,
            save_dir TEXT NOT NULL,
            category TEXT,
            size INTEGER,
            downloaded INTEGER DEFAULT 0,
            status TEXT,
            resumable INTEGER,
            queue_id INTEGER,
            queue_pos INTEGER,
            description TEXT,
            referrer TEXT,
            headers TEXT,
            connections INTEGER,
            speed_limit INTEGER DEFAULT 0,
            auth_user TEXT,
            added_at TEXT,
            last_try_at TEXT,
            completed_at TEXT,
            error TEXT
        )""",
        """CREATE TABLE queues (
            id INTEGER PRIMARY KEY,
            name TEXT,
            max_parallel INTEGER DEFAULT 1,
            start_time TEXT,
            stop_time TEXT,
            days TEXT,
            on_complete TEXT DEFAULT 'none',
            mode TEXT DEFAULT 'daily',
            retries INTEGER DEFAULT 10,
            start_enabled INTEGER DEFAULT 0,
            stop_enabled INTEGER DEFAULT 0
        )""",
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)",
        "INSERT INTO queues (id, name, max_parallel, days) VALUES (1, 'Main queue', 1, 'Mon,Tue,Wed,Thu,Fri,Sat,Sun')",
        "INSERT INTO queues (id, name, max_parallel, days) VALUES (2, 'Synchronization queue', 1, 'Mon,Tue,Wed,Thu,Fri,Sat,Sun')",
    ],
]

DOWNLOAD_COLUMNS = {
    "url", "final_url", "filename", "save_dir", "category", "size", "downloaded", "status",
    "resumable", "queue_id", "queue_pos", "description", "referrer", "headers", "connections",
    "speed_limit", "auth_user", "added_at", "last_try_at", "completed_at", "error",
}
QUEUE_COLUMNS = {
    "name", "max_parallel", "start_time", "stop_time", "days", "on_complete", "mode",
    "retries", "start_enabled", "stop_enabled",
}


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._conn.execute("PRAGMA journal_mode=WAL")
        self.migrate()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _exec(self, sql: str, params=()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def migrate(self) -> None:
        with self._lock:
            version = self._conn.execute("PRAGMA user_version").fetchone()[0]
            for i, steps in enumerate(MIGRATIONS[version:], start=version + 1):
                self._conn.execute("BEGIN")
                try:
                    for sql in steps:
                        self._conn.execute(sql)
                    self._conn.execute(f"PRAGMA user_version = {i}")
                    self._conn.execute("COMMIT")
                except Exception:
                    self._conn.execute("ROLLBACK")
                    raise

    @property
    def version(self) -> int:
        return self._exec("PRAGMA user_version").fetchone()[0]

    # ------------------------------------------------------------- downloads
    def add_download(self, **fields) -> int:
        cols = [k for k in fields if k in DOWNLOAD_COLUMNS]
        sql = f"INSERT INTO downloads ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
        return self._exec(sql, [fields[c] for c in cols]).lastrowid

    def update_download(self, download_id: int, **fields) -> None:
        cols = [k for k in fields if k in DOWNLOAD_COLUMNS]
        if not cols:
            return
        sql = f"UPDATE downloads SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?"
        self._exec(sql, [fields[c] for c in cols] + [download_id])

    def delete_download(self, download_id: int) -> None:
        self._exec("DELETE FROM downloads WHERE id = ?", (download_id,))

    def get_download(self, download_id: int) -> dict | None:
        row = self._exec("SELECT * FROM downloads WHERE id = ?", (download_id,)).fetchone()
        return dict(row) if row else None

    def list_downloads(self) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT * FROM downloads ORDER BY id")]

    # ---------------------------------------------------------------- queues
    def list_queues(self) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT * FROM queues ORDER BY id")]

    def add_queue(self, name: str, **fields) -> int:
        fields["name"] = name
        cols = [k for k in fields if k in QUEUE_COLUMNS]
        sql = f"INSERT INTO queues ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
        return self._exec(sql, [fields[c] for c in cols]).lastrowid

    def update_queue(self, queue_id: int, **fields) -> None:
        cols = [k for k in fields if k in QUEUE_COLUMNS]
        if cols:
            sql = f"UPDATE queues SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?"
            self._exec(sql, [fields[c] for c in cols] + [queue_id])

    def delete_queue(self, queue_id: int) -> None:
        with self._lock:
            self._exec("UPDATE downloads SET queue_id = NULL, queue_pos = NULL WHERE queue_id = ?", (queue_id,))
            self._exec("DELETE FROM queues WHERE id = ?", (queue_id,))

    # -------------------------------------------------------------- settings
    def get_setting(self, key: str) -> str | None:
        row = self._exec("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_setting(self, key: str, value: str) -> None:
        self._exec(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def all_settings(self) -> dict[str, str]:
        return {r[0]: r[1] for r in self._exec("SELECT key, value FROM settings")}
