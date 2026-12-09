import asyncio
from datetime import datetime, time

import pytest

from tdm.engine.worker import RetryPolicy
from tdm.manager.manager import DownloadManager
from tdm.manager.scheduler import Scheduler, crossed, day_allowed
from tdm.storage.db import MAIN_QUEUE, Database
from tdm.storage.settings import Settings


@pytest.fixture
def mgr(tmp_path):
    db = Database(tmp_path / "t.db")
    settings = Settings(db)
    settings.set("download_dir", str(tmp_path / "dl"))
    settings.set("min_split_kb", 16)
    m = DownloadManager(db, settings, retry_policy=RetryPolicy(2, 0.01, 0.02), state_interval=0.05)
    events = []
    m.add_listener(lambda e, d: events.append((e, d)))
    m.events = events
    yield m
    db.close()


async def wait_for(cond, timeout=10):
    end = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > end:
            raise TimeoutError
        await asyncio.sleep(0.02)


def test_db_migrations_and_defaults(tmp_path):
    db = Database(tmp_path / "a.db")
    assert db.version == 1
    names = [q["name"] for q in db.list_queues()]
    assert names == ["Main queue", "Synchronization queue"]
    s = Settings(db)
    assert s.get("max_connections") == 8
    s.set("max_connections", 16)
    assert Settings(db).get("max_connections") == 16
    db.close()


def test_categories(mgr, tmp_path):
    c = mgr.categories
    assert c.category_for("a.ZIP") == "Compressed"
    assert c.category_for("movie.mkv") == "Video"
    assert c.category_for("unknown.xyz") == "General"
    assert c.folder_for("Music") == tmp_path / "dl" / "Music"
    c.remember_folder("Music", str(tmp_path / "mus"))
    assert c.folder_for("Music") == tmp_path / "mus"


async def test_add_and_complete(mgr, server):
    i = mgr.add(server.url("m1.zip", size=300_000, seed=21))
    await wait_for(lambda: mgr.items[i]["status"] == "complete")
    item = mgr.items[i]
    assert item["category"] == "Compressed"
    assert ("complete", {"id": i, "path": str(mgr.categories.folder_for("Compressed") / "m1.zip")}) in mgr.events
    assert (mgr.categories.folder_for("Compressed") / "m1.zip").read_bytes() == server.content(300_000, 21)
    # persisted
    assert mgr.db.get_download(i)["status"] == "complete"


async def test_max_active(mgr, server):
    mgr.settings.set("max_active", 2)
    ids = [mgr.add(server.url(f"ma{n}.bin", size=400_000, seed=30 + n, rate=200_000)) for n in range(4)]
    await asyncio.sleep(0.1)
    assert len(mgr.tasks) == 2
    await wait_for(lambda: all(mgr.items[i]["status"] == "complete" for i in ids), timeout=30)


async def test_stop_and_resume(mgr, server):
    size = 1_000_000
    i = mgr.add(server.url("sr.bin", size=size, seed=40, rate=100_000))
    await wait_for(lambda: mgr.live(i)["downloaded"] > 50_000)
    mgr.stop(i)
    await wait_for(lambda: mgr.items[i]["status"] == "paused")
    assert 0 < mgr.items[i]["downloaded"] < size
    mgr.start(i)
    await wait_for(lambda: mgr.items[i]["status"] == "complete", timeout=30)


async def test_resume_while_pause_winds_down(mgr, server):
    """Pause marks the download paused before its task has ended; the UI must show it as
    not running, and an immediate Resume must still start it again."""
    size = 1_000_000
    i = mgr.add(server.url("wd.bin", size=size, seed=41, rate=100_000))
    await wait_for(lambda: mgr.live(i)["downloaded"] > 50_000)
    d = mgr.downloads[i]
    mgr.stop(i)
    d._set_status("paused")  # the state the engine reports before its task finishes
    assert i in mgr.tasks
    assert not mgr.is_running(i) and mgr.live(i)["running"] is False
    mgr.start(i)  # clicked Resume inside the gap
    await wait_for(lambda: mgr.items[i]["status"] == "complete", timeout=30)


