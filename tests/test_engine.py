import asyncio
import hashlib

import pytest

from tdm.engine.download import Download
from tdm.engine.errors import FileChangedError, LinkExpiredError
from tdm.engine.probe import probe
from tdm.engine.segment import Segment, make_segments, pick_split, split_segment
from tdm.engine.state import DownloadState, load_state, save_state
from tdm.engine.worker import RetryPolicy

FAST = RetryPolicy(max_retries=5, base_delay=0.01, max_delay=0.05)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make(server_url, tmp_path, **kw):
    kw.setdefault("connections", 8)
    kw.setdefault("min_split", 16 * 1024)
    kw.setdefault("retry", FAST)
    kw.setdefault("state_interval", 0.05)
    return Download(server_url, save_dir=tmp_path, **kw)


# ---------------------------------------------------------------- segments
def test_make_segments_covers_file():
    segs = make_segments(1000, 3, min_size=1)
    assert segs[0].start == 0 and segs[-1].end == 999
    assert sum(s.length for s in segs) == 1000
    for a, b in zip(segs, segs[1:]):
        assert a.end + 1 == b.start


def test_make_segments_small_file_gets_fewer_segments():
    assert len(make_segments(3 * 1024 * 1024, 8)) == 3
    assert len(make_segments(10, 8)) == 1
    assert make_segments(0, 8) == []


def test_split_halves_remaining():
    s = Segment(0, 99, done=20)
    new = split_segment(s)
    assert s.end == 59 and new.start == 60 and new.end == 99
    assert pick_split([s, new], {id(s)}, min_split=100) is None
    assert pick_split([s, new], {id(s)}, min_split=10) is s


# ---------------------------------------------------------------- state
def test_state_roundtrip_and_corrupt(tmp_path):
    p = tmp_path / "a.tdm"
    st = DownloadState("u", "f", 100, '"e"', None, {"Cookie": "x"}, [Segment(0, 49, 10), Segment(50, 99, 0)])
    save_state(p, st)
    back = load_state(p)
    assert back.segments == st.segments and back.headers == {"Cookie": "x"}
    p.write_text(p.read_text()[:30])  # power loss: truncated sidecar
    assert load_state(p) is None


# ---------------------------------------------------------------- probe
async def test_probe_reports_size_and_ranges(server):
    import aiohttp

    async with aiohttp.ClientSession() as s:
        info = await probe(s, server.url("p.bin", size=5000))
        assert info.size == 5000 and info.resumable and info.filename == "p.bin"
        info = await probe(s, server.url("p2.bin", size=5000, ranges=0))
        assert info.size == 5000 and not info.resumable
        info = await probe(s, server.url("x", size=10, cd="real name.zip"))
        assert info.filename == "real name.zip"
        with pytest.raises(LinkExpiredError):
            await probe(s, f"http://127.0.0.1:{server.port}/expired/a.bin")


async def test_probe_follows_redirect(server):
    import aiohttp

    async with aiohttp.ClientSession() as s:
        info = await probe(s, f"http://127.0.0.1:{server.port}/redirect/r.bin?size=100")
        assert "/file/r.bin" in info.final_url and info.size == 100


# ---------------------------------------------------------------- downloads
@pytest.mark.parametrize("size", [1, 2, 1000, 300_000, 2_000_003])
async def test_byte_exact(server, tmp_path, size):
    d = make(server.url(f"exact{size}.bin", size=size, seed=size), tmp_path)
    path = await d.run()
    assert path.read_bytes() == server.content(size, size)
    assert not path.with_name(path.name + ".tdmpart").exists()
    assert not path.with_name(path.name + ".tdm").exists()
    assert d.status == "complete"


async def test_zero_byte_file(server, tmp_path):
    path = await make(server.url("empty.bin", size=0), tmp_path).run()
    assert path.read_bytes() == b""


async def test_uses_many_connections_and_splits(server, tmp_path):
    size = 1_000_000
    d = make(server.url("multi.bin", size=size, seed=7, rate=2_000_000), tmp_path, connections=16, min_split=8192)
    path = await d.run()
    assert sha(path) == server.sha256(size, 7)
    assert len(d.connections) == 16
    assert sum(c.downloaded for c in d.connections) == size


async def test_server_without_ranges_uses_single_connection(server, tmp_path):
    size = 200_000
    d = make(server.url("norange.bin", size=size, seed=3, ranges=0), tmp_path)
    path = await d.run()
    assert path.read_bytes() == server.content(size, 3)
    assert not d.resumable and len(d.connections) == 1


