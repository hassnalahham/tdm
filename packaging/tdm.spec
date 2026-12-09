# PyInstaller spec: builds TDM.exe (windowed app) and tdm-host.exe (console native messaging host)
# into one folder.   pyinstaller packaging/tdm.spec --noconfirm
# Do not enable UPX: packed executables are often flagged by antivirus software.

from pathlib import Path

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "packaging" / "tdm.ico")

app = Analysis(
    [str(ROOT / "packaging" / "entry_app.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "README.md"), ".")],
    hiddenimports=["keyring.backends.Windows"],
    excludes=["tkinter", "pytest"],
)
host = Analysis(
    [str(ROOT / "packaging" / "entry_host.py")],
    pathex=[str(ROOT)],
    excludes=["PySide6", "tkinter", "pytest", "aiohttp"],
)

app_pyz = PYZ(app.pure)
host_pyz = PYZ(host.pure)

app_exe = EXE(
    app_pyz, app.scripts, [], exclude_binaries=True, name="TDM",
    console=False, icon=ICON, upx=False,
)
host_exe = EXE(
    host_pyz, host.scripts, [], exclude_binaries=True, name="tdm-host",
    console=True, icon=ICON, upx=False,
)

COLLECT(
    app_exe, app.binaries, app.datas,
    host_exe, host.binaries, host.datas,
    name="TDM", upx=False,
)
