"""Orchestrates the connections that download one file."""

from __future__ import annotations

import asyncio
import collections
import hashlib
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Callable

import aiohttp

from tdm.engine.errors import (
    ChecksumError,
    DownloadError,
    FileChangedError,
    LinkExpiredError,
    NoRangeSupportError,
)
from tdm.engine.probe import ProbeResult, probe
from tdm.engine.ratelimit import TokenBucket
from tdm.engine.segment import MIN_SPLIT, Segment, make_segments, pick_split, split_segment
from tdm.engine.state import PART_EXT, STATE_EXT, DownloadState, load_state, save_state
from tdm.engine.worker import Connection, FileWriter, GaveUp, RetryPolicy, fetch_segment, fetch_stream
from tdm.util import sanitize_filename, unique_path

log = logging.getLogger(__name__)

MAX_CONNECTIONS = 32


class SpeedMeter:
    """Transfer rate as a moving average over the last few seconds."""

    def __init__(self, window: float = 3.0) -> None:
        self.window = window
        self.samples: collections.deque[tuple[float, int]] = collections.deque()

    def sample(self, total: int) -> None:
        now = time.monotonic()
        self.samples.append((now, total))
        while len(self.samples) > 2 and now - self.samples[0][0] > self.window:
            self.samples.popleft()

    @property
    def speed(self) -> float:
        if len(self.samples) < 2:
            return 0.0
        (t0, b0), (t1, b1) = self.samples[0], self.samples[-1]
        return (b1 - b0) / (t1 - t0) if t1 > t0 else 0.0

    def reset(self) -> None:
        self.samples.clear()


def _new_session() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0, ttl_dns_cache=300))


