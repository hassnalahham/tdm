"""SegmentBar: where each connection started and how far it got."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from tdm.gui import theme
from tdm.util import format_size


class SegmentBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.size_total: int | None = None
        self.segments: list[tuple[int, int, int]] = []
        self.owners: dict[int, int] = {}  # segment start -> connection number
        self.setMinimumHeight(18)
        self.setMouseTracking(True)

    def sizeHint(self) -> QSize:
        return QSize(400, 18)

    def set_data(self, size: int | None, segments: list[tuple[int, int, int]], connections=()) -> None:
        self.size_total = size
        self.segments = sorted(segments)
        self.owners = {c[3]: c[0] for c in connections if c[3] is not None}
        self.update()

    def _x(self, pos: int, width: float) -> float:
        return pos / self.size_total * width if self.size_total else 0.0

    def paintEvent(self, event) -> None:
        c = theme.colors()
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillRect(rect, QColor(c["pending"]))
        w = rect.width()
        if self.size_total:
            for start, end, done in self.segments:
                x0 = rect.left() + self._x(start, w)
                x1 = rect.left() + self._x(start + done, w)
                if x1 > x0:
                    p.fillRect(QRectF(x0, rect.top(), x1 - x0, rect.height()), QColor(theme.ACCENT))
                if start + done <= end:  # still writing: bright edge
                    p.fillRect(QRectF(max(rect.left(), x1 - 1), rect.top(), 2, rect.height()),
                               QColor(theme.ACCENT_BRIGHT))
                p.setPen(QPen(QColor(c["border"]), 1))
                p.drawLine(int(x0), int(rect.top()), int(x0), int(rect.top() + 3))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(rect)
        p.end()

    def mouseMoveEvent(self, event) -> None:
        if not self.size_total:
            return
        pos = event.position().x() / max(1, self.width()) * self.size_total
        for start, end, done in self.segments:
            if start <= pos <= end:
                n = self.owners.get(start)
                who = f"Connection {n}" if n else "Waiting"
                text = f"{who} · {format_size(done)} of {format_size(end - start + 1)}"
                QToolTip.showText(event.globalPosition().toPoint(), text, self)
                return
        QToolTip.hideText()
