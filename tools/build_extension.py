"""Build the browser extension packages.

    python tools/build_extension.py

Creates extension/dist/chrome/ (load unpacked in Chrome/Edge/Opera/Brave),
extension/dist/firefox/ and a .zip of each.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "extension"
DIST = SRC / "dist"
FILES = ["background.js", "content.js", "popup.html", "popup.js", "icons"]


def build(target: str, manifest: str) -> Path:
    out = DIST / target
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in FILES:
        src = SRC / name
        if src.is_dir():
            shutil.copytree(src, out / name)
        else:
            shutil.copy2(src, out / name)
    shutil.copy2(SRC / manifest, out / "manifest.json")
    archive = DIST / f"tdm-{target}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    return archive


def main() -> int:
    if not (SRC / "icons" / "icon16.png").exists():
        raise SystemExit("Icons missing: run  python tools/make_icons.py  first")
    for target, manifest in (("chrome", "manifest.json"), ("firefox", "manifest.firefox.json")):
        print(build(target, manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
