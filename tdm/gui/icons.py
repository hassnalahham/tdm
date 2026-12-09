"""TDM's own icon set, drawn with QPainter (no external artwork)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from tdm.gui import theme

TEAL = QColor(theme.ACCENT)
RED = QColor("#C62828")
GREEN = QColor("#2E9E3E")
AMBER = QColor("#D99100")
_cache: dict[tuple, QIcon] = {}


def _glyph() -> QColor:
    return QColor(theme.colors()["glyph"])


def _canvas(size: int) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 32.0, size / 32.0)  # draw on a 32x32 grid
    return pm, p


def _poly(*pts) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in pts])


# ------------------------------------------------------------- toolbar glyphs
def _add(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(TEAL)
    p.drawEllipse(QRectF(3, 3, 26, 26))
    p.setBrush(QColor("white"))
    p.drawRect(QRectF(14, 8, 4, 16))
    p.drawRect(QRectF(8, 14, 16, 4))


def _resume(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(TEAL)
    p.drawPolygon(_poly((8, 5), (27, 16), (8, 27)))


def _stop(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_glyph())
    p.drawRoundedRect(QRectF(7, 7, 18, 18), 2, 2)


def _stop_all(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_glyph().lighter(160) if not theme.is_dark() else _glyph().darker(150))
    p.drawRoundedRect(QRectF(11, 4, 17, 17), 2, 2)
    p.setBrush(_glyph())
    p.drawRoundedRect(QRectF(4, 11, 17, 17), 2, 2)


def _trash(p, check=False):
    pen = QPen(_glyph(), 2.2)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(6, 8), QPointF(26, 8))
    p.drawLine(QPointF(13, 8), QPointF(13, 5))
    p.drawLine(QPointF(13, 5), QPointF(19, 5))
    p.drawLine(QPointF(19, 5), QPointF(19, 8))
    p.drawPolygon(_poly((8, 8), (10, 28), (22, 28), (24, 8)))
    for x in (13, 16, 19):
        p.drawLine(QPointF(x, 12), QPointF(x, 24))
    if check:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(GREEN)
        p.drawEllipse(QRectF(17, 17, 14, 14))
        pen = QPen(QColor("white"), 2.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawPolyline(_poly((20.5, 24), (23.5, 27), (28, 21)))


def _gear(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_glyph())
    path = QPainterPath()
    teeth = 8
    for i in range(teeth * 2):
        a = math.pi * 2 * i / (teeth * 2)
        r = 13 if i % 2 == 0 else 10.5
        for da in (-0.17, 0.17):
            pt = QPointF(16 + r * math.cos(a + da), 16 + r * math.sin(a + da))
            path.lineTo(pt) if path.elementCount() else path.moveTo(pt)
    path.closeSubpath()
    hole = QPainterPath()
    hole.addEllipse(QPointF(16, 16), 4.5, 4.5)
    p.drawPath(path.subtracted(hole))


def _clock(p):
    p.setPen(QPen(_glyph(), 2.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(4, 4, 24, 24))
    pen = QPen(TEAL, 2.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(16, 16), QPointF(16, 8.5))
    p.drawLine(QPointF(16, 16), QPointF(21.5, 19))


def _start_queue(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(TEAL)
    p.drawPolygon(_poly((3, 7), (16, 16), (3, 25)))
    p.drawPolygon(_poly((15, 7), (28, 16), (15, 25)))


def _stop_queue(p):
    pen = QPen(_glyph(), 2.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    for y in (8, 14, 20):
        p.drawLine(QPointF(4, y), QPointF(18, y))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(RED)
    p.drawRoundedRect(QRectF(17, 17, 12, 12), 2, 2)


def _folder(p, color=AMBER):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color.darker(115))
    p.drawRoundedRect(QRectF(3, 7, 12, 6), 1.5, 1.5)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(3, 10, 26, 17), 2, 2)


def _queue(p):
    p.setPen(Qt.PenStyle.NoPen)
    for i, y in enumerate((6, 13, 20)):
        p.setBrush(TEAL if i == 0 else _glyph())
        p.drawRoundedRect(QRectF(5, y, 22, 5), 1.5, 1.5)


def _compressed(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#B07A2A"))
    p.drawRect(QRectF(5, 6, 22, 21))
    p.setBrush(QColor("#E3B261"))
    p.drawRect(QRectF(5, 6, 22, 6))
    p.setBrush(_glyph())
    p.drawRect(QRectF(14, 6, 4, 14))


def _document(p):
    p.setPen(QPen(_glyph(), 1.8))
    p.setBrush(QColor("white"))
    p.drawPolygon(_poly((7, 3), (20, 3), (26, 9), (26, 29), (7, 29)))
    p.setPen(QPen(TEAL, 1.8))
    for y in (13, 17, 21, 25):
        p.drawLine(QPointF(11, y), QPointF(22, y))


def _music(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#7B4FC2"))
    p.drawEllipse(QRectF(5, 20, 9, 7))
    p.drawEllipse(QRectF(17, 17, 9, 7))
    p.drawRect(QRectF(12, 6, 2.5, 18))
    p.drawRect(QRectF(24, 4, 2.5, 17))
    p.drawPolygon(_poly((12, 6), (26.5, 3), (26.5, 8), (12, 11)))


def _program(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#4A90D9"))
    p.drawEllipse(QRectF(3, 3, 26, 26))
    p.setBrush(QColor("white"))
    p.drawEllipse(QRectF(12, 12, 8, 8))
    p.setBrush(QColor("#4A90D9"))
    p.drawEllipse(QRectF(14.5, 14.5, 3, 3))


def _video(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#2D3A45"))
    p.drawRoundedRect(QRectF(3, 6, 26, 20), 2, 2)
    p.setBrush(QColor("white"))
    for x in (5, 11, 17, 23):
        p.drawRect(QRectF(x, 8, 3, 2.5))
        p.drawRect(QRectF(x, 21.5, 3, 2.5))
    p.setBrush(TEAL)
    p.drawPolygon(_poly((13, 12), (20, 16), (13, 20)))


def _general(p):
    _folder(p, QColor("#8FA3AD"))


def _download_arrow(p, color=QColor("white")):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRect(QRectF(13, 4, 6, 11))
    p.drawPolygon(_poly((7, 14), (25, 14), (16, 24)))


_DRAW = {
    "add": _add, "resume": _resume, "stop": _stop, "stop_all": _stop_all,
    "delete": _trash, "delete_completed": lambda p: _trash(p, True),
    "options": _gear, "scheduler": _clock, "start_queue": _start_queue, "stop_queue": _stop_queue,
    "folder": _folder, "queue": _queue,
    "Compressed": _compressed, "Documents": _document, "Music": _music,
    "Programs": _program, "Video": _video, "General": _general,
}


def icon(name: str) -> QIcon:
    key = (name, theme.current())
    if key not in _cache:
        ic = QIcon()
        draw = _DRAW.get(name, _general)
        for size in (16, 24, 32, 48):
            pm, p = _canvas(size)
            draw(p)
            p.end()
            ic.addPixmap(pm)
        _cache[key] = ic
    return _cache[key]


def clear_cache() -> None:
    _cache.clear()


# ------------------------------------------------------------------ app icon
def app_pixmap(size: int = 64, progress: float | None = None) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 64.0
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(TEAL)
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 13, 13)
    p.setBrush(QColor("white"))
    p.drawRect(QRectF(27, 8, 10, 17))
    p.drawPolygon(_poly((17, 23), (47, 23), (32, 38)))
    font = QFont("Segoe UI", 1)
    font.setPixelSize(17)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(QRectF(0, 38, 64, 22), Qt.AlignmentFlag.AlignCenter, "TDM")
    if progress is not None:
        pen = QPen(QColor(theme.ACCENT_BRIGHT), 6)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(QPen(QColor(0, 0, 0, 90), 6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(5, 5, 54, 54))
        p.setPen(pen)
        p.drawArc(QRectF(5, 5, 54, 54), 90 * 16, int(-360 * 16 * max(0.02, min(1.0, progress))))
    p.end()
    return pm


def app_icon() -> QIcon:
    ic = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(app_pixmap(size))
    return ic
