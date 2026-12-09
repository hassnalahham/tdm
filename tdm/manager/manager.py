"""All downloads: the list, how many run at once, queues, retries and events.

The manager lives in one asyncio event loop. Its methods must be called from that loop
(the GUI uses ``EngineThread.call``); ``snapshot()``, ``live()`` and ``totals()`` are safe to
read from any thread.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shlex
from collections import defaultdict
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path
from typing import Callable

import aiohttp

from tdm import __version__
from tdm.engine.download import Download
from tdm.engine.errors import FileChangedError, LinkExpiredError
from tdm.engine.probe import ProbeResult, probe
from tdm.engine.ratelimit import TokenBucket
from tdm.engine.state import PART_EXT, STATE_EXT
from tdm.engine.worker import RetryPolicy
from tdm.manager.categories import Categories
from tdm.manager.queue import Queues, ordered_members
from tdm.storage import credentials
from tdm.storage.db import Database
from tdm.storage.settings import Settings
from tdm.util import filename_from_url, host_of, sanitize_filename

log = logging.getLogger(__name__)

USER_AGENT = f"Mozilla/5.0 (compatible; TDM/{__version__})"
UNFINISHED = ("queued", "connecting", "downloading", "finishing", "paused", "error", "link_expired")
STARTABLE_IN_QUEUE = ("queued", "paused", "error")
ENDED = ("paused", "complete", "error", "link_expired")

Listener = Callable[[str, dict], None]


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class DownloadManager:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        retry_policy: RetryPolicy | None = None,
        state_interval: float = 2.0,
    ) -> None:
        self.db = db
        self.settings = settings
        self.categories = Categories(settings)
        self.queues = Queues(db)
        self.retry_policy = retry_policy
        self.state_interval = state_interval

        self.items: dict[int, dict] = {}
        for row in db.list_downloads():
            if row["status"] in ("connecting", "downloading", "finishing"):
                row["status"] = "paused"  # app was closed or crashed while downloading
                db.update_download(row["id"], status="paused")
            self.items[row["id"]] = row

        self.downloads: dict[int, Download] = {}
        self.tasks: dict[int, asyncio.Task] = {}
        self.wanted: list[int] = []
        self.running_queues: set[int] = set()
        self.queue_failures: defaultdict[int, int] = defaultdict(int)
        self.held: set[int] = set()  # stopped by the user: running queues skip these
        self.global_limiter = TokenBucket()
        self._listeners: list[Listener] = []
        self._closing = False
        self.apply_settings()

    # ---------------------------------------------------------------- events
    def add_listener(self, fn: Listener) -> None:
        self._listeners.append(fn)

    def _emit(self, event: str, **data) -> None:
        for fn in list(self._listeners):
            try:
                fn(event, data)
            except Exception:
                log.exception("listener failed for %s", event)

    def _update(self, download_id: int, **fields) -> None:
        item = self.items.get(download_id)
        if item is None:
            return
        item.update(fields)
        self.db.update_download(download_id, **fields)
        self._emit("changed", id=download_id)

    # -------------------------------------------------------------- settings
    def apply_settings(self) -> None:
        if self.settings.get("speed_limit_enabled"):
            self.global_limiter.set_rate(int(self.settings.get("speed_limit_kbps")) * 1024)
        else:
            self.global_limiter.set_rate(0)
        self._emit("settings")
        self._pump()

    def set_speed_limiter(self, enabled: bool, kbps: int | None = None) -> None:
        self.settings.set("speed_limit_enabled", bool(enabled))
        if kbps is not None:
            self.settings.set("speed_limit_kbps", int(kbps))
        self.apply_settings()

    def _proxy(self) -> str | None:
        s = self.settings
        if s.get("proxy_mode") != "manual" or s.get("proxy_type") != "http" or not s.get("proxy_host"):
            return None
        auth = ""
        user = s.get("proxy_user")
        if user:
            pw = credentials.get_password("proxy", user) or ""
            auth = f"{user}:{pw}@"
        return f"http://{auth}{s.get('proxy_host')}:{s.get('proxy_port')}"

    def session_factory(self) -> aiohttp.ClientSession:
        s = self.settings
        connector = None
        if s.get("proxy_mode") == "manual" and s.get("proxy_type") == "socks5" and s.get("proxy_host"):
            try:
                from aiohttp_socks import ProxyConnector

                user = s.get("proxy_user") or None
                connector = ProxyConnector.from_url(
                    f"socks5://{s.get('proxy_host')}:{s.get('proxy_port')}",
                    username=user,
                    password=credentials.get_password("proxy", user) if user else None,
                    limit=0,
                )
            except ImportError:
                log.warning("SOCKS proxy needs the aiohttp-socks package; connecting directly")
        if connector is None:
            connector = aiohttp.TCPConnector(limit=0, ttl_dns_cache=300)
        return aiohttp.ClientSession(
            connector=connector,
            trust_env=s.get("proxy_mode") == "system",
            headers={"User-Agent": USER_AGENT},
        )

    def _auth_for(self, item: dict) -> aiohttp.BasicAuth | None:
        user = item.get("auth_user")
        if user:
            pw = credentials.get_password(f"download:{item['id']}", user)
            if pw is not None:
                return aiohttp.BasicAuth(user, pw)
        return self.site_auth(item["url"])

    def site_auth(self, url: str) -> aiohttp.BasicAuth | None:
        host = host_of(url)
        for entry in self.settings.get("site_logins") or []:
            pattern = entry.get("pattern", "")
            if pattern and (fnmatch(host, pattern) or fnmatch(url, pattern)):
                pw = credentials.get_password(f"site:{pattern}", entry.get("username", ""))
                if pw is not None:
                    return aiohttp.BasicAuth(entry["username"], pw)
        return None

    # ----------------------------------------------------------------- probe
    async def probe(
        self, url: str, headers: dict | None = None, auth: tuple[str, str] | None = None
    ) -> ProbeResult:
        basic = aiohttp.BasicAuth(*auth) if auth else self.site_auth(url)
        async with self.session_factory() as session:
            return await probe(session, url, headers, proxy=self._proxy(), auth=basic)

    # ------------------------------------------------------------------- add
    def add(
        self,
        url: str,
        *,
        filename: str | None = None,
        save_dir: str | os.PathLike | None = None,
        category: str | None = None,
        description: str = "",
        referrer: str | None = None,
        headers: dict | None = None,
        size: int | None = None,
        resumable: bool | None = None,
        start: bool = True,
        queue_id: int | None = None,
        connections: int | None = None,
        auth: tuple[str, str] | None = None,
        overwrite: bool = False,
    ) -> int:
        filename = sanitize_filename(filename or filename_from_url(url))
        category = category or self.categories.category_for(filename)
        save_dir = str(save_dir or self.categories.folder_for(category))
        headers = {k: v for k, v in (headers or {}).items() if v}
        if referrer:
            headers.setdefault("Referer", referrer)
        row = dict(
            url=url, final_url=url, filename=filename, save_dir=save_dir, category=category,
            size=size, downloaded=0, status="queued",
            resumable=None if resumable is None else int(bool(resumable)),
            queue_id=None, queue_pos=None, description=description or "", referrer=referrer,
            headers=json.dumps(headers), connections=connections, speed_limit=0,
            auth_user=auth[0] if auth else None, added_at=now_str(),
            last_try_at=None, completed_at=None, error=None,
        )
        download_id = self.db.add_download(**row)
        row["id"] = download_id
        if overwrite:
            row["_overwrite"] = True
        self.items[download_id] = row
        if auth:
            credentials.set_password(f"download:{download_id}", auth[0], auth[1])
        self._emit("added", id=download_id)
        if queue_id:
            self.add_to_queue([download_id], queue_id)
        if start:
            self.start(download_id)
        return download_id

    def find_duplicate(self, url: str, path: str | os.PathLike | None = None) -> int | None:
        target = os.path.normcase(os.path.abspath(path)) if path else None
        for item in self.items.values():
            if item["url"] == url:
                return item["id"]
            if target and os.path.normcase(os.path.abspath(Path(item["save_dir"]) / item["filename"])) == target:
                return item["id"]
        return None

    # ------------------------------------------------------------ start/stop
    def start(self, download_id: int) -> None:
        item = self.items.get(download_id)
        if not item or self.is_running(download_id) or item["status"] == "complete":
            return
        # A download still winding down from a pause is queued again; _pump starts it
        # once its old task has finished.
        self.held.discard(download_id)
        if download_id not in self.wanted:
            self.wanted.append(download_id)
        if item["status"] != "queued":
            self._update(download_id, status="queued")
        self._pump()

    def stop(self, download_id: int) -> None:
        self.held.add(download_id)
        if download_id in self.downloads:
            self.downloads[download_id].pause()
        elif download_id in self.wanted:
            self.wanted.remove(download_id)
            self._update(download_id, status="paused")

    def stop_all(self) -> None:
        self.running_queues.clear()
        for download_id in list(self.wanted):
            self.stop(download_id)
        for download_id in list(self.downloads):
            self.stop(download_id)

    def is_running(self, download_id: int) -> bool:
        """True while the download is active. A paused or finished download may still hold its
        task for a moment while it winds down; that no longer counts as running."""
        if download_id not in self.tasks:
            return False
        d = self.downloads.get(download_id)
        return d is None or d.status not in ENDED

    def _pump(self) -> None:
        if self._closing:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return  # not inside the loop yet (constructor); the first start() will pump
        for qid in list(self.running_queues):
            self._fill_queue(qid)
        max_active = max(1, int(self.settings.get("max_active")))
        for download_id in list(self.wanted):
            if len(self.tasks) >= max_active:
                break
            if download_id in self.tasks:
                continue  # still winding down; started when its old task ends
            self.wanted.remove(download_id)
            if download_id in self.items:
                self._launch(download_id)
        self._check_queues_finished()

    def _launch(self, download_id: int) -> None:
        item = self.items[download_id]
        s = self.settings
        host = host_of(item["url"])
        connections = int(item.get("connections") or s.get("max_connections"))
        server_limit = (s.get("server_limits") or {}).get(host)
        if server_limit:
            connections = min(connections, int(server_limit))
        speed = int(item.get("speed_limit") or 0)
        if not speed:
            speed = int((s.get("server_speed_limits") or {}).get(host, 0)) * 1024
        d = Download(
            item["url"],
            dest=Path(item["save_dir"]) / item["filename"],
            connections=connections,
            headers=json.loads(item.get("headers") or "{}"),
            session_factory=self.session_factory,
            limiters=[self.global_limiter],
            speed_limit=speed,
            min_split=int(s.get("min_split_kb")) * 1024,
            retry=self.retry_policy or RetryPolicy(max_retries=int(s.get("max_retries"))),
            state_interval=self.state_interval,
            proxy=self._proxy(),
            auth=self._auth_for(item),
            temp_dir=s.get("temp_dir") or None,
            overwrite=bool(item.pop("_overwrite", False)),
            restart=bool(item.pop("_restart", False)),
            on_status=lambda dl, i=download_id: self._on_status(i, dl),
        )
        self.downloads[download_id] = d
        self._update(download_id, status="connecting", last_try_at=now_str(), error=None)
        self.tasks[download_id] = asyncio.get_running_loop().create_task(self._run(download_id, d))
        self._emit("started", id=download_id)

    def _on_status(self, download_id: int, d: Download) -> None:
        if d.status in ("downloading", "finishing"):
            fields = dict(status=d.status, size=d.size, resumable=int(d.resumable), final_url=d.final_url)
            item = self.items.get(download_id, {})
            if any(item.get(k) != v for k, v in fields.items()):
                self._update(download_id, **fields)

    async def _run(self, download_id: int, d: Download) -> None:
        try:
            path = await d.run()
        except asyncio.CancelledError:
            self._update(download_id, status="paused", downloaded=d.downloaded)
            raise
        except FileChangedError as e:
            self._update(download_id, status="error", error=str(e), downloaded=d.downloaded)
            self.queue_failures[download_id] = 1 << 20  # never auto-retry: needs a restart
            self._emit("file_changed", id=download_id)
        except LinkExpiredError as e:
            self._update(download_id, status="link_expired", error=str(e), downloaded=d.downloaded)
            self.queue_failures[download_id] = 1 << 20
            self._emit("failed", id=download_id, error=str(e))
        except Exception as e:  # network, disk, checksum ...
            log.warning("download %s failed: %s", download_id, e)
            self._update(download_id, status="error", error=str(e) or type(e).__name__, downloaded=d.downloaded)
            self.queue_failures[download_id] += 1
            self._emit("failed", id=download_id, error=str(e) or type(e).__name__)
        else:
            if path is None:
                self._update(download_id, status="paused", downloaded=d.downloaded, size=d.size)
                self._emit("paused", id=download_id)
            else:
                self._update(
                    download_id, status="complete", filename=path.name, save_dir=str(path.parent),
                    size=d.size, downloaded=d.size if d.size is not None else d.downloaded,
                    completed_at=now_str(), error=None,
                )
                self.queue_failures.pop(download_id, None)
                self._emit("complete", id=download_id, path=str(path))
                self._virus_scan(path)
        finally:
            self.tasks.pop(download_id, None)
            self.downloads.pop(download_id, None)
            self._pump()

    def _virus_scan(self, path: Path) -> None:
        cmd = (self.settings.get("virus_scan_cmd") or "").strip()
        if not cmd:
            return
        quoted = f'"{path}"'
        cmd = cmd.replace("%1", quoted).replace("{file}", quoted) if ("%1" in cmd or "{file}" in cmd) else f"{cmd} {quoted}"

        async def scan():
            try:
                proc = await asyncio.create_subprocess_shell(cmd)
                await proc.wait()
            except OSError:
                log.exception("virus scan failed: %s", shlex.quote(cmd))

        asyncio.get_running_loop().create_task(scan())

    # ------------------------------------------------------------ edit/delete
    def _side_files(self, item: dict) -> list[Path]:
        dest = Path(item["save_dir"]) / item["filename"]
        folders = {dest.parent}
        if self.settings.get("temp_dir"):
            folders.add(Path(self.settings.get("temp_dir")))
        return [f / (dest.name + ext) for f in folders for ext in (PART_EXT, STATE_EXT)]

    async def _stop_and_wait(self, ids: list[int]) -> None:
        for i in ids:
            self.stop(i)
        waiting = [self.tasks[i] for i in ids if i in self.tasks]
        if waiting:
            await asyncio.gather(*waiting, return_exceptions=True)

    async def delete(self, ids: list[int], delete_files: bool = False) -> None:
        await self._stop_and_wait(ids)
        for download_id in ids:
            item = self.items.pop(download_id, None)
            if item is None:
                continue
            if download_id in self.wanted:
                self.wanted.remove(download_id)
            for p in self._side_files(item):
                p.unlink(missing_ok=True)
            if delete_files and item["status"] == "complete":
                (Path(item["save_dir"]) / item["filename"]).unlink(missing_ok=True)
            if item.get("auth_user"):
                credentials.delete_password(f"download:{download_id}", item["auth_user"])
            self.db.delete_download(download_id)
            self._emit("removed", id=download_id)
        self._pump()

    async def delete_completed(self) -> None:
        await self.delete([i for i, it in self.items.items() if it["status"] == "complete"])

    async def redownload(self, download_id: int) -> None:
        item = self.items.get(download_id)
        if not item:
            return
        await self._stop_and_wait([download_id])
        for p in self._side_files(item):
            p.unlink(missing_ok=True)
        if item["status"] == "complete":
            item["_overwrite"] = True
        item["_restart"] = True
        self._update(download_id, downloaded=0, status="queued", completed_at=None, error=None)
        self.queue_failures.pop(download_id, None)
        self.start(download_id)

    def update_url(self, download_id: int, url: str, headers: dict | None = None) -> None:
        item = self.items.get(download_id)
        if not item:
            return
        fields: dict = dict(url=url, final_url=url, error=None)
        if headers:
            merged = json.loads(item.get("headers") or "{}")
            merged.update({k: v for k, v in headers.items() if v})
            fields["headers"] = json.dumps(merged)
        if item["status"] in ("link_expired", "error"):
            fields["status"] = "paused"
        self.queue_failures.pop(download_id, None)
        self._update(download_id, **fields)

    def update_fields(self, download_id: int, **fields) -> None:
        allowed = {k: v for k, v in fields.items() if k in ("description", "url", "referrer", "connections")}
        if "url" in allowed:
            allowed["final_url"] = allowed["url"]
        self._update(download_id, **allowed)

    def set_speed_limit(self, download_id: int, bytes_per_sec: int) -> None:
        self._update(download_id, speed_limit=int(bytes_per_sec))
        if download_id in self.downloads:
            self.downloads[download_id].set_speed_limit(bytes_per_sec)

    def move(self, download_id: int, new_path: str | os.PathLike) -> None:
        """Rename and/or move a download that is not running (finished or not)."""
        item = self.items[download_id]
        if download_id in self.tasks:
            raise RuntimeError("Stop the download before moving it")
        new_path = Path(new_path)
        old = Path(item["save_dir"]) / item["filename"]
        new_path.parent.mkdir(parents=True, exist_ok=True)
        if item["status"] == "complete":
            if old.exists():
                os.replace(old, new_path)
        else:
            for ext in (PART_EXT, STATE_EXT):
                src = old.with_name(old.name + ext)
                if src.exists():
                    os.replace(src, new_path.with_name(new_path.name + ext))
        self._update(download_id, filename=new_path.name, save_dir=str(new_path.parent))

    # ---------------------------------------------------------------- queues
    def add_to_queue(self, ids: list[int], queue_id: int) -> None:
        positions = [it.get("queue_pos") or 0 for it in self.items.values() if it.get("queue_id") == queue_id]
        pos = max(positions, default=0) + 1
        for download_id in ids:
            if download_id in self.items:
                self._update(download_id, queue_id=queue_id, queue_pos=pos)
                pos += 1
        self._emit("queues_changed")
        self._pump()

    def remove_from_queue(self, ids: list[int]) -> None:
        for download_id in ids:
            self._update(download_id, queue_id=None, queue_pos=None)
        self._emit("queues_changed")

    def set_queue_order(self, queue_id: int, ids: list[int]) -> None:
        for pos, download_id in enumerate(ids, start=1):
            item = self.items.get(download_id)
            if item and (item.get("queue_id") != queue_id or item.get("queue_pos") != pos):
                self._update(download_id, queue_id=queue_id, queue_pos=pos)
        self._emit("queues_changed")

    def queue_members(self, queue_id: int) -> list[int]:
        return ordered_members(self.items, queue_id)

    def create_queue(self, name: str, **fields) -> int:
        qid = self.queues.create(name, **fields)
        self._emit("queues_changed")
        return qid

    def update_queue(self, queue_id: int, **fields) -> None:
        self.queues.update(queue_id, **fields)
        self._emit("queues_changed")
        self._pump()

    def delete_queue(self, queue_id: int) -> None:
        self.stop_queue(queue_id)
        self.queues.delete(queue_id)
        for item in self.items.values():
            if item.get("queue_id") == queue_id:
                item["queue_id"] = item["queue_pos"] = None
        self._emit("queues_changed")

    def start_queue(self, queue_id: int) -> None:
        if queue_id not in self.queues.items or queue_id in self.running_queues:
            return
        for m in self.queue_members(queue_id):
            self.queue_failures.pop(m, None)
            self.held.discard(m)
        self.running_queues.add(queue_id)
        self._emit("queue_started", id=queue_id)
        self._pump()

    def stop_queue(self, queue_id: int) -> None:
        was_running = queue_id in self.running_queues
        self.running_queues.discard(queue_id)
        for m in self.queue_members(queue_id):
            if m in self.tasks or m in self.wanted:
                self.stop(m)
        if was_running:
            self._emit("queue_stopped", id=queue_id)

    def _queue_candidates(self, queue_id: int) -> list[int]:
        q = self.queues.get(queue_id) or {}
        retries = int(q.get("retries") or 0)
        out = []
        for m in self.queue_members(queue_id):
            item = self.items[m]
            if m in self.tasks or m in self.wanted or m in self.held or item["status"] not in STARTABLE_IN_QUEUE:
                continue
            if item["status"] == "error" and self.queue_failures[m] > retries:
                continue
            out.append(m)
        return out

    def _fill_queue(self, queue_id: int) -> None:
        q = self.queues.get(queue_id)
        if not q:
            self.running_queues.discard(queue_id)
            return
        busy = [m for m in self.queue_members(queue_id) if m in self.tasks or m in self.wanted]
        slots = max(1, int(q.get("max_parallel") or 1)) - len(busy)
        for m in self._queue_candidates(queue_id)[: max(0, slots)]:
            self.wanted.append(m)
            if self.items[m]["status"] != "queued":
                self._update(m, status="queued")

    def _check_queues_finished(self) -> None:
        for qid in list(self.running_queues):
            members = self.queue_members(qid)
            if any(m in self.tasks or m in self.wanted for m in members):
                continue
            if self._queue_candidates(qid):
                continue
            self.running_queues.discard(qid)
            q = self.queues.get(qid) or {}
            self._emit("queue_finished", id=qid, name=q.get("name"), on_complete=q.get("on_complete") or "none")

    # ------------------------------------------------------------- read side
    def snapshot(self) -> list[dict]:
        rows = []
        for download_id, item in list(self.items.items()):
            row = dict(item)
            d = self.downloads.get(download_id)
            if d is not None:
                row["status"] = "connecting" if d.status == "queued" else d.status
                row["downloaded"] = d.downloaded
                if d.size is not None:
                    row["size"] = d.size
                row["speed"] = d.speed
                row["eta"] = d.eta
            else:
                row["speed"] = 0.0
                row["eta"] = None
            row["running"] = self.is_running(download_id)
            rows.append(row)
        return rows

    def live(self, download_id: int) -> dict | None:
        item = self.items.get(download_id)
        if item is None:
            return None
        row = dict(item)
        d = self.downloads.get(download_id)
        row.update(speed=0.0, eta=None, segments=[], connections=[], running=self.is_running(download_id))
        if d is not None:
            row["status"] = "connecting" if d.status == "queued" else d.status
            row["downloaded"] = d.downloaded
            row["size"] = d.size if d.size is not None else item.get("size")
            row["speed"] = d.speed
            row["eta"] = d.eta
            row["resumable"] = int(d.resumable) if d.info else item.get("resumable")
            row["segments"] = [(s.start, s.end, s.done) for s in list(d.segments)]
            row["connections"] = [
                (c.index, c.downloaded, c.info, c.segment.start if c.segment else None)
                for c in list(d.connections)
            ]
        return row

    def totals(self) -> dict:
        counts: defaultdict[str, int] = defaultdict(int)
        for item in list(self.items.values()):
            counts[item["status"]] += 1
        speed = sum(d.speed for d in list(self.downloads.values()))
        return {"counts": dict(counts), "speed": speed, "active": len(self.tasks)}

    # ------------------------------------------------------ import / export
    def export_list(self) -> list[dict]:
        keys = ("url", "filename", "save_dir", "category", "description", "referrer", "size", "status")
        return [{k: it.get(k) for k in keys} for it in self.items.values()]

    def import_list(self, entries: list[dict]) -> int:
        count = 0
        for e in entries:
            if not e.get("url") or self.find_duplicate(e["url"]):
                continue
            self.add(
                e["url"], filename=e.get("filename"), save_dir=e.get("save_dir"),
                category=e.get("category"), description=e.get("description") or "",
                referrer=e.get("referrer"), size=e.get("size"), start=False,
            )
            count += 1
        return count

    # -------------------------------------------------------------- shutdown
    async def shutdown(self) -> None:
        self._closing = True
        for d in list(self.downloads.values()):
            d.pause()
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)
