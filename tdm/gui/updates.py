"""Checks GitHub for a new TDM release, downloads it and installs it.

Automatic mode: checks shortly after start and then every few hours; a new
installer is downloaded in the background and installed as soon as no download
is running (TDM quits, the installer runs silently and starts TDM again).
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QMessageBox, QSystemTrayIcon

from tdm import __version__, updater

log = logging.getLogger(__name__)

FIRST_CHECK_MS = 20_000
CHECK_EVERY_S = 6 * 3600
IDLE_POLL_MS = 30_000
BUSY = ("downloading", "connecting", "finishing")


class UpdateController(QObject):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self.ctx = window.ctx
        self.s = self.ctx.settings
        self.busy = False
        self.ready: tuple[updater.Release, object] | None = None  # (release, installer path)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._idle = QTimer(self)
        self._idle.setInterval(IDLE_POLL_MS)
        self._idle.timeout.connect(self._install_when_idle)

    def start(self) -> None:
        if not updater.can_self_install():
            return  # running from source: only Help > Check for updates
        QTimer.singleShot(FIRST_CHECK_MS, self._tick)
        self._timer.start(15 * 60 * 1000)

    def _tick(self) -> None:
        if not self.s.get("update_check"):
            return
        last = float(self.s.get("update_last_check") or 0)
        if time.time() - last >= CHECK_EVERY_S:
            self.check(manual=False)

    # ------------------------------------------------------------------ check
    def check(self, manual: bool = True) -> None:
        if self.busy:
            if manual:
                self._notify("TDM is already checking for updates.")
            return
        if self.ready and manual:
            self._offer_install(*self.ready)
            return
        self.busy = True
        repo = self.s.get("update_repo") or updater.DEFAULT_REPO
        token = updater.get_token()

        async def work():
            async with self.ctx.manager.session_factory() as session:
                return await updater.latest_release(session, repo, token)

        def done(release):
            self.busy = False
            self.s.set("update_last_check", time.time())
            if release is None or not updater.is_newer(release.version):
                log.info("update: up to date (%s)", __version__)
                if manual:
                    QMessageBox.information(self.window, "Check for updates",
                                            f"You are running the latest version ({__version__}).")
                return
            log.info("update: %s available", release.version)
            self._found(release, manual)

        def failed(exc):
            self.busy = False
            log.warning("update check failed: %s", exc)
            if manual:
                QMessageBox.warning(self.window, "Check for updates", f"Could not check for updates:\n{exc}")

        self.ctx.run(work(), done, failed)

    def _found(self, release: updater.Release, manual: bool) -> None:
        if not updater.can_self_install():
            if manual:
                QMessageBox.information(
                    self.window, "Update available",
                    f"TDM {release.version} is available (you have {__version__}).\n\n"
                    f"This copy runs from source, so it can't install updates itself.\n{release.page_url}")
            return
        if manual:
            notes = release.notes.strip()
            if len(notes) > 800:
                notes = notes[:800] + "..."
            answer = QMessageBox.question(
                self.window, "Update available",
                f"TDM {release.version} is available (you have {__version__}).\n\n{notes}\n\n"
                "Download and install it now? TDM will restart.")
            if answer != QMessageBox.StandardButton.Yes:
                return
            self._download(release, install_now=True)
        elif self.s.get("update_auto_install"):
            self._download(release, install_now=False)
        else:
            self._notify(f"TDM {release.version} is available. Use Help > Check for updates to install it.")

    # --------------------------------------------------------------- download
    def _download(self, release: updater.Release, install_now: bool) -> None:
        self.busy = True
        token = updater.get_token()
        self.window.statusBar().showMessage(f"Downloading TDM {release.version}...")

        async def work():
            async with self.ctx.manager.session_factory() as session:
                return await updater.download_installer(session, release, token)

        def done(path):
            self.busy = False
            self.ready = (release, path)
            self.window.statusBar().showMessage(f"TDM {release.version} is ready to install", 8000)
            if install_now:
                self.install()
            else:
                self._notify(f"TDM {release.version} was downloaded and will be installed when your "
                             "downloads finish.")
                self._idle.start()
                self._install_when_idle()

        def failed(exc):
            self.busy = False
            log.warning("update download failed: %s", exc)
            self.window.statusBar().showMessage(f"Update download failed: {exc}", 8000)
            if install_now:
                QMessageBox.warning(self.window, "Update", f"Could not download the update:\n{exc}")

        self.ctx.run(work(), done, failed)

    # ---------------------------------------------------------------- install
    def _install_when_idle(self) -> None:
        if not self.ready:
            self._idle.stop()
            return

        def check(busy: bool):
            if not busy:
                self._idle.stop()
                self.install()

        self.ctx.call(lambda: any(r["status"] in BUSY for r in self.ctx.manager.items.values()), on_done=check)

    def _offer_install(self, release, path) -> None:
        answer = QMessageBox.question(self.window, "Update ready",
                                      f"TDM {release.version} is downloaded. Install it now? TDM will restart.")
        if answer == QMessageBox.StandardButton.Yes:
            self.install()

    def install(self) -> None:
        if not self.ready:
            return
        release, path = self.ready
        try:
            updater.launch_installer(path)
        except OSError as e:
            QMessageBox.warning(self.window, "Update", f"Could not start the installer:\n{e}")
            return
        log.info("update: quitting to install %s", release.version)
        self.window.quit_app()

    def _notify(self, text: str) -> None:
        tray = getattr(self.window, "tray", None)
        if tray and tray.supportsMessages():
            tray.showMessage("TDM update", text, QSystemTrayIcon.MessageIcon.Information, 8000)
        else:
            self.window.statusBar().showMessage(text, 10000)