async def test_unknown_size(server, tmp_path):
    size = 123_457
    d = make(server.url("nolen.bin", size=size, seed=4, ranges=0, nolength=1), tmp_path)
    path = await d.run()
    assert path.read_bytes() == server.content(size, 4)
    assert d.size == size


async def test_retries_after_disconnects(server, tmp_path):
    size = 500_000
    d = make(server.url("flaky.bin", size=size, seed=5, fail_after=20_000, fail_times=6), tmp_path, connections=4)
    path = await d.run()
    assert sha(path) == server.sha256(size, 5)
    assert server.failures["flaky.bin"] == 6


async def test_pause_and_resume_byte_identical(server, tmp_path):
    size = 2_000_000
    url = server.url("resume.bin", size=size, seed=9, rate=1_000_000)
    d = make(url, tmp_path, connections=8)
    task = asyncio.create_task(d.run())
    while d.downloaded < size // 4:
        await asyncio.sleep(0.02)
    d.pause()
    assert await task is None and d.status == "paused"
    assert 0 < d.downloaded < size
    assert d.state_path.exists() and d.part_path.exists()

    # A new Download object (as after a restart of the app) picks the sidecar up.
    d2 = make(url, tmp_path, connections=8)
    path = await d2.run()
    assert sha(path) == server.sha256(size, 9)


async def test_hard_kill_resumes_from_sidecar(server, tmp_path):
    size = 1_500_000
    url = server.url("kill.bin", size=size, seed=11, rate=100_000)
    d = make(url, tmp_path)
    task = asyncio.create_task(d.run())
    await asyncio.sleep(0.5)
    task.cancel()  # not a pause: like killing the process
    with pytest.raises(asyncio.CancelledError):
        await task
    assert load_state(d.state_path) is not None
    path = await make(url, tmp_path).run()
    assert sha(path) == server.sha256(size, 11)


async def test_truncated_sidecar_restarts_cleanly(server, tmp_path):
    size = 600_000
    url = server.url("trunc.bin", size=size, seed=12, rate=100_000)
    d = make(url, tmp_path)
    task = asyncio.create_task(d.run())
    await asyncio.sleep(0.2)
    d.pause()
    assert await task is None
    d.state_path.write_text('{"url": "x", "segm')
    path = await make(url, tmp_path).run()
    assert sha(path) == server.sha256(size, 12)


async def test_changed_file_is_detected(server, tmp_path):
    size = 800_000
    url = server.url("change.bin", size=size, seed=13, rate=100_000)
    d = make(url, tmp_path)
    task = asyncio.create_task(d.run())
    await asyncio.sleep(0.2)
    d.pause()
    assert await task is None
    server.overrides["change.bin"]["etag"] = '"new-version"'
    try:
        with pytest.raises(FileChangedError):
            await make(url, tmp_path).run()
        path = await make(url, tmp_path, restart=True).run()
        assert sha(path) == server.sha256(size, 13)
    finally:
        server.overrides.pop("change.bin")


async def test_link_expiring_mid_download(server, tmp_path):
    url = server.url("exp.bin", size=3_000_000, seed=14, rate=500_000, expire_after=3)
    d = make(url, tmp_path, connections=8)
    with pytest.raises(LinkExpiredError):
        await d.run()
    assert d.status == "link_expired"


async def test_auto_rename_on_conflict(server, tmp_path):
    (tmp_path / "dup.bin").write_bytes(b"old")
    path = await make(server.url("dup.bin", size=100), tmp_path).run()
    assert path.name == "dup (2).bin"
    assert (tmp_path / "dup.bin").read_bytes() == b"old"


async def test_checksum(server, tmp_path):
    from tdm.engine.errors import ChecksumError

    url = server.url("sum.bin", size=5000, seed=2)
    path = await make(url, tmp_path, checksum=("sha256", server.sha256(5000, 2))).run()
    assert path.exists()
    with pytest.raises(ChecksumError):
        await make(url, tmp_path, checksum=("sha256", "00")).run()


async def test_speed_limit(server, tmp_path):
    import time

    size = 300_000
    d = make(server.url("slow.bin", size=size, seed=15), tmp_path, speed_limit=300_000, connections=4)
    t0 = time.monotonic()
    await d.run()
    assert time.monotonic() - t0 >= 0.7


async def test_server_connection_limit_does_not_fail_download(server, tmp_path):
    """Extra connections the server refuses are dropped; the rest finish the file."""
    size = 1_000_000
    d = make(server.url("limited.bin", size=size, seed=16, rate=400_000, max_conns=2), tmp_path, connections=8)
    path = await d.run()
    assert sha(path) == server.sha256(size, 16)
    assert any(c.info.startswith("Closed") for c in d.connections)
