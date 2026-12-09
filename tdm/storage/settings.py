"""Typed settings with defaults, stored as JSON values in the settings table."""

from __future__ import annotations

import json
import threading
from typing import Any

from tdm.paths import default_download_dir
from tdm.storage.db import Database

DEFAULT_CAPTURE = (
    "3GP 7Z AAC ACE AIF APK ARJ ASF AVI BIN BZ2 DEB DMG EPUB EXE FLAC FLV GZ GZIP ISO "
    "M4A M4V MKV MOV MP3 MP4 MPEG MPG MSI MSU OGG OGV PDF RAR RPM TAR TGZ WAV WEBM WMA WMV XZ Z ZIP"
)

DEFAULT_CATEGORIES = [
    {"name": "Compressed", "extensions": "zip rar 7z gz gzip tar tgz bz2 xz z ace arj iso bin cab", "folder": ""},
    {"name": "Documents", "extensions": "pdf doc docx xls xlsx ppt pptx odt ods odp rtf txt csv epub", "folder": ""},
    {"name": "Music", "extensions": "mp3 wav wma aac flac m4a ogg aif aiff opus", "folder": ""},
    {"name": "Programs", "extensions": "exe msi msu apk deb rpm dmg pkg appimage", "folder": ""},
    {"name": "Video", "extensions": "mp4 mkv avi mov wmv flv webm m4v mpeg mpg 3gp ogv ts", "folder": ""},
]

DEFAULTS: dict[str, Any] = {
    # General
    "launch_on_startup": False,
    "capture_browsers": ["chrome", "edge", "firefox", "opera", "brave"],
    "use_alt_bypass": True,
    "monitor_clipboard": True,
    "show_progress_window": True,
    "show_file_info_dialog": True,
    "minimize_to_tray": True,
    "theme": "light",
    "language": "en",
    # File types
    "capture_extensions": DEFAULT_CAPTURE,
    "capture_exclude_sites": "",
    "capture_min_size_kb": 0,
    # Save to
    "download_dir": str(default_download_dir()),
    "temp_dir": "",
    "categories": DEFAULT_CATEGORIES,
    # Downloads
    "show_complete_dialog": True,
    "complete_dialog_autoclose": 30,
    "duplicate_action": "ask",  # ask | number | overwrite | resume
    "start_immediately": True,
    "virus_scan_cmd": "",
    # Connection
    "max_connections": 8,
    "max_active": 4,
    "server_limits": {},  # host -> max connections
    "timeout": 30,
    "max_retries": 10,
    "min_split_kb": 1024,
    # Speed limiter
    "speed_limit_enabled": False,
    "speed_limit_kbps": 500,
    "server_speed_limits": {},  # host -> KB/s
    # Proxy
    "proxy_mode": "none",  # none | system | manual
    "proxy_type": "http",  # http | socks5
    "proxy_host": "",
    "proxy_port": 8080,
    "proxy_user": "",
    # Site logins: [{"pattern": "*.example.com", "username": "me"}]; passwords in the OS keyring
    "site_logins": [],
    # Sounds
    "sounds_enabled": False,
    "sound_complete": "",
    "sound_failed": "",
    "sound_queue": "",
    # Window / misc
    "window_geometry": "",
    "window_state": "",
    "hidden_columns": ["Last Try Date", "Description", "Save To"],
    "show_categories": True,
    "toolbar_large": True,
    "toolbar_labels": True,
    # Updates (GitHub Releases); the access token for a private repo lives in the keyring
    "update_check": True,
    "update_auto_install": True,
    "update_repo": "hassnalahham/tdm",
    "update_last_check": 0,
    "native_host_extension_ids": [],
}


class Settings:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._lock = threading.Lock()
        self._cache: dict[str, Any] = {}
        for key, raw in db.all_settings().items():
            try:
                self._cache[key] = json.loads(raw)
            except ValueError:
                continue

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        if key in DEFAULTS:
            value = DEFAULTS[key]
            return json.loads(json.dumps(value))  # fresh copy of mutable defaults
        return default

    def __getitem__(self, key: str) -> Any:
        return self.get(key)

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._cache[key] = value
        self.db.set_setting(key, json.dumps(value))

    def update(self, values: dict[str, Any]) -> None:
        for k, v in values.items():
            self.set(k, v)

    def capture_extensions(self) -> set[str]:
        return {e.strip(". ").lower() for e in str(self.get("capture_extensions")).split() if e.strip()}
