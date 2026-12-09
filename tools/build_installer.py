"""Build the Windows installer: dist/TDM (PyInstaller) -> packaging/Output/TDM-Setup-<version>.exe

    python tools/build_installer.py

Needs PyInstaller (pip install -e .[dev]) and Inno Setup 6 (winget install JRSoftware.InnoSetup).
Set SIGN_PFX and SIGN_PFX_PASSWORD to also sign the executables with signtool.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tdm import __version__  # noqa: E402


def find_iscc() -> str:
    found = shutil.which("iscc")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            p = Path(base) / "Inno Setup 6" / "ISCC.exe"
            if p.exists():
                return str(p)
    sys.exit("Inno Setup 6 not found. Install it with: winget install JRSoftware.InnoSetup")


def sign(*files: Path) -> None:
    pfx, password = os.environ.get("SIGN_PFX"), os.environ.get("SIGN_PFX_PASSWORD", "")
    if not pfx:
        return
    signtool = shutil.which("signtool") or sys.exit("SIGN_PFX is set but signtool.exe was not found")
    for f in files:
        subprocess.run([signtool, "sign", "/f", pfx, "/p", password, "/fd", "SHA256",
                        "/tr", "http://timestamp.digicert.com", "/td", "SHA256", str(f)], check=True)


def main() -> int:
    print(f"Building TDM {__version__}")
    subprocess.run([sys.executable, "-m", "PyInstaller", str(ROOT / "packaging" / "tdm.spec"), "--noconfirm",
                    "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build")], check=True, cwd=ROOT)
    sign(ROOT / "dist" / "TDM" / "TDM.exe", ROOT / "dist" / "TDM" / "tdm-host.exe")
    subprocess.run([find_iscc(), f"/DAppVersion={__version__}", str(ROOT / "packaging" / "installer.iss")],
                   check=True, cwd=ROOT)
    setup = ROOT / "packaging" / "Output" / f"TDM-Setup-{__version__}.exe"
    sign(setup)
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    (setup.parent / "SHA256SUMS.txt").write_text(f"{digest}  {setup.name}\n", encoding="utf-8")
    print(f"\nInstaller: {setup}\nSHA-256:   {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
