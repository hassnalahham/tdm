"""System tray icon with a progress ring and quick actions."""

from __future__ import annotations

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QInputDialog, QMenu, QSystemTrayIcon

from tdm.gui import icons
from tdm.util import format_speed


class Tray(QSystemTrayIcon):
    def __init__(self, window) -> None:
        super().__init__(icons.app_icon(), window)
        self.window = window
        self.ctx = window.ctx
        self._last_progress: int | None = -1

        menu = QMenu()
        menu.addAction("Open TDM", window.show_and_raise)
        menu.addAction(icons.icon("add"), "Add URL...", window.add_url)
        limiter = menu.addMenu("Speed limiter")
        self.limit_on = QAction("Turn on", limiter, checkable=True)
        self.limit_on.triggered.connect(lambda on: self.ctx.call(self.ctx.manager.set_speed_limiter, on))
        limiter.addAction(self.limit_on)
        limiter.addAction("Settings...", self._limit_settings)
        limiter.aboutToShow.connect(lambda: self.limit_on.setChecked(bool(self.ctx.settings.get("speed_limit_enabled"))))
        menu.addAction(icons.icon("start_queue"), "Start queue", window.start_main_queue)
        menu.addAction(icons.icon("stop_all"), "Stop all", window.stop_all)
        menu.addSeparator()
        menu.addAction("Exit", window.quit_app)
        self._menu = menu
        self.setContextMenu(menu)
        self.activated.connect(self._activated)
        self.setToolTip("TDM")

    def _activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.window.toggle_visible()

    def _limit_settings(self) -> None:
        kbps, ok = QInputDialog.getInt(None, "Speed limiter", "Maximum download speed (KB/sec):",
                                       int(self.ctx.settings.get("speed_limit_kbps")), 1, 10_000_000)
        if ok:
            self.ctx.call(self.ctx.manager.set_speed_limiter, True, kbps)

    def refresh(self, rows: list[dict], totals: dict) -> None:
        active = [r for r in rows if r["status"] in ("downloading", "connecting")]
        speed = totals["speed"]
        tip = f"TDM — {len(active)} downloading, {format_speed(speed) or '0 B/s'}" if active else "TDM"
        self.setToolTip(tip)
        sized = [r for r in active if r.get("size")]
        progress = None
        if sized:
            progress = sum(r["downloaded"] for r in sized) / max(1, sum(r["size"] for r in sized))
        key = None if progress is None and not active else int((progress or 0) * 50)
        if key != self._last_progress:
            self._last_progress = key
            if key is None:
                self.setIcon(icons.app_icon())
            else:
                self.setIcon(QIcon(icons.app_pixmap(64, progress if progress is not None else 0.05)))
