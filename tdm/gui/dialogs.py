"""Smaller dialogs: batch download, link list, properties, refresh address, errors, countdown, about."""

from __future__ import annotations

import string
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from tdm import __version__
from tdm.gui import icons
from tdm.util import extension_of, filename_from_url, format_size


def expand_pattern(pattern: str, kind: str, start, end, width: int = 0) -> list[str]:
    """``https://site/img_*.jpg`` with * = 1..100 (zero-padded to ``width``) or a..z."""
    if "*" not in pattern:
        return [pattern]
    out = []
    if kind == "letters":
        letters = string.ascii_lowercase
        a, b = letters.index(str(start).lower()), letters.index(str(end).lower())
        for ch in letters[min(a, b): max(a, b) + 1]:
            out.append(pattern.replace("*", ch, 1))
    else:
        for n in range(int(start), int(end) + 1):
            out.append(pattern.replace("*", str(n).zfill(width), 1))
    return out


class LinkListDialog(QDialog):
    """Pick which of several links to download."""

    def __init__(self, urls: list[str], queues: list[dict], title: str = "Download links",
                 filter_exts: set[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 440)
        self.list = QListWidget()
        for u in urls:
            item = QListWidgetItem(u)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            ok = not filter_exts or extension_of(filename_from_url(u) or "") in filter_exts
            item.setCheckState(Qt.CheckState.Checked if ok else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter, e.g. .zip or part of the address")
        self.filter.textChanged.connect(self._filter)
        all_btn = QPushButton("Check all")
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn = QPushButton("Uncheck all")
        none_btn.clicked.connect(lambda: self._set_all(False))
        self.queue = QComboBox()
        self.queue.addItem("Start now", None)
        for q in queues:
            self.queue.addItem(f"Add to {q['name']}", q["id"])
        row = QHBoxLayout()
        row.addWidget(self.filter, 1)
        row.addWidget(all_btn)
        row.addWidget(none_btn)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.queue)
        bottom.addStretch(1)
        bottom.addWidget(buttons)
        lay = QVBoxLayout(self)
        lay.addLayout(row)
        lay.addWidget(self.list, 1)
        lay.addLayout(bottom)

    def _filter(self, text: str) -> None:
        t = text.lower().strip()
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(bool(t) and t not in item.text().lower())

    def _set_all(self, on: bool) -> None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            if not item.isHidden():
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    @property
    def urls(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    @property
    def queue_id(self) -> int | None:
        return self.queue.currentData()


class BatchDialog(QDialog):
    """Add batch download from a pattern with a * wildcard."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add batch download")
        self.resize(600, 460)
        self.pattern = QLineEdit()
        self.pattern.setPlaceholderText("https://site.com/img_*.jpg")
        self.numbers = QRadioButton("Numbers")
        self.letters = QRadioButton("Letters")
        self.numbers.setChecked(True)
        self.n_from = QSpinBox()
        self.n_from.setRange(0, 999_999)
        self.n_from.setValue(1)
        self.n_to = QSpinBox()
        self.n_to.setRange(0, 999_999)
        self.n_to.setValue(100)
        self.width = QSpinBox()
        self.width.setRange(0, 9)
        self.width.setValue(3)
        self.l_from = QLineEdit("a")
        self.l_to = QLineEdit("z")
        for e in (self.l_from, self.l_to):
            e.setMaxLength(1)
            e.setFixedWidth(30)
        form = QFormLayout()
        form.addRow("Address:", self.pattern)
        nrow = QHBoxLayout()
        nrow.addWidget(self.numbers)
        nrow.addWidget(QLabel("from"))
        nrow.addWidget(self.n_from)
        nrow.addWidget(QLabel("to"))
        nrow.addWidget(self.n_to)
        nrow.addWidget(QLabel("digits"))
        nrow.addWidget(self.width)
        nrow.addStretch(1)
        lrow = QHBoxLayout()
        lrow.addWidget(self.letters)
        lrow.addWidget(QLabel("from"))
        lrow.addWidget(self.l_from)
        lrow.addWidget(QLabel("to"))
        lrow.addWidget(self.l_to)
        lrow.addStretch(1)
        self.preview = QListWidget()
        for w in (self.pattern, self.l_from, self.l_to):
            w.textChanged.connect(self._update)
        for w in (self.n_from, self.n_to, self.width):
            w.valueChanged.connect(self._update)
        self.numbers.toggled.connect(self._update)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Next")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addLayout(nrow)
        lay.addLayout(lrow)
        lay.addWidget(QLabel("Preview:"))
        lay.addWidget(self.preview, 1)
        lay.addWidget(buttons)

    @property
    def urls(self) -> list[str]:
        p = self.pattern.text().strip()
        if not p:
            return []
        try:
            if self.numbers.isChecked():
                return expand_pattern(p, "numbers", self.n_from.value(), self.n_to.value(), self.width.value())
            if self.l_from.text().isalpha() and self.l_to.text().isalpha():
                return expand_pattern(p, "letters", self.l_from.text(), self.l_to.text())
        except ValueError:
            pass
        return []

    def _update(self) -> None:
        self.preview.clear()
        urls = self.urls
        self.preview.addItems(urls[:500])
        if len(urls) > 500:
            self.preview.addItem(f"... and {len(urls) - 500} more")


class PropertiesDialog(QDialog):
    def __init__(self, row: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Properties — {row['filename']}")
        self.setMinimumWidth(560)
        self.url = QLineEdit(row["url"])
        self.description = QLineEdit(row.get("description") or "")
        form = QFormLayout()
        form.addRow("File name:", QLabel(row["filename"]))
        form.addRow("Address:", self.url)
        form.addRow("Referrer:", QLabel(row.get("referrer") or "—"))
        form.addRow("Size:", QLabel(format_size(row.get("size"))))
        form.addRow("Downloaded:", QLabel(format_size(row.get("downloaded"))))
        form.addRow("Status:", QLabel(row["status"] + (f" — {row['error']}" if row.get("error") else "")))
        form.addRow("Save to:", QLabel(str(Path(row["save_dir"]))))
        form.addRow("Added:", QLabel(row.get("added_at") or ""))
        form.addRow("Last try:", QLabel(row.get("last_try_at") or ""))
        form.addRow("Completed:", QLabel(row.get("completed_at") or ""))
        form.addRow("Description:", self.description)
        for i in range(form.rowCount()):
            w = form.itemAt(i, QFormLayout.ItemRole.FieldRole).widget()
            if isinstance(w, QLabel):
                w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                w.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)


class RefreshAddressDialog(QDialog):
    """Wait for the user to click the download link again in the browser."""

    def __init__(self, row: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Refresh download address")
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        text = QLabel(
            f"<b>{row['filename']}</b><br><br>"
            "Open the page you downloaded this file from and click the download link again.<br>"
            "TDM will catch it, update the address and continue the download.<br><br>"
            f"Current address:<br><small>{row['url']}</small>"
        )
        text.setWordWrap(True)
        bar = QProgressBar()
        bar.setRange(0, 0)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(text)
        lay.addWidget(bar)
        row_l = QHBoxLayout()
        row_l.addStretch(1)
        row_l.addWidget(cancel)
        lay.addLayout(row_l)
        self.setMinimumWidth(460)


class ErrorDialog(QMessageBox):
    RETRY, REFRESH, CLOSE = 1, 2, 0

    def __init__(self, row: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setIcon(QMessageBox.Icon.Warning)
        self.setWindowTitle("Download error")
        self.setText(f"<b>{row['filename']}</b> could not be downloaded.")
        self.setInformativeText(row.get("error") or "Unknown error")
        self.retry = self.addButton("Retry", QMessageBox.ButtonRole.AcceptRole)
        self.refresh = self.addButton("Refresh address", QMessageBox.ButtonRole.ActionRole)
        self.addButton("Close", QMessageBox.ButtonRole.RejectRole)

    def choice(self) -> int:
        self.exec()
        if self.clickedButton() is self.retry:
            return self.RETRY
        if self.clickedButton() is self.refresh:
            return self.REFRESH
        return self.CLOSE


class CountdownDialog(QDialog):
    """``Shutting down in 30 s`` with a Cancel button. Accepted when the time runs out."""

    def __init__(self, action_label: str, seconds: int = 30, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Dialog)
        self.setWindowTitle("TDM")
        self.left = seconds
        self.action_label = action_label
        self.label = QLabel()
        self.bar = QProgressBar()
        self.bar.setRange(0, seconds)
        self.bar.setTextVisible(False)
        cancel = QPushButton("Cancel")
        cancel.setDefault(True)
        cancel.clicked.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.label)
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(cancel)
        lay.addLayout(row)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._show()
        self.setMinimumWidth(380)

    def _show(self) -> None:
        self.label.setText(f"All downloads are finished.\n{self.action_label} in {self.left} seconds.")
        self.bar.setValue(self.bar.maximum() - self.left)

    def _tick(self) -> None:
        self.left -= 1
        if self.left <= 0:
            self.timer.stop()
            self.accept()
        else:
            self._show()


def about(parent: QWidget) -> None:
    box = QMessageBox(parent)
    box.setWindowTitle("About TDM")
    box.setIconPixmap(icons.app_pixmap(64))
    box.setText(f"<b>TDM — Download Manager</b><br>Version {__version__}")
    box.setInformativeText(
        "Fast multi-connection downloads with pause/resume, queues, a scheduler and browser integration.<br><br>"
        "Built with Python, asyncio, aiohttp and Qt (PySide6).<br>Licensed under the MIT License."
    )
    box.exec()


class DuplicateDialog(QMessageBox):
    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setIcon(QMessageBox.Icon.Question)
        self.setWindowTitle("Duplicate download")
        self.setText(f"<b>{name}</b> is already in the download list or the folder.")
        self.b_number = self.addButton("Add with a numbered name", QMessageBox.ButtonRole.AcceptRole)
        self.b_over = self.addButton("Overwrite", QMessageBox.ButtonRole.DestructiveRole)
        self.b_resume = self.addButton("Resume existing", QMessageBox.ButtonRole.ActionRole)
        self.b_show = self.addButton("Show existing", QMessageBox.ButtonRole.ActionRole)
        self.addButton(QMessageBox.StandardButton.Cancel)
        self.dont_ask = QCheckBox("Remember my choice")
        self.setCheckBox(self.dont_ask)

    def choice(self) -> str:
        self.exec()
        return {self.b_number: "number", self.b_over: "overwrite", self.b_resume: "resume",
                self.b_show: "show"}.get(self.clickedButton(), "cancel")
