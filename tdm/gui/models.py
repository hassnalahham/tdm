"""The download list model, its category/queue filter and the status cell painter."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import (
    QAbstractTableModel,
    QFileInfo,
    QModelIndex,
    QRectF,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import QFileIconProvider, QStyledItemDelegate, QStyle

from tdm.gui import icons, theme
from tdm.util import format_eta, format_size, format_speed

COLUMNS = ["File Name", "Size", "Status", "Time left", "Transfer rate", "Last Try Date", "Description", "Save To", "Q"]
SORT_ROLE = Qt.ItemDataRole.UserRole + 1
ROW_ROLE = Qt.ItemDataRole.UserRole + 2
FINISHED = ("complete",)

_icon_provider: QFileIconProvider | None = None
_icon_cache: dict[str, QIcon] = {}


def file_icon(name: str, category: str | None) -> QIcon:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in _icon_cache:
        return _icon_cache[ext]
    global _icon_provider
    if _icon_provider is None:
        _icon_provider = QFileIconProvider()
    ic = _icon_provider.icon(QFileInfo(name)) if ext else QIcon()
    if ic.isNull() or not ic.availableSizes():
        ic = icons.icon(category or "General")
    _icon_cache[ext] = ic
    return ic


def status_text(row: dict) -> str:
    status = row["status"]
    if status == "downloading":
        size = row.get("size")
        if size:
            return f"{min(100.0, row['downloaded'] / size * 100):.2f}%"
        return format_size(row["downloaded"])
    return {
        "queued": "Queued",
        "connecting": "Connecting…",
        "finishing": "Finishing…",
        "paused": "Paused",
        "complete": "Complete",
        "error": "Error",
        "link_expired": "Link expired",
    }.get(status, status.title())


class DownloadModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.rows: list[dict] = []
        self._ids: list[int] = []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section]
        return None

    def set_rows(self, rows: list[dict]) -> bool:
        """Returns True when rows were added/removed (selection must be restored)."""
        ids = [r["id"] for r in rows]
        if ids != self._ids:
            self.beginResetModel()
            self.rows, self._ids = rows, ids
            self.endResetModel()
            return True
        self.rows = rows
        if rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(rows) - 1, len(COLUMNS) - 1))
        return False

    def row_at(self, row: int) -> dict:
        return self.rows[row]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        r = self.rows[index.row()]
        col = COLUMNS[index.column()]
        if role == ROW_ROLE:
            return r
        if role == Qt.ItemDataRole.DisplayRole:
            if col == "File Name":
                return r["filename"]
            if col == "Size":
                return format_size(r.get("size"))
            if col == "Status":
                return status_text(r)
            if col == "Time left":
                return format_eta(r.get("eta")) if r["status"] == "downloading" else ""
            if col == "Transfer rate":
                return format_speed(r.get("speed")) if r["status"] == "downloading" else ""
            if col == "Last Try Date":
                return r.get("last_try_at") or r.get("added_at") or ""
            if col == "Description":
                return r.get("description") or ""
            if col == "Save To":
                return r.get("save_dir") or ""
            if col == "Q":
                return str(r["queue_pos"]) if r.get("queue_id") and r.get("queue_pos") else ""
        if role == SORT_ROLE:
            if col == "Size":
                return r.get("size") or -1
            if col == "Status":
                if r["status"] == "downloading" and r.get("size"):
                    return 100 + r["downloaded"] / r["size"]
                return {"complete": 300, "paused": 50, "queued": 40, "error": 10, "link_expired": 11}.get(r["status"], 60)
            if col == "Time left":
                return r.get("eta") if r.get("eta") is not None else 1e12
            if col == "Transfer rate":
                return r.get("speed") or 0
            if col == "Q":
                return r.get("queue_pos") or 1 << 30
            if col == "Last Try Date":
                return r.get("last_try_at") or r.get("added_at") or ""
            return (self.data(index) or "").lower()
        if role == Qt.ItemDataRole.DecorationRole and col == "File Name":
            return file_icon(r["filename"], r.get("category"))
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == "Status" and r.get("error"):
                return r["error"]
            if col == "File Name":
                return r["url"]
        if role == Qt.ItemDataRole.TextAlignmentRole and col in ("Size", "Transfer rate", "Q"):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None


class DownloadFilter(QSortFilterProxyModel):
    """kind: all | unfinished | finished | queues | queue;  value: category name or queue id."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.kind = "all"
        self.value = None
        self.search = ""
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(False)

    def refilter(self) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt >= 6.9
            self.beginFilterChange()
            self.endFilterChange()
        else:
            self.invalidateFilter()

    def set_filter(self, kind: str, value=None) -> None:
        self.kind, self.value = kind, value
        self.refilter()

    def set_search(self, text: str) -> None:
        self.search = text.lower().strip()
        self.refilter()

    def filterAcceptsRow(self, source_row: int, source_parent) -> bool:
        r = self.sourceModel().row_at(source_row)
        if self.search and self.search not in r["filename"].lower() and self.search not in r["url"].lower():
            return False
        kind, value = self.kind, self.value
        if kind == "queues":
            return r.get("queue_id") is not None
        if kind == "queue":
            return r.get("queue_id") == value
        if kind == "unfinished" and r["status"] in FINISHED:
            return False
        if kind == "finished" and r["status"] not in FINISHED:
            return False
        if value and r.get("category") != value:
            return False
        return True


class StatusDelegate(QStyledItemDelegate):
    """Draws a thin progress bar behind the Status cell and colours the text."""

    def paint(self, painter, option, index) -> None:
        r = index.data(ROW_ROLE)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        if selected:
            painter.fillRect(option.rect, option.palette.highlight())
        rect = QRectF(option.rect).adjusted(2, 3, -2, -3)
        if r and r["status"] in ("downloading", "connecting", "finishing", "paused") and r.get("size"):
            frac = max(0.0, min(1.0, (r.get("downloaded") or 0) / r["size"]))
            painter.fillRect(rect, QColor(theme.colors()["track"]))
            fill = QColor(theme.STATUS_COLORS.get(r["status"], theme.ACCENT))
            fill.setAlpha(110)
            painter.fillRect(QRectF(rect.left(), rect.top(), rect.width() * frac, rect.height()), fill)
        color = QColor(theme.STATUS_COLORS.get(r["status"], theme.colors()["text"])) if r else None
        if selected or (r and r["status"] in ("downloading", "connecting", "queued", "finishing")):
            color = option.palette.highlightedText().color() if selected else option.palette.text().color()
        painter.setPen(color)
        painter.drawText(rect.adjusted(4, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         index.data() or "")
        painter.restore()


def parse_dt(value: str | None) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S") if value else None
    except ValueError:
        return None
