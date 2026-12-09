"""Engine exceptions."""

from __future__ import annotations


class DownloadError(Exception):
    """Base class for download failures."""


class HttpError(DownloadError):
    def __init__(self, status: int, reason: str = ""):
        self.status = status
        self.reason = reason
        text = f"Server returned {status}"
        if reason:
            text += f" {reason}"
        super().__init__(text)

    @property
    def retryable(self) -> bool:
        return self.status >= 500 or self.status in (408, 429)


class LinkExpiredError(HttpError):
    """403 / 404 / 410: the address is no longer valid."""

    def __init__(self, status: int, reason: str = ""):
        super().__init__(status, reason)
        self.args = (f"Server returned {status} {reason} — the link may have expired".replace("  ", " "),)


class NoRangeSupportError(DownloadError):
    """Server ignored a Range request (answered 200 or a wrong Content-Range)."""


class FileChangedError(DownloadError):
    """The file on the server changed since the download started."""

    def __init__(self) -> None:
        super().__init__("The file changed on the server — restart the download")


class ChecksumError(DownloadError):
    def __init__(self, algo: str, expected: str, actual: str):
        super().__init__(f"{algo.upper()} mismatch: expected {expected}, got {actual}")


EXPIRED_STATUSES = (403, 404, 410)


def raise_for_status(status: int, reason: str = "") -> None:
    if status in EXPIRED_STATUSES:
        raise LinkExpiredError(status, reason)
    if status >= 400:
        raise HttpError(status, reason)