async def test_queue_runs_in_order_and_finishes(mgr, server):
    ids = [mgr.add(server.url(f"q{n}.bin", size=50_000, seed=50 + n), start=False) for n in range(3)]
    mgr.add_to_queue(ids, MAIN_QUEUE)
    mgr.set_queue_order(MAIN_QUEUE, list(reversed(ids)))
    order = []
    mgr.add_listener(lambda e, d: order.append(d["id"]) if e == "started" else None)
    mgr.start_queue(MAIN_QUEUE)
    await wait_for(lambda: any(e == "queue_finished" for e, _ in mgr.events), timeout=30)
    assert order == list(reversed(ids))
    assert all(mgr.items[i]["status"] == "complete" for i in ids)


async def test_link_expired_and_refresh(mgr, server):
    i = mgr.add(f"http://127.0.0.1:{server.port}/expired/x.bin")
    await wait_for(lambda: mgr.items[i]["status"] == "link_expired")
    mgr.update_url(i, server.url("x.bin", size=10_000, seed=60))
    assert mgr.items[i]["status"] == "paused"
    mgr.start(i)
    await wait_for(lambda: mgr.items[i]["status"] == "complete")


async def test_delete_removes_partial_files(mgr, server):
    i = mgr.add(server.url("del.bin", size=2_000_000, seed=70, rate=100_000))
    await wait_for(lambda: mgr.live(i)["downloaded"] > 20_000)
    item = dict(mgr.items[i])
    await mgr.delete([i])
    assert i not in mgr.items
    for p in mgr._side_files(item):
        assert not p.exists()


async def test_restart_recovers_after_crash(tmp_path, server):
    db = Database(tmp_path / "c.db")
    s = Settings(db)
    s.set("download_dir", str(tmp_path / "dl"))
    m = DownloadManager(db, s, state_interval=0.05)
    i = m.add(server.url("crash.bin", size=1_000_000, seed=80, rate=100_000))
    await wait_for(lambda: m.live(i)["downloaded"] > 50_000)
    await m.shutdown()
    m2 = DownloadManager(db, s, state_interval=0.05)
    assert m2.items[i]["status"] == "paused"
    m2.start(i)
    await wait_for(lambda: m2.items[i]["status"] == "complete", timeout=30)
    path = tmp_path / "dl" / "Compressed" / "crash.bin"
    assert path.read_bytes() == server.content(1_000_000, 80)
    db.close()


# ---------------------------------------------------------------- scheduler
def test_crossed():
    at = time(2, 0)
    assert crossed(at, datetime(2026, 1, 1, 1, 59), datetime(2026, 1, 1, 2, 0))
    assert not crossed(at, datetime(2026, 1, 1, 2, 0), datetime(2026, 1, 1, 2, 5))
    assert crossed(at, datetime(2026, 1, 1, 23, 59), datetime(2026, 1, 2, 2, 1))


def test_days():
    q = {"mode": "daily", "days": "Mon,Tue"}
    assert day_allowed(q, datetime(2026, 12, 7))  # Monday
    assert not day_allowed(q, datetime(2026, 12, 9))  # Wednesday
    assert day_allowed({"mode": "once", "days": ""}, datetime(2026, 12, 9))


async def test_scheduler_tick_starts_and_stops_queue(mgr):
    mgr.update_queue(MAIN_QUEUE, start_enabled=1, start_time="02:00", stop_enabled=1, stop_time="07:00",
                     days="Mon,Tue,Wed,Thu,Fri,Sat,Sun")
    started = []
    mgr.start_queue = lambda q: started.append(("start", q))
    mgr.stop_queue = lambda q: started.append(("stop", q))
    sch = Scheduler(mgr)
    sch.tick(datetime(2026, 12, 8, 1, 59, 50), datetime(2026, 12, 8, 2, 0, 5))
    sch.tick(datetime(2026, 12, 8, 6, 59, 50), datetime(2026, 12, 8, 7, 0, 5))
    assert started == [("start", MAIN_QUEUE), ("stop", MAIN_QUEUE)]
