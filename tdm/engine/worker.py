"""One connection downloading one segment, and the file writer the connections share."""

from __future__ import annotations

import asyncio
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

import aiohttp

from tdm.engine.errors import HttpError, NoRangeSupportError, raise_for_status
from tdm.engine.probe import parse_content_range
from tdm.engine.ratelimit import TokenBucket
from tdm.engine.segment import Segment

CHUNK = 64 * 1024
WORKER_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=60)

RETRYABLE = (aiohttp.ClientError, asyncio.TimeoutError, TimeoutError, ConnectionError)


class FileWriter:
    """Random-access writes into one file (seek + write under a lock)."""

    def __init__(self, path: Path, size: int | None = None, fresh: bool = False) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if fresh or not self.path.exists():
            self._f = open(self.path, "w+b")
            if size:
                self._f.truncate(size)  # pre-allocate
        else:
            self._f = open(self.path, "r+b")
        self._pos = -1
        self._lock = threading.Lock()

    def write(self, offset: int, data: bytes) -> None:
        with self._lock:
            if self._pos != offset:
                self._f.seek(offset)
            self._f.write(data)
            self._pos = offset + len(data)

    def truncate(self, size: int = 0) -> None:
        with self._lock:
            self._f.seek(0)
            self._f.truncate(size)
            self._pos = -1

    def flush(self) -> None:
        with self._lock:
            if not self._f.closed:
                self._f.flush()
                os.fsync(self._f.fileno())

    def close(self) -> None:
        with self._lock:
            if not self._f.closed:
                self._f.flush()
                self._f.close()


@dataclass
class Connection:
    """What one connection is doing; shown in the progress window's table."""

    index: int
    downloaded: int = 0
    info: str = "Connecting..."
    segment: Segment | None = None


@dataclass
class RetryPolicy:
    max_retries: int = 10
    base_delay: float = 1.0
    max_delay: float = 30.0

    def delay(self, attempt: int) -> float:
        return min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))


async def _throttle(limiters: Iterable[TokenBucket], n: int) -> None:
    for lim in limiters:
        await lim.consume(n)


async def fetch_segment(
    session: aiohttp.ClientSession,
    url: str,
    headers: dict[str, str],
    seg: Segment,
    writer: FileWriter,
    conn: Connection,
    limiters: list[TokenBucket],
    policy: RetryPolicy,
    *,
    proxy: str | None = None,
    auth: aiohttp.BasicAuth | None = None,
    give_up: Callable[[int], bool] | None = None,
) -> None:
    """Download ``seg`` until it is finished. ``seg.end`` may shrink while we run (dynamic split).

    ``give_up(attempt)`` lets the caller drop this connection early after a failure (e.g. the
    server limits connections and other connections are still working): ``GaveUp`` is raised.
    """
    attempt = 0
    while not seg.finished:
        try:
            conn.info = "Sending request..."
            h = dict(headers)
            h["Range"] = f"bytes={seg.current}-{seg.end}"
            h["Accept-Encoding"] = "identity"
            async with session.get(
                url, headers=h, timeout=WORKER_TIMEOUT, proxy=proxy, auth=auth, allow_redirects=True
            ) as r:
                if r.status == 200:
                    raise NoRangeSupportError("Server ignored the Range header")
                raise_for_status(r.status, r.reason or "")
                if r.status != 206:
                    raise HttpError(r.status, r.reason or "")
                cr = parse_content_range(r.headers.get("Content-Range"))
                if cr is None or cr[0] != seg.current:
                    raise NoRangeSupportError("Server sent a different range than requested")
                conn.info = "Receiving data..."
                async for chunk in r.content.iter_chunked(CHUNK):
                    await _throttle(limiters, len(chunk))
                    left = seg.end - seg.current + 1  # re-read: a split may have moved the end
                    if left <= 0:
                        break
                    if len(chunk) > left:
                        chunk = chunk[:left]
                    writer.write(seg.current, chunk)
                    seg.done += len(chunk)
                    conn.downloaded += len(chunk)
                    attempt = 0
                    if seg.finished:
                        break
            if not seg.finished:
                raise ConnectionError("Connection closed before the segment finished")
        except HttpError as e:
            if not e.retryable:
                conn.info = f"Error: {e}"
                raise
            attempt = await _backoff(conn, policy, attempt, e, give_up)
        except RETRYABLE as e:
            attempt = await _backoff(conn, policy, attempt, e, give_up)
    conn.info = "Finished"


class GaveUp(Exception):
    """A connection stopped retrying because other connections can carry on without it."""


async def _backoff(
    conn: Connection, policy: RetryPolicy, attempt: int, err: Exception,
    give_up: Callable[[int], bool] | None = None,
) -> int:
    attempt += 1
    if give_up is not None and give_up(attempt):
        conn.info = f"Closed: {err or type(err).__name__}"
        raise GaveUp() from err
    if attempt > policy.max_retries:
        conn.info = f"Error: {err or type(err).__name__}"
        raise err
    delay = policy.delay(attempt)
    conn.info = f"Retrying in {delay:g} s..."
    await asyncio.sleep(delay)
    return attempt


async def fetch_stream(
    session: aiohttp.ClientSession,
    url: str,
    headers: dict[str, str],
    seg: Segment,
    writer: FileWriter,
    conn: Connection,
    limiters: list[TokenBucket],
    policy: RetryPolicy,
    expected_size: int | None,
    *,
    proxy: str | None = None,
    auth: aiohttp.BasicAuth | None = None,
) -> int:
    """Single connection, no ranges: on failure start again from byte 0. Returns bytes written."""
    attempt = 0
    while True:
        seg.done = 0
        conn.downloaded = 0
        writer.truncate(0)
        try:
            conn.info = "Sending request..."
            async with session.get(
                url, headers=dict(headers), timeout=WORKER_TIMEOUT, proxy=proxy, auth=auth
            ) as r:
                raise_for_status(r.status, r.reason or "")
                conn.info = "Receiving data..."
                async for chunk in r.content.iter_chunked(CHUNK):
                    await _throttle(limiters, len(chunk))
                    writer.write(seg.done, chunk)
                    seg.done += len(chunk)
                    conn.downloaded += len(chunk)
            if expected_size is not None and seg.done < expected_size:
                raise ConnectionError("Connection closed before the file finished")
            seg.end = seg.start + seg.done - 1
            conn.info = "Finished"
            return seg.done
        except HttpError as e:
            if not e.retryable:
                conn.info = f"Error: {e}"
                raise
            attempt = await _backoff(conn, policy, attempt, e)
        except RETRYABLE as e:
            attempt = await _backoff(conn, policy, attempt, e)
