"""Enter new address to download."""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from tdm.util import find_urls

_history: list[str] = []


class AddUrlDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, url: str | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Enter new address to download")
        self.setMinimumWidth(520)

        self.address = QComboBox()
        self.address.setEditable(True)
        self.address.addItems(_history)
        self.address.setCurrentText(url or self._clipboard_url() or "")
        self.address.lineEdit().selectAll()

        self.use_auth = QCheckBox("Use &authorization")
        self.login = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        auth_row = QWidget()
        auth = QHBoxLayout(auth_row)
        auth.setContentsMargins(20, 0, 0, 0)
        auth.addWidget(QLabel("Login:"))
        auth.addWidget(self.login)
        auth.addWidget(QLabel("Password:"))
        auth.addWidget(self.password)
        auth_row.setEnabled(False)
        self.use_auth.toggled.connect(auth_row.setEnabled)

        form = QFormLayout()
        form.addRow("&Address:", self.address)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primary", True)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.use_auth)
        lay.addWidget(auth_row)
        lay.addSpacing(8)
        lay.addWidget(buttons)

    @staticmethod
    def _clipboard_url() -> str | None:
        urls = find_urls(QGuiApplication.clipboard().text() or "")
        return urls[0] if urls else None

    def _accept(self) -> None:
        if not find_urls(self.url):
            self.address.setFocus()
            self.address.lineEdit().selectAll()
            return
        if self.url in _history:
            _history.remove(self.url)
        _history.insert(0, self.url)
        del _history[20:]
        self.accept()

    @property
    def url(self) -> str:
        return self.address.currentText().strip()

    @property
    def auth(self) -> tuple[str, str] | None:
        if self.use_auth.isChecked() and self.login.text():
            return self.login.text(), self.password.text()
        return None
