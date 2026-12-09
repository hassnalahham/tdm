"""Download File Info: confirm name, category and folder before a download starts."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from tdm.gui import icons
from tdm.gui.models import file_icon
from tdm.manager.categories import GENERAL, Categories
from tdm.util import format_size, sanitize_filename


class FileInfoDialog(QDialog):
    def __init__(
        self,
        categories: Categories,
        queues: list[dict],
        url: str,
        filename: str,
        size: int | None,
        resumable: bool | None,
        note: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Download File Info")
        self.setMinimumWidth(600)
        self.categories = categories
        self.result_start = True
        self.result_queue: int | None = None

        icon_label = QLabel()
        category = categories.category_for(filename)
        icon_label.setPixmap(file_icon(filename, category).pixmap(32, 32))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.url_edit = QLineEdit(url)
        self.category = QComboBox()
        self.category.addItems([GENERAL, *categories.names()])
        self.category.setCurrentText(category)
        add_cat = QToolButton()
        add_cat.setIcon(icons.icon("add"))
        add_cat.setToolTip("Add category")
        add_cat.clicked.connect(self._add_category)

        self.save_as = QLineEdit(str(categories.folder_for(category) / filename))
        browse = QPushButton("...")
        browse.setFixedWidth(32)
        browse.clicked.connect(self._browse)
        self.remember = QCheckBox(f'Remember this path for "{category}" category')
        self.description = QLineEdit()

        size_text = format_size(size) if size is not None else "Unknown"
        resume_text = {True: "Yes", False: "No", None: "Unknown"}[resumable]
        info = QLabel(f"File size: <b>{size_text}</b>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Resume support: <b>{resume_text}</b>")

        grid = QGridLayout()
        grid.addWidget(QLabel("URL:"), 0, 0)
        grid.addWidget(self.url_edit, 0, 1, 1, 2)
        grid.addWidget(QLabel("Category:"), 1, 0)
        cat_row = QHBoxLayout()
        cat_row.addWidget(self.category, 1)
        cat_row.addWidget(add_cat)
        cat_row.addStretch(2)
        grid.addLayout(cat_row, 1, 1, 1, 2)
        grid.addWidget(QLabel("Save As:"), 2, 0)
        grid.addWidget(self.save_as, 2, 1)
        grid.addWidget(browse, 2, 2)
        grid.addWidget(self.remember, 3, 1, 1, 2)
        grid.addWidget(QLabel("Description:"), 4, 0)
        grid.addWidget(self.description, 4, 1, 1, 2)
        grid.addWidget(info, 5, 1, 1, 2)
        if note:
            warn = QLabel(note)
            warn.setStyleSheet("color: #C62828;")
            warn.setWordWrap(True)
            grid.addWidget(warn, 6, 1, 1, 2)

        top = QHBoxLayout()
        top.addWidget(icon_label)
        top.addLayout(grid, 1)

        later = QToolButton()
        later.setText("Download &Later")
        later.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        later.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        later.setProperty("dialogButton", True)
        menu = QMenu(later)
        for q in queues:
            menu.addAction(q["name"], lambda qid=q["id"]: self._later(qid))
        later.setMenu(menu)
        later.clicked.connect(lambda: self._later(queues[0]["id"] if queues else None))

        start = QPushButton("&Start Download")
        start.setProperty("primary", True)
        start.setDefault(True)
        start.clicked.connect(self._start)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addWidget(later)
        buttons.addStretch(1)
        buttons.addWidget(start)
        buttons.addWidget(cancel)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addSpacing(6)
        lay.addLayout(buttons)

        self.category.currentTextChanged.connect(self._category_changed)

    def _category_changed(self, name: str) -> None:
        self.remember.setText(f'Remember this path for "{name}" category')
        self.save_as.setText(str(self.categories.folder_for(name) / self.filename))

    def _add_category(self) -> None:
        name, ok = QInputDialog.getText(self, "Add category", "Category name:")
        if ok and name.strip():
            exts, _ = QInputDialog.getText(self, "Add category", "File extensions (space separated):")
            self.categories.upsert(name.strip(), exts.strip().lower())
            self.category.addItem(name.strip())
            self.category.setCurrentText(name.strip())

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save As", self.save_as.text())
        if path:
            self.save_as.setText(str(Path(path)))

    def _later(self, queue_id: int | None) -> None:
        self.result_start = False
        self.result_queue = queue_id
        self._finish()

    def _start(self) -> None:
        self.result_start = True
        self._finish()

    def _finish(self) -> None:
        if not self.save_as.text().strip():
            return
        if self.remember.isChecked() and self.category.currentText() != GENERAL:
            self.categories.remember_folder(self.category.currentText(), str(self.path.parent))
        self.accept()

    @property
    def filename(self) -> str:
        return sanitize_filename(Path(self.save_as.text()).name)

    @property
    def path(self) -> Path:
        return Path(self.save_as.text().strip())

    @property
    def url(self) -> str:
        return self.url_edit.text().strip()
