"""Find out what a URL points to: size, resume support, file name, final URL."""

from __future__ import annotations

import mimetypes
import re
from dataclasses import dataclass

import aiohttp

from tdm.engine.errors import HttpError, raise_for_status
from tdm.util import filename_from_content_disposition, filename_from_url, sanitize_filename

PROBE_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=30)
_CONTENT_RANGE = re.compile(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", re.I)


@dataclass
class ProbeResult:
    url: str
    final_url: str
    size: int | None
    resumable: bool
    filename: str
    content_type: str | None = None
    etag: str | None = None
    last_modified: str | None = None


def parse_content_range(value: str | None) -> tuple[int, int, int | None] | None:
    if not value:
        return None
    m = _CONTENT_RANGE.match(value.strip())
    if not m:
        return None
    total = None if m.group(3) == "*" else int(m.group(3))
    return int(m.group(1)), int(m.group(2)), total


def _guess_filename(headers, final_url: str) -> str:
    name = filename_from_content_disposition(headers.get("Content-Disposition"))
    if not name:
        name = filename_from_url(final_url)
    name = sanitize_filename(name)
    if "." not in name:
        ctype = (headers.get("Content-Type") or "").split(";")[0].strip()
        ext = mimetypes.guess_extension(ctype) if ctype else None
        if ext and ctype not in ("application/octet-stream", "text/plain"):
            name += ext
    return name


async def probe(
    session: aiohttp.ClientSession,
    url: str,
    headers: dict[str, str] | None = None,
    *,
    proxy: str | None = None,
    auth: aiohttp.BasicAuth | None = None,
) -> ProbeResult:
    """HEAD first; confirm with a ``Range: bytes=0-0`` GET when HEAD is not conclusive."""
    headers = dict(headers or {})
    kwargs = dict(headers=headers, allow_redirects=True, timeout=PROBE_TIMEOUT, proxy=proxy, auth=auth)

    head = None
    try:
        async with session.head(url, **kwargs) as r:
            if r.status < 400:
                head = (str(r.url), r.headers.copy())
            elif r.status in (403, 404, 410):
                # Some servers refuse HEAD but allow GET; only trust it if GET agrees.
                head = None
    except (aiohttp.ClientError, TimeoutError):
        head = None

    if head:
        final_url, h = head
        length = h.get("Content-Length")
        accepts = (h.get("Accept-Ranges") or "").lower() == "bytes"
        if length is not None and accepts and "gzip" not in (h.get("Content-Encoding") or ""):
            return ProbeResult(
                url=url,
                final_url=final_url,
                size=int(length),
                resumable=True,
                filename=_guess_filename(h, final_url),
                content_type=h.get("Content-Type"),
                etag=h.get("ETag"),
                last_modified=h.get("Last-Modified"),
            )

    range_headers = dict(headers)
    range_headers["Range"] = "bytes=0-0"
    range_headers.setdefault("Accept-Encoding", "identity")
    kwargs["headers"] = range_headers
    async with session.get(url, **kwargs) as r:
        raise_for_status(r.status, r.reason or "")
        final_url = str(r.url)
        h = r.headers
        size: int | None = None
        resumable = False
        if r.status == 206:
            cr = parse_content_range(h.get("Content-Range"))
            if cr and cr[0] == 0:
                size = cr[2]
                resumable = size is not None
        elif r.status == 200:
            length = h.get("Content-Length")
            size = int(length) if length is not None and "Content-Encoding" not in h else None
        else:
            raise HttpError(r.status, r.reason or "")
        if head and size is None:
            length = head[1].get("Content-Length")
            size = int(length) if length is not None else None
        return ProbeResult(
            url=url,
            final_url=final_url,
            size=size,
            resumable=resumable,
            filename=_guess_filename(h, final_url),
            content_type=h.get("Content-Type"),
            etag=h.get("ETag"),
            last_modified=h.get("Last-Modified"),
        )
