"""Well-known locations. ``TDM_HOME`` overrides the data folder (used by tests)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def app_dir() -> Path:
    override = os.environ.get("TDM_HOME")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        path = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "TDM"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "TDM"
    else:
        path = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "tdm"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return app_dir() / "tdm.db"


def ipc_file() -> Path:
    return app_dir() / "ipc.json"


def log_dir() -> Path:
    path = app_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_download_dir() -> Path:
    return Path.home() / "Downloads" / "TDM"
