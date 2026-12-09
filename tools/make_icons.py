"""Render TDM's app icon to the extension PNGs and the Windows .ico.

    python tools/make_icons.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402


def main() -> int:
    app = QGuiApplication([])  # noqa: F841 - needed for QPixmap
    from tdm.gui.icons import app_pixmap

    out = ROOT / "extension" / "icons"
    out.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 48, 128):
        app_pixmap(size).save(str(out / f"icon{size}.png"))
        print(out / f"icon{size}.png")
    ico = ROOT / "packaging" / "tdm.ico"
    ico.parent.mkdir(parents=True, exist_ok=True)
    img: QImage = app_pixmap(256).toImage()
    if img.save(str(ico), "ICO"):
        print(ico)
    else:
        app_pixmap(256).save(str(ico.with_suffix(".png")))
        print("ICO writer unavailable; wrote", ico.with_suffix(".png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
