"""Watch the clipboard for download links with a captured file extension."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication

from tdm.storage.settings import Settings
from tdm.util import extension_of, filename_from_url, find_urls


def is_download_url(text: str, extensions: set[str]) -> str | None:
    urls = find_urls(text.strip())
    if len(urls) != 1 or urls[0] != text.strip():
        return None
    name = filename_from_url(urls[0]) or ""
    return urls[0] if extension_of(name) in extensions else None


class ClipboardMonitor(QObject):
    urlDetected = Signal(str)

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._last: str | None = None
        self._ignore_next = False
        self.clipboard = QGuiApplication.clipboard()
        self.clipboard.dataChanged.connect(self._changed)

    def ignore_next(self) -> None:
        """Call before TDM itself copies a URL (e.g. "Copy URL")."""
        self._ignore_next = True

    def _changed(self) -> None:
        if self._ignore_next:
            self._ignore_next = False
            self._last = self.clipboard.text()
            return
        if not self.settings.get("monitor_clipboard"):
            return
        text = self.clipboard.text()
        if not text or text == self._last:
            return
        self._last = text
        url = is_download_url(text, self.settings.capture_extensions())
        if url:
            self.urlDetected.emit(url)
