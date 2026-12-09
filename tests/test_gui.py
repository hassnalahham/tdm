"""pytest-qt smoke tests: every window opens, and a download runs through the GUI wiring."""

import time

import pytest

pytest.importorskip("PySide6")

from tdm.app import capture_allowed  # noqa: E402
from tdm.engine.worker import RetryPolicy  # noqa: E402
from tdm.gui.bridge import Bridge, EngineThread  # noqa: E402
from tdm.gui.context import Context  # noqa: E402
from tdm.manager.manager import DownloadManager  # noqa: E402
from tdm.storage.db import Database  # noqa: E402
from tdm.storage.settings import Settings  # noqa: E402


@pytest.fixture
def ctx(tmp_path, qapp):
    from tdm.gui import theme

    theme.apply(qapp, "light")
    db = Database(tmp_path / "g.db")
    s = Settings(db)
    s.set("download_dir", str(tmp_path / "dl"))
    s.set("show_file_info_dialog", False)
    s.set("minimize_to_tray", False)
    engine = EngineThread()
    engine.start()
    m = DownloadManager(db, s, retry_policy=RetryPolicy(2, 0.01, 0.02), state_interval=0.05)
    bridge = Bridge(engine)
    m.add_listener(bridge.listener)
    c = Context(engine, bridge, m, s)
    yield c
    engine.submit(m.shutdown()).result(10)
    engine.stop()
    db.close()


def _wait(qtbot, cond, timeout=15000):
    qtbot.waitUntil(cond, timeout=timeout)


def test_main_window_download_flow(qtbot, ctx, server):
    from tdm.gui.main_window import MainWindow

    w = MainWindow(ctx)
    qtbot.addWidget(w)
    w.show()
    url = server.url("gui.zip", size=400_000, seed=5)
    download_id = ctx.engine.call(ctx.manager.add, url).result(5)
    _wait(qtbot, lambda: ctx.manager.items[download_id]["status"] == "complete")
    w.refresh()
    assert w.model.rowCount() == 1
    assert w.model.rows[0]["status"] == "complete"
    # categories filter: Compressed shows it, Video doesn't
    w.proxy.set_filter("all", "Video")
    assert w.proxy.rowCount() == 0
    w.proxy.set_filter("finished", "Compressed")
    assert w.proxy.rowCount() == 1
    w._quitting = True
    w.tray and w.tray.hide()


def test_progress_window_shows_segments(qtbot, ctx, server):
    from tdm.gui.progress_window import ProgressWindow

    url = server.url("pw.bin", size=2_000_000, seed=6, rate=200_000)
    download_id = ctx.engine.call(ctx.manager.add, url).result(5)
    pw = ProgressWindow(ctx, download_id)
    qtbot.addWidget(pw)
    pw.show()
    _wait(qtbot, lambda: pw.table.rowCount() > 1 and bool(pw.segment_bar.segments))
    assert "pw.bin" in pw.windowTitle()
    ctx.engine.call(ctx.manager.stop, download_id).result(5)
    _wait(qtbot, lambda: ctx.manager.items[download_id]["status"] == "paused")
    pw.refresh()
    assert pw.pause_btn.text() == "Resume"


def test_dialogs_open(qtbot, ctx):
    from tdm.gui.dialogs import BatchDialog, CountdownDialog, LinkListDialog, expand_pattern
    from tdm.gui.file_info_dialog import FileInfoDialog
    from tdm.gui.options_dialog import OptionsDialog
    from tdm.gui.scheduler_dialog import SchedulerDialog

    opts = OptionsDialog(ctx.settings)
    qtbot.addWidget(opts)
    opts.max_conn.setValue(16)
    opts._save()
    assert ctx.settings.get("max_connections") == 16

    sch = SchedulerDialog(ctx)
    qtbot.addWidget(sch)
    sch.start_on.setChecked(True)
    sch.parallel.setValue(3)
    sch._apply()
    assert ctx.manager.queues.get(1)["max_parallel"] == 3
    assert ctx.manager.queues.get(1)["start_enabled"] == 1

    fi = FileInfoDialog(ctx.manager.categories, ctx.manager.queues.all(), "http://x/a.mp3", "a.mp3", 1000, True)
    qtbot.addWidget(fi)
    assert fi.category.currentText() == "Music"
    fi.category.setCurrentText("Video")
    assert fi.path.parent.name == "Video"

    assert expand_pattern("http://s/img_*.jpg", "numbers", 1, 3, 3) == [
        "http://s/img_001.jpg", "http://s/img_002.jpg", "http://s/img_003.jpg"]
    assert len(expand_pattern("http://s/*.jpg", "letters", "a", "e")) == 5
    b = BatchDialog()
    qtbot.addWidget(b)
    ll = LinkListDialog(["http://a/x.zip", "http://a/page.html"], [], filter_exts={"zip"})
    qtbot.addWidget(ll)
    assert ll.urls == ["http://a/x.zip"]
    cd = CountdownDialog("Shut down", 1)
    qtbot.addWidget(cd)
    with qtbot.waitSignal(cd.accepted, timeout=3000):
        cd.show()


def test_capture_rules(ctx):
    s = ctx.settings
    assert capture_allowed({"auto": True, "url": "https://a.com/f.zip"}, s)[0]
    assert not capture_allowed({"auto": True, "url": "https://a.com/page.html"}, s)[0]
    assert capture_allowed({"url": "https://a.com/page.html"}, s)[0]  # explicit request
    s.set("capture_exclude_sites", "*.example.com")
    assert not capture_allowed({"auto": True, "url": "https://dl.example.com/f.zip"}, s)[0]
    s.set("capture_min_size_kb", 100)
    assert not capture_allowed({"auto": True, "url": "https://b.com/f.zip", "fileSize": 1000}, s)[0]


def test_icons_render(qapp):
    from tdm.gui import icons

    for name in ("add", "resume", "stop", "stop_all", "delete", "delete_completed", "options", "scheduler",
                 "start_queue", "stop_queue", "folder", "queue", "Video", "Music"):
        assert not icons.icon(name).isNull()
    assert not icons.app_pixmap(64, 0.5).isNull()
