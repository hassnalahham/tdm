"""The small per-download progress window."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from tdm.gui import icons
from tdm.gui.context import Context
from tdm.gui.widgets.elided_label import ElidedLabel
from tdm.gui.widgets.segment_bar import SegmentBar
from tdm.util import format_eta, format_size, host_of

STATUS_TEXT = {
    "queued": "Waiting for a free slot...",
    "connecting": "Connecting...",
    "downloading": "Receiving data...",
    "finishing": "Finishing...",
    "paused": "Paused",
    "complete": "Complete",
    "error": "Error",
    "link_expired": "Link expired",
}


class ProgressWindow(QDialog):
    closedFor = Signal(int)

    def __init__(self, ctx: Context, download_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.WindowMinimizeButtonHint
                         | Qt.WindowType.WindowCloseButtonHint)
        self.ctx = ctx
        self.download_id = download_id
        self.setWindowIcon(icons.app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._details = True
        self._last_status = None

        # --- tab 1: download status
        self.url_label = ElidedLabel()
        self.f_status = QLabel()
        self.f_size = QLabel()
        self.f_done = QLabel()
        self.f_rate = QLabel()
        self.f_left = QLabel()
        self.f_resume = QLabel()
        form = QFormLayout()
        form.setHorizontalSpacing(24)
        for label, w in (("Status", self.f_status), ("File size", self.f_size), ("Downloaded", self.f_done),
                         ("Transfer rate", self.f_rate), ("Time left", self.f_left),
                         ("Resume capability", self.f_resume)):
            form.addRow(label, w)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(16)

        self.toggle_btn = QPushButton("« Hide details")
        self.toggle_btn.clicked.connect(self._toggle_details)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setProperty("primary", True)
        self.pause_btn.clicked.connect(self._pause_resume)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel)
        buttons = QHBoxLayout()
        buttons.addWidget(self.toggle_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.pause_btn)
        buttons.addWidget(self.cancel_btn)

        status_tab = QWidget()
        st = QVBoxLayout(status_tab)
        st.addWidget(self.url_label)
        st.addLayout(form)
        st.addWidget(self.bar)
        st.addLayout(buttons)

        # --- tab 2: speed limiter
        self.use_limit = QCheckBox("Use speed limiter")
        self.limit_kb = QSpinBox()
        self.limit_kb.setRange(1, 10_000_000)
        self.limit_kb.setSuffix(" KB/sec")
        self.remember_limit = QCheckBox("Remember the speed limit for this server")
        item = ctx.manager.items.get(download_id, {})
        current = int(item.get("speed_limit") or 0)
        self.use_limit.setChecked(current > 0)
        self.limit_kb.setValue(current // 1024 if current else 500)
        self.limit_kb.setEnabled(current > 0)
        self.use_limit.toggled.connect(self.limit_kb.setEnabled)
        apply_limit = QPushButton("Apply")
        apply_limit.clicked.connect(self._apply_limit)
        limit_tab = QWidget()
        lt = QFormLayout(limit_tab)
        lt.addRow(self.use_limit)
        lt.addRow("Maximum download speed", self.limit_kb)
        lt.addRow(self.remember_limit)
        lt.addRow(apply_limit)

        # --- tab 3: options on completion
        self.opt_complete_dialog = QCheckBox("Show download complete dialog")
        self.opt_complete_dialog.setChecked(bool(ctx.settings.get("show_complete_dialog")))
        self.opt_exit = QCheckBox("Exit TDM when done")
        self.opt_shutdown = QCheckBox("Turn off computer when done")
        self.opt_force = QCheckBox("Force processes to terminate")
        self.opt_force.setEnabled(False)
        self.opt_shutdown.toggled.connect(self.opt_force.setEnabled)
        opt_tab = QWidget()
        ot = QVBoxLayout(opt_tab)
        for w in (self.opt_complete_dialog, self.opt_exit, self.opt_shutdown):
            ot.addWidget(w)
        force_row = QHBoxLayout()
        force_row.addSpacing(20)
        force_row.addWidget(self.opt_force)
        ot.addLayout(force_row)
        ot.addStretch(1)

        tabs = QTabWidget()
        tabs.addTab(status_tab, "Download status")
        tabs.addTab(limit_tab, "Speed Limiter")
        tabs.addTab(opt_tab, "Options on completion")

        # --- details
        self.details = QWidget()
        dl = QVBoxLayout(self.details)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(QLabel("Start positions and download progress by connections"))
        self.segment_bar = SegmentBar()
        dl.addWidget(self.segment_bar)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["N.", "Downloaded", "Info"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 40)
        self.table.setColumnWidth(1, 110)
        dl.addWidget(self.table)

        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(self.details, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()
        self.resize(QSize(480, 540))

    # ------------------------------------------------------------- behaviour
    def options(self) -> dict:
        return {
            "complete_dialog": self.opt_complete_dialog.isChecked(),
            "exit": self.opt_exit.isChecked(),
            "shutdown": self.opt_shutdown.isChecked(),
            "force": self.opt_force.isChecked(),
        }

    def _toggle_details(self) -> None:
        self._details = not self._details
        self.details.setVisible(self._details)
        self.toggle_btn.setText("« Hide details" if self._details else "Show details »")
        self.adjustSize()
        self.resize(480, 540 if self._details else 340)

    def _pause_resume(self) -> None:
        row = self.ctx.manager.live(self.download_id)
        if not row:
            return
        if row["running"] or row["status"] == "queued":
            if row.get("resumable") == 0 and row["status"] == "downloading":
                ans = QMessageBox.warning(self, "TDM", "This download cannot be resumed. Stop anyway?",
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if ans != QMessageBox.StandardButton.Yes:
                    return
            self.ctx.call(self.ctx.manager.stop, self.download_id)
        else:
            self.ctx.call(self.ctx.manager.start, self.download_id)

    def _cancel(self) -> None:
        row = self.ctx.manager.live(self.download_id)
        if row and row.get("downloaded") and row["status"] != "complete":
            box = QMessageBox(QMessageBox.Icon.Question, "TDM", "Keep the partially downloaded file?",
                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                              | QMessageBox.StandardButton.Cancel, self)
            box.setInformativeText("Yes keeps it so the download can be resumed later.")
            ans = box.exec()
            if ans == QMessageBox.StandardButton.Cancel:
                return
            if ans == QMessageBox.StandardButton.No:
                self.ctx.run(self.ctx.manager.delete([self.download_id]))
                self.close()
                return
        self.ctx.call(self.ctx.manager.stop, self.download_id)
        self.close()

    def _apply_limit(self) -> None:
        bps = self.limit_kb.value() * 1024 if self.use_limit.isChecked() else 0
        self.ctx.call(self.ctx.manager.set_speed_limit, self.download_id, bps)
        if self.remember_limit.isChecked():
            row = self.ctx.manager.items.get(self.download_id)
            if row:
                limits = dict(self.ctx.settings.get("server_speed_limits") or {})
                host = host_of(row["url"])
                if bps:
                    limits[host] = self.limit_kb.value()
                else:
                    limits.pop(host, None)
                self.ctx.settings.set("server_speed_limits", limits)

    def refresh(self) -> None:
        row = self.ctx.manager.live(self.download_id)
        if row is None:
            self.close()
            return
        size, done = row.get("size"), row.get("downloaded") or 0
        pct = done / size * 100 if size else None
        name = row["filename"]
        self.setWindowTitle(f"{pct:.0f}% {name}" if pct is not None else name)
        self.url_label.setText(row["url"])
        status = row["status"]
        text = STATUS_TEXT.get(status, status)
        if status in ("error", "link_expired") and row.get("error"):
            text = f"{text}: {row['error']}"
        self.f_status.setText(text)
        self.f_size.setText(format_size(size) if size is not None else "Unknown")
        self.f_done.setText(f"{format_size(done)} ({pct:.2f} %)" if pct is not None else format_size(done))
        self.f_rate.setText(f"{format_size(row['speed'])}/sec" if row.get("speed") else "")
        self.f_left.setText(format_eta(row.get("eta")))
        res = row.get("resumable")
        self.f_resume.setText({1: "Yes", 0: "No"}.get(res, "Unknown"))
        if size:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done / size * 1000))
        elif status == "downloading":
            self.bar.setRange(0, 0)  # busy indicator
        running = row["running"] or status == "queued"
        self.pause_btn.setText("Pause" if running else "Resume")
        self.pause_btn.setEnabled(status != "complete")

        self.segment_bar.set_data(size, row["segments"], row["connections"])
        conns = row["connections"]
        self.table.setRowCount(len(conns))
        for r, (n, cdone, info, _start) in enumerate(conns):
            for c, val in enumerate((str(n), format_size(cdone), info)):
                item = self.table.item(r, c)
                if item is None:
                    self.table.setItem(r, c, QTableWidgetItem(val))
                elif item.text() != val:
                    item.setText(val)

    def closeEvent(self, event) -> None:
        self.timer.stop()
        self.closedFor.emit(self.download_id)
        super().closeEvent(event)
