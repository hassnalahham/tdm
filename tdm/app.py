"""Desktop app entry point: wires the engine thread, manager, IPC, scheduler and windows."""

from __future__ import annotations

import logging
import logging.handlers
import sys
import traceback
from datetime import datetime
from fnmatch import fnmatch

from tdm import APP_NAME, __version__
from tdm.paths import db_path, log_dir
from tdm.util import extension_of, filename_from_url, host_of

log = logging.getLogger("tdm")


def setup_logging() -> None:
    handler = logging.handlers.RotatingFileHandler(log_dir() / "tdm.log", maxBytes=2_000_000, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def install_crash_handler() -> None:
    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        path = log_dir() / f"crash-{datetime.now():%Y%m%d-%H%M%S}.log"
        try:
            path.write_text(f"TDM {__version__}\n{text}", encoding="utf-8")
        except OSError:
            pass
        log.error("unhandled exception\n%s", text)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance():
                QMessageBox.critical(None, "TDM", f"Something went wrong:\n{exc}\n\nA crash log was saved to:\n{path}")
        except Exception:
            pass

    sys.excepthook = hook


def capture_allowed(msg: dict, settings) -> tuple[bool, str]:
    """Apply the user's capture rules to an automatic browser capture."""
    if not msg.get("auto"):
        return True, ""  # explicit "Download with TDM" is always accepted
    browser = (msg.get("browser") or "").lower()
    if browser and browser not in settings.get("capture_browsers"):
        return False, "capture disabled for this browser"
    url = msg.get("url") or ""
    host = host_of(msg.get("referrer") or url)
    for pattern in (settings.get("capture_exclude_sites") or "").split():
        if fnmatch(host, pattern.lower()) or fnmatch(host_of(url), pattern.lower()):
            return False, "site excluded"
    name = msg.get("filename") or filename_from_url(url) or ""
    if extension_of(name) not in settings.capture_extensions():
        return False, "file type not captured"
    size = msg.get("fileSize") or 0
    min_kb = int(settings.get("capture_min_size_kb") or 0)
    if size and 0 < int(size) < min_kb * 1024:
        return False, "file too small"
    return True, ""


def capture_config(settings) -> dict:
    return {
        "extensions": sorted(settings.capture_extensions()),
        "minSizeKB": int(settings.get("capture_min_size_kb") or 0),
        "excludeSites": (settings.get("capture_exclude_sites") or "").split(),
        "altBypass": bool(settings.get("use_alt_bypass")),
    }


def run(minimized: bool = False, urls: list[str] | None = None) -> int:
    from tdm.integration.ipc import send_message

    urls = list(urls or [])
    # Single instance: hand over to the running app.
    try:
        if urls:
            for u in urls:
                send_message({"action": "add", "url": u})
        else:
            send_message({"action": "show"})
        return 0
    except ConnectionError:
        pass

    setup_logging()
    install_crash_handler()
    log.info("starting TDM %s", __version__)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from tdm.gui import icons, theme
    from tdm.gui.bridge import Bridge, EngineThread
    from tdm.gui.context import Context
    from tdm.gui.main_window import MainWindow
    from tdm.integration.clipboard import ClipboardMonitor
    from tdm.integration.ipc import IpcServer
    from tdm.manager.manager import DownloadManager
    from tdm.manager.scheduler import Scheduler
    from tdm.storage.db import Database
    from tdm.storage.settings import Settings

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)

    db = Database(db_path())
    settings = Settings(db)
    theme.apply(app, settings.get("theme"))
    app.setWindowIcon(icons.app_icon())

    engine = EngineThread()
    engine.start()
    manager = DownloadManager(db, settings)
    bridge = Bridge(engine)
    manager.add_listener(bridge.listener)
    ctx = Context(engine=engine, bridge=bridge, manager=manager, settings=settings)

    clipboard = ClipboardMonitor(settings)
    window = MainWindow(ctx, clipboard)

    def ipc_handler(msg: dict) -> dict:  # runs in the engine thread
        action = msg.get("action")
        if action == "ping":
            return {"ok": True, "app": APP_NAME, "version": __version__, "config": capture_config(settings)}
        if action not in ("add", "add_batch", "show"):
            return {"ok": False, "error": f"unknown action {action!r}"}
        if action == "add":
            ok, reason = capture_allowed(msg, settings)
            if not ok:
                return {"ok": False, "error": reason, "declined": True}
        bridge.later(lambda: window.handle_capture(msg))
        return {"ok": True}

    ipc = IpcServer(ipc_handler)
    try:
        engine.submit(ipc.start()).result(10)
    except Exception:
        log.exception("could not start the IPC server; browser integration is unavailable")
    scheduler = Scheduler(manager)
    engine.call(scheduler.start).result(5)

    if not minimized:
        window.show()
    for u in urls:
        QTimer.singleShot(300, lambda u=u: window.add_url(u))

    code = app.exec()

    log.info("shutting down")
    for coro in (scheduler.stop(), ipc.stop(), manager.shutdown()):
        try:
            engine.submit(coro).result(20)
        except Exception:
            log.exception("shutdown step failed")
    engine.stop()
    db.close()
    return code


def main() -> int:
    args = sys.argv[1:]
    minimized = "--minimized" in args
    urls = [a for a in args if not a.startswith("--")]
    return run(minimized=minimized, urls=urls)


if __name__ == "__main__":
    raise SystemExit(main())
