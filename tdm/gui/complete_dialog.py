"""Download complete."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from tdm.gui import icons
from tdm.gui.widgets.elided_label import ElidedLabel
from tdm.gui.shell import open_file, open_folder, open_with
from tdm.util import format_size


class CompleteDialog(QDialog):
    def __init__(self, row: dict, settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Download complete")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumWidth(520)
        path = Path(row["save_dir"]) / row["filename"]

        head_icon = QLabel()
        head_icon.setPixmap(icons.app_pixmap(36))
        title = QLabel("<b style='font-size:11pt; color:#2E9E3E'>✓ Download complete</b>")
        head = QHBoxLayout()
        head.addWidget(head_icon)
        head.addWidget(title, 1)

        size_label = QLabel(f"Downloaded {format_size(row.get('size') or row.get('downloaded'))}")
        address = QHBoxLayout()
        address.setSpacing(4)
        address.addWidget(QLabel("Address:"))
        address.addWidget(ElidedLabel(row["url"]), 1)
        saved = QLabel(f"The file saved as: {path}")
        saved.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        saved.setWordWrap(True)
        info = QVBoxLayout()
        info.setSpacing(4)
        info.addWidget(size_label)
        info.addLayout(address)
        info.addWidget(saved)

        buttons = QHBoxLayout()
        for text, fn in (("&Open", lambda: open_file(path)), ("Open &with...", lambda: open_with(path)),
                         ("Open &folder", lambda: open_folder(path))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            b.clicked.connect(self.close)
            buttons.addWidget(b)
        close = QPushButton("&Close")
        close.setDefault(True)
        close.clicked.connect(self.close)
        buttons.addWidget(close)

        self.dont_show = QCheckBox("Don't show this dialog again")
        self.dont_show.toggled.connect(lambda v: settings.set("show_complete_dialog", not v))

        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addLayout(info)
        lay.addSpacing(6)
        lay.addLayout(buttons)
        lay.addWidget(self.dont_show)

        seconds = int(settings.get("complete_dialog_autoclose") or 0)
        if seconds > 0:
            QTimer.singleShot(seconds * 1000, self.close)
