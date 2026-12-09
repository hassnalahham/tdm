"""Start TDM with the operating system."""

from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "TDM"


def command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else exe}" -m tdm gui --minimized'


def set_enabled(enabled: bool) -> None:
    if sys.platform == "win32":
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        try:
            if enabled:
                winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE)
                except FileNotFoundError:
                    pass
        finally:
            winreg.CloseKey(key)
    elif sys.platform.startswith("linux"):
        path = Path.home() / ".config" / "autostart" / "tdm.desktop"
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"[Desktop Entry]\nType=Application\nName=TDM\nExec={command()}\n", encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
