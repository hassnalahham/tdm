"""Native messaging host (``tdm-host``) and its registration for Chrome, Edge and Firefox.

The browser starts this program and talks to it over stdin/stdout with length-prefixed JSON.
Each message is forwarded to the running TDM app through the local IPC server; if the app is
not running it is launched first.
"""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import BinaryIO

from tdm.integration.ipc import send_message
from tdm.paths import app_dir

HOST_NAME = "com.tdm.host"
FIREFOX_EXTENSION_ID = "tdm@tdm.local"
MAX_MESSAGE = 1024 * 1024

REGISTRY_KEYS = {
    "chrome": r"Software\Google\Chrome\NativeMessagingHosts",
    "edge": r"Software\Microsoft\Edge\NativeMessagingHosts",
    "chromium": r"Software\Chromium\NativeMessagingHosts",
    "firefox": r"Software\Mozilla\NativeMessagingHosts",
}


# ------------------------------------------------------------------ protocol
def read_message(stream: BinaryIO) -> dict | None:
    raw = stream.read(4)
    if len(raw) < 4:
        return None
    (length,) = struct.unpack("<I", raw)
    if length > MAX_MESSAGE:
        raise ValueError("message too large")
    data = stream.read(length)
    return json.loads(data.decode("utf-8"))


def write_message(stream: BinaryIO, msg: dict) -> None:
    data = json.dumps(msg).encode("utf-8")
    stream.write(struct.pack("<I", len(data)))
    stream.write(data)
    stream.flush()


# ------------------------------------------------------------------ forwarding
def launch_app() -> None:
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).with_name("TDM.exe")
        cmd = [str(exe), "--minimized"]
    else:
        python = Path(sys.executable)
        pythonw = python.with_name("pythonw.exe")
        cmd = [str(pythonw if pythonw.exists() else python), "-m", "tdm", "gui", "--minimized"]
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(cmd, creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def forward(msg: dict, start_timeout: float = 15.0) -> dict:
    try:
        return send_message(msg)
    except ConnectionError:
        if msg.get("action") == "ping":
            return {"ok": False, "error": "TDM is not running"}
    launch_app()
    deadline = time.monotonic() + start_timeout
    while time.monotonic() < deadline:
        time.sleep(0.5)
        try:
            return send_message(msg)
        except ConnectionError:
            continue
    return {"ok": False, "error": "Could not start TDM"}


def main() -> int:
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    while True:
        try:
            msg = read_message(stdin)
        except (ValueError, OSError) as e:
            write_message(stdout, {"ok": False, "error": str(e)})
            return 1
        if msg is None:
            return 0
        try:
            reply = forward(msg)
        except Exception as e:  # pragma: no cover
            reply = {"ok": False, "error": str(e)}
        write_message(stdout, reply)


# ------------------------------------------------------------------ install
def host_command_path() -> Path:
    """The executable the browser runs. When not frozen, write a small launcher script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).with_name("tdm-host.exe")
    folder = app_dir()
    root = Path(__file__).resolve().parents[2]
    if sys.platform == "win32":
        path = folder / "tdm-host.bat"
        path.write_text(
            f'@echo off\r\nset "PYTHONPATH={root}"\r\n"{sys.executable}" -m tdm.integration.host %*\r\n',
            encoding="utf-8",
        )
    else:
        path = folder / "tdm-host.sh"
        path.write_text(
            f'#!/bin/sh\nPYTHONPATH="{root}" exec "{sys.executable}" -m tdm.integration.host "$@"\n',
            encoding="utf-8",
        )
        path.chmod(0o755)
    return path


def manifests(extension_ids: list[str]) -> dict[str, dict]:
    path = str(host_command_path())
    base = {"name": HOST_NAME, "description": "TDM native messaging host", "path": path, "type": "stdio"}
    return {
        "chromium": {**base, "allowed_origins": [f"chrome-extension://{i}/" for i in extension_ids]},
        "firefox": {**base, "allowed_extensions": [FIREFOX_EXTENSION_ID]},
    }


def _unix_manifest_dirs() -> dict[str, list[Path]]:
    home = Path.home()
    if sys.platform == "darwin":
        lib = home / "Library" / "Application Support"
        return {
            "chromium": [lib / "Google/Chrome/NativeMessagingHosts", lib / "Microsoft Edge/NativeMessagingHosts",
                         lib / "Chromium/NativeMessagingHosts", lib / "BraveSoftware/Brave-Browser/NativeMessagingHosts"],
            "firefox": [lib / "Mozilla/NativeMessagingHosts"],
        }
    cfg = home / ".config"
    return {
        "chromium": [cfg / "google-chrome/NativeMessagingHosts", cfg / "microsoft-edge/NativeMessagingHosts",
                     cfg / "chromium/NativeMessagingHosts", cfg / "BraveSoftware/Brave-Browser/NativeMessagingHosts"],
        "firefox": [home / ".mozilla/native-messaging-hosts"],
    }


def install(extension_ids: list[str]) -> list[str]:
    """Register the host for every supported browser. Returns what was written."""
    done = []
    data = manifests(extension_ids)
    if sys.platform == "win32":
        import winreg

        for kind in ("chromium", "firefox"):
            mpath = app_dir() / f"{HOST_NAME}.{kind}.json"
            mpath.write_text(json.dumps(data[kind], indent=2), encoding="utf-8")
            browsers = ["firefox"] if kind == "firefox" else ["chrome", "edge", "chromium"]
            for b in browsers:
                key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{REGISTRY_KEYS[b]}\{HOST_NAME}")
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(mpath))
                winreg.CloseKey(key)
                done.append(f"{b}: HKCU\\{REGISTRY_KEYS[b]}\\{HOST_NAME} -> {mpath}")
    else:
        for kind, dirs in _unix_manifest_dirs().items():
            for d in dirs:
                d.mkdir(parents=True, exist_ok=True)
                p = d / f"{HOST_NAME}.json"
                p.write_text(json.dumps(data[kind], indent=2), encoding="utf-8")
                done.append(str(p))
    return done


def uninstall() -> None:
    if sys.platform == "win32":
        import winreg

        for key in REGISTRY_KEYS.values():
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{key}\{HOST_NAME}")
            except OSError:
                pass
    else:
        for dirs in _unix_manifest_dirs().values():
            for d in dirs:
                (d / f"{HOST_NAME}.json").unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