class Download:
    """Download one URL to one file with up to 32 connections, pausable and resumable.

    ``run()`` returns the final path, or ``None`` if the download was paused.
    """

    def __init__(
        self,
        url: str,
        *,
        dest: str | os.PathLike | None = None,
        save_dir: str | os.PathLike | None = None,
        filename: str | None = None,
        connections: int = 8,
        headers: dict[str, str] | None = None,
        session: aiohttp.ClientSession | None = None,
        session_factory: Callable[[], aiohttp.ClientSession] | None = None,
        limiters: list[TokenBucket] | None = None,
        speed_limit: float = 0,
        min_split: int = MIN_SPLIT,
        retry: RetryPolicy | None = None,
        state_interval: float = 2.0,
        proxy: str | None = None,
        auth: aiohttp.BasicAuth | None = None,
        checksum: tuple[str, str] | None = None,
        temp_dir: str | os.PathLike | None = None,
        overwrite: bool = False,
        restart: bool = False,
        on_status: Callable[["Download"], None] | None = None,
    ) -> None:
        self.url = url
        self.final_url = url
        self.headers = {k: v for k, v in (headers or {}).items() if v}
        self.dest = Path(dest) if dest else None
        self.save_dir = Path(save_dir) if save_dir else Path.cwd()
        self.filename = filename
        self.max_connections = max(1, min(MAX_CONNECTIONS, int(connections)))
        self._session = session
        self._session_factory = session_factory or _new_session
        self.limiter = TokenBucket(speed_limit)
        self.limiters = [*(limiters or []), self.limiter]
        self.min_split = max(1, int(min_split))
        self.retry = retry or RetryPolicy()
        self.state_interval = state_interval
        self.proxy = proxy
        self.auth = auth
        self.checksum = checksum
        self.temp_dir = Path(temp_dir) if temp_dir else None
        self.overwrite = overwrite
        self.restart = restart
        self.on_status = on_status

        self.status = "queued"
        self.error: str | None = None
        self.info: ProbeResult | None = None
        self.size: int | None = None
        self.resumable = False
        self.segments: list[Segment] = []
        self.connections: list[Connection] = []
        self.meter = SpeedMeter()
        self._busy: set[int] = set()
        self._alive = 0
        self._writer: FileWriter | None = None
        self._task: asyncio.Task | None = None
        self._paused = False
        self._extra_done = 0  # bytes of a single-stream download

    # ------------------------------------------------------------------ stats
    @property
    def downloaded(self) -> int:
        return sum(s.done for s in list(self.segments))

    @property
    def speed(self) -> float:
        return self.meter.speed if self.status == "downloading" else 0.0

    @property
    def eta(self) -> float | None:
        speed = self.speed
        if not self.size or speed <= 0:
            return None
        return max(0.0, (self.size - self.downloaded) / speed)

    @property
    def progress(self) -> float | None:
        if not self.size:
            return None
        return min(1.0, self.downloaded / self.size)

    @property
    def part_path(self) -> Path:
        assert self.dest is not None
        folder = self.temp_dir or self.dest.parent
        return folder / (self.dest.name + PART_EXT)

    @property
    def state_path(self) -> Path:
        return self.part_path.with_name(self.dest.name + STATE_EXT)

    def set_speed_limit(self, bytes_per_sec: float) -> None:
        self.limiter.set_rate(bytes_per_sec)

    def _set_status(self, status: str) -> None:
        self.status = status
        if self.on_status:
            try:
                self.on_status(self)
            except Exception:  # pragma: no cover - listener bugs must not kill downloads
                log.exception("status listener failed")

    # ---------------------------------------------------------------- control
    def pause(self) -> None:
        """Stop downloading and keep the progress. Call from the download's event loop."""
        self._paused = True
        if self._task and not self._task.done():
            self._task.cancel()

    async def run(self) -> Path | None:
        self._task = asyncio.current_task()
        self._paused = False
        self.error = None
        own_session = self._session is None
        session = self._session or self._session_factory()
        background: list[asyncio.Task] = []
        try:
            return await self._run(session, background)
        except asyncio.CancelledError:
            self._save()
            if self._paused:
                self._set_status("paused")
                return None
            self._set_status("paused")
            raise
        except LinkExpiredError as e:
            self.error = str(e)
            self._save()
            self._set_status("link_expired")
            raise
        except Exception as e:
            self.error = str(e) or type(e).__name__
            self._save()
            self._set_status("error")
            raise
        finally:
            for t in background:
                t.cancel()
            if background:
                await asyncio.gather(*background, return_exceptions=True)
            if self._writer:
                self._writer.close()
                self._writer = None
            self.meter.reset()
            if own_session:
                await session.close()

    # --------------------------------------------------------------- internal
    async def _run(self, session: aiohttp.ClientSession, background: list[asyncio.Task]) -> Path:
        self._set_status("connecting")
        info = await probe(session, self.url, self.headers, proxy=self.proxy, auth=self.auth)
        self.info = info
        self.final_url = info.final_url
        self.size = info.size
        if self.dest is None:
            self.dest = self.save_dir / sanitize_filename(self.filename or info.filename)
        self.dest.parent.mkdir(parents=True, exist_ok=True)
        part = self.part_path
        part.parent.mkdir(parents=True, exist_ok=True)

        state = None
        if not self.restart and part.exists() and self.state_path.exists():
            state = load_state(self.state_path)
        self.restart = False
        if state is not None:
            if self._changed(state, info):
                raise FileChangedError()
            if not info.resumable:
                state = None
        if state is not None:
            self.segments = state.segments
            self.resumable = True
            self._writer = FileWriter(part)
            log.info("resuming %s at %d bytes", self.dest.name, self.downloaded)
        else:
            self.state_path.unlink(missing_ok=True)
            self.resumable = bool(info.resumable and info.size)
            if self.resumable:
                self.segments = make_segments(info.size, self.max_connections, self.min_split)
            elif info.size == 0:
                self.segments = []
            else:
                end = info.size - 1 if info.size else -1
                self.segments = [Segment(0, end)]
            self._writer = FileWriter(part, info.size if self.resumable else None, fresh=True)
            self._save()

        self._set_status("downloading")
        background.append(asyncio.create_task(self._sampler()))
        if self.resumable:
            background.append(asyncio.create_task(self._saver()))
            try:
                await self._run_segmented(session)
            except NoRangeSupportError:
                log.info("%s: no range support, falling back to one connection", self.dest.name)
                self.resumable = False
                self.state_path.unlink(missing_ok=True)
                self.segments = [Segment(0, (self.size - 1) if self.size else -1)]
                await self._run_single(session)
        elif self.segments:
            await self._run_single(session)
        return await self._finish()

    @staticmethod
    def _changed(state: DownloadState, info: ProbeResult) -> bool:
        if state.size != info.size:
            return True
        if state.etag and info.etag:
            return state.etag != info.etag
        if state.last_modified and info.last_modified:
            return state.last_modified != info.last_modified
        return False

    async def _run_segmented(self, session: aiohttp.ClientSession) -> None:
        self._busy.clear()
        self._alive = self.max_connections
        self.connections = [Connection(i + 1) for i in range(self.max_connections)]
        tasks = [asyncio.create_task(self._worker(c, session)) for c in self.connections]
        await _wait_all(tasks)
        if any(not s.finished for s in self.segments):
            raise DownloadError("Download stopped before all parts finished")

    def _next_segment(self) -> Segment | None:
        for s in self.segments:
            if not s.finished and id(s) not in self._busy:
                return s
        victim = pick_split(self.segments, self._busy, self.min_split)
        if victim is None:
            return None
        new = split_segment(victim)
        self.segments.insert(self.segments.index(victim) + 1, new)
        return new

    async def _worker(self, conn: Connection, session: aiohttp.ClientSession) -> None:
        while True:
            seg = self._next_segment()
            if seg is None:
                conn.segment = None
                conn.info = "Finished"
                self._alive -= 1
                return
            conn.segment = seg
            self._busy.add(id(seg))
            try:
                await fetch_segment(
                    session, self.final_url, self.headers, seg, self._writer, conn,
                    self.limiters, self.retry, proxy=self.proxy, auth=self.auth,
                    give_up=self._should_give_up,
                )
            except GaveUp:
                # Server refused this extra connection; the others pick its part up.
                self._alive -= 1
                conn.segment = None
                log.info("%s: dropped connection %d (%s)", self.dest.name, conn.index, conn.info)
                return
            except BaseException:
                self._alive -= 1
                raise
            finally:
                self._busy.discard(id(seg))

    def _should_give_up(self, attempt: int) -> bool:
        """Drop a failing connection after a couple of tries while others still work."""
        return attempt > 2 and self._alive > 1

    async def _run_single(self, session: aiohttp.ClientSession) -> None:
        conn = Connection(1)
        self.connections = [conn]
        seg = self.segments[0]
        conn.segment = seg
        await fetch_stream(
            session, self.final_url, self.headers, seg, self._writer, conn,
            self.limiters, self.retry, self.size, proxy=self.proxy, auth=self.auth,
        )
        if self.size is None:
            self.size = seg.done

    async def _finish(self) -> Path:
        self._set_status("finishing")
        self._writer.close()
        self._writer = None
        part = self.part_path
        actual = part.stat().st_size
        if self.size is not None and actual != self.size:
            raise DownloadError(f"Size mismatch: expected {self.size} bytes, got {actual}")
        if self.checksum:
            algo, expected = self.checksum
            digest = await asyncio.to_thread(_hash_file, part, algo)
            if digest.lower() != expected.strip().lower():
                raise ChecksumError(algo, expected, digest)
        if self.overwrite and self.dest.exists():
            self.dest.unlink()
        final = unique_path(self.dest)
        await asyncio.to_thread(shutil.move, str(part), str(final))
        self.state_path.unlink(missing_ok=True)
        self.dest = final
        self._set_status("complete")
        return final

    def _save(self) -> None:
        if not self.resumable or self.dest is None or not self.segments:
            return
        if self._writer:
            try:
                self._writer.flush()
            except (OSError, ValueError):
                return
        if not self.part_path.exists():
            return
        state = DownloadState(
            url=self.url,
            final_url=self.final_url,
            size=self.size,
            etag=self.info.etag if self.info else None,
            last_modified=self.info.last_modified if self.info else None,
            headers=self.headers,
            segments=[Segment(s.start, s.end, s.done) for s in self.segments],
        )
        try:
            save_state(self.state_path, state)
        except OSError:
            log.exception("could not save %s", self.state_path)

    async def _saver(self) -> None:
        while True:
            await asyncio.sleep(self.state_interval)
            self._save()

    async def _sampler(self) -> None:
        while True:
            self.meter.sample(self.downloaded)
            await asyncio.sleep(0.5)


async def _wait_all(tasks: list[asyncio.Task]) -> None:
    """Wait for every task; on the first failure cancel the rest and re-raise it."""
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
    except asyncio.CancelledError:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    failed = [t for t in done if not t.cancelled() and t.exception() is not None]
    if failed:
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        # Prefer the most meaningful error (e.g. no range support over a plain network error).
        excs = [t.exception() for t in failed]
        for kind in (NoRangeSupportError, LinkExpiredError):
            for e in excs:
                if isinstance(e, kind):
                    raise e
        raise excs[0]


def _hash_file(path: Path, algo: str) -> str:
    h = hashlib.new(algo.lower().replace("-", ""))
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
