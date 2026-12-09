"""Small helpers shared by the engine, manager and GUI."""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

_UNITS = ["B", "KB", "MB", "GB", "TB"]
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def format_size(n: int | float | None) -> str:
    if n is None or n < 0:
        return "—"
    value = float(n)
    for unit in _UNITS:
        if value < 1024 or unit == _UNITS[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} TB"  # pragma: no cover


def format_speed(bps: float | None) -> str:
    if not bps:
        return ""
    return format_size(bps) + "/s"


def format_eta(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return ""
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h} h {m} min"
    if m:
        return f"{m} min {s} sec"
    return f"{s} sec"


def sanitize_filename(name: str | None) -> str:
    name = (name or "").strip()
    name = _ILLEGAL.sub("_", name).strip(" .")
    if not name:
        return "download"
    stem = name.split(".")[0].upper()
    if stem in _RESERVED:
        name = "_" + name
    if len(name) > 200:
        p = Path(name)
        name = p.stem[: 200 - len(p.suffix)] + p.suffix
    return name


def filename_from_content_disposition(header: str | None) -> str | None:
    if not header:
        return None
    # RFC 5987: filename*=UTF-8''na%20me.zip
    m = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", header, re.I)
    if m:
        charset = m.group(1) or "utf-8"
        try:
            return urllib.parse.unquote(m.group(2).strip().strip('"'), encoding=charset)
        except LookupError:
            return urllib.parse.unquote(m.group(2).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"((?:[^"\\]|\\.)*)"', header, re.I)
    if m:
        return m.group(1).replace('\\"', '"')
    m = re.search(r"filename\s*=\s*([^;]+)", header, re.I)
    if m:
        return m.group(1).strip()
    return None


def filename_from_url(url: str) -> str | None:
    path = urllib.parse.urlsplit(url).path
    last = path.rstrip("/").rsplit("/", 1)[-1]
    last = urllib.parse.unquote(last)
    return last or None


def extension_of(name: str) -> str:
    suffix = Path(name).suffix
    return suffix[1:].lower() if suffix else ""


def unique_path(path: Path) -> Path:
    """Return ``path`` or ``name (2).ext``, ``name (3).ext`` ... if it exists."""
    path = Path(path)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    i = 2
    while True:
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        if not candidate.exists():
            return candidate
        i += 1


def host_of(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").lower()


URL_RE = re.compile(r"(?:https?|ftp)://[^\s<>\"']+", re.I)


def find_urls(text: str) -> list[str]:
    seen: list[str] = []
    for m in URL_RE.finditer(text or ""):
        url = m.group(0).rstrip(".,;)")
        if url not in seen:
            seen.append(url)
    return seen
