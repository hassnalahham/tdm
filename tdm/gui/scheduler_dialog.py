"""Scheduler: queues, their schedule, and the files in each queue."""

from __future__ import annotations

from PySide6.QtCore import QTime, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from tdm.gui import icons
from tdm.gui.context import Context
from tdm.manager.queue import BUILTIN_QUEUES, DAY_NAMES

POWER_ACTIONS = [("Shut down", "shutdown"), ("Sleep", "sleep"), ("Hibernate", "hibernate")]


class SchedulerDialog(QDialog):
    def __init__(self, ctx: Context, parent: QWidget | None = None, select_queue: int | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Scheduler")
        self.resize(720, 470)

        # --- left: queues
        self.queue_list = QListWidget()
        self.queue_list.currentItemChanged.connect(lambda *_: self._load())
        new_q = QPushButton("New queue")
        new_q.clicked.connect(self._new_queue)
        self.del_q = QPushButton("Delete")
        self.del_q.clicked.connect(self._delete_queue)
        left = QVBoxLayout()
        left.addWidget(QLabel("Queues"))
        left.addWidget(self.queue_list, 1)
        left.addWidget(new_q)
        left.addWidget(self.del_q)

        # --- schedule tab
        sched = QWidget()
        sl = QVBoxLayout(sched)
        self.once = QRadioButton("One-time downloading")
        self.daily = QRadioButton("Daily")
        grp = QButtonGroup(self)
        grp.addButton(self.once)
        grp.addButton(self.daily)
        self.days = {d: QCheckBox(d) for d in DAY_NAMES}
        days_row = QHBoxLayout()
        days_row.addWidget(self.daily)
        for cb in self.days.values():
            days_row.addWidget(cb)
            self.daily.toggled.connect(cb.setEnabled)
        days_row.addStretch(1)
        sl.addWidget(self.once)
        sl.addLayout(days_row)

        self.start_on = QCheckBox("Start download at")
        self.start_time = QTimeEdit()
        self.start_time.setDisplayFormat("hh:mm AP")
        self.stop_on = QCheckBox("Stop download at")
        self.stop_time = QTimeEdit()
        self.stop_time.setDisplayFormat("hh:mm AP")
        for cb, te in ((self.start_on, self.start_time), (self.stop_on, self.stop_time)):
            row = QHBoxLayout()
            row.addWidget(cb)
            row.addWidget(te)
            row.addStretch(1)
            cb.toggled.connect(te.setEnabled)
            sl.addLayout(row)

        self.retries = QSpinBox()
        self.retries.setRange(0, 999)
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 32)
        for pre, spin, post in (("Retry each failed file", self.retries, "times"),
                                ("Download", self.parallel, "files at the same time")):
            row = QHBoxLayout()
            row.addWidget(QLabel(pre))
            row.addWidget(spin)
            row.addWidget(QLabel(post))
            row.addStretch(1)
            sl.addLayout(row)
        self.exit_done = QCheckBox("Exit TDM when done")
        sl.addWidget(self.exit_done)
        self.off_done = QCheckBox("Turn off computer when done")
        self.power = QComboBox()
        for label, key in POWER_ACTIONS:
            self.power.addItem(label, key)
        self.off_done.toggled.connect(self.power.setEnabled)
        row = QHBoxLayout()
        row.addWidget(self.off_done)
        row.addWidget(self.power)
        row.addStretch(1)
        sl.addLayout(row)
        sl.addStretch(1)

        # --- files tab
        files = QWidget()
        fl = QHBoxLayout(files)
        self.files = QListWidget()
        self.files.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.files.model().rowsMoved.connect(lambda *_: self._save_order())
        fl.addWidget(self.files, 1)
        fb = QVBoxLayout()
        up = QPushButton("▲")
        up.setToolTip("Move up")
        up.clicked.connect(lambda: self._move(-1))
        down = QPushButton("▼")
        down.setToolTip("Move down")
        down.clicked.connect(lambda: self._move(1))
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove_files)
        for b in (up, down, remove):
            fb.addWidget(b)
        fb.addStretch(1)
        fl.addLayout(fb)

        self.tabs = QTabWidget()
        self.tabs.addTab(sched, "Schedule")
        self.tabs.addTab(files, "Files in the queue")

        top = QHBoxLayout()
        top.addLayout(left, 1)
        top.addWidget(self.tabs, 3)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        for text, fn in (("Start now", self._start_now), ("Stop", self._stop), ("Apply", self._apply),
                         ("Close", self.close)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            if text == "Apply":
                b.setProperty("primary", True)
            bottom.addWidget(b)

        lay = QVBoxLayout(self)
        lay.addLayout(top, 1)
        lay.addLayout(bottom)

        self.ctx.bridge.event.connect(self._on_event)
        self._fill_queues(select_queue)

    # ---------------------------------------------------------------- queues
    def _fill_queues(self, select: int | None = None) -> None:
        current = select or self.queue_id
        self.queue_list.blockSignals(True)
        self.queue_list.clear()
        for q in self.ctx.manager.queues.all():
            item = QListWidgetItem(icons.icon("queue"), q["name"])
            item.setData(Qt.ItemDataRole.UserRole, q["id"])
            self.queue_list.addItem(item)
            if q["id"] == current:
                self.queue_list.setCurrentItem(item)
        if self.queue_list.currentRow() < 0 and self.queue_list.count():
            self.queue_list.setCurrentRow(0)
        self.queue_list.blockSignals(False)
        self._load()

    @property
    def queue_id(self) -> int | None:
        item = self.queue_list.currentItem() if hasattr(self, "queue_list") else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _load(self) -> None:
        q = self.ctx.manager.queues.get(self.queue_id) if self.queue_id else None
        if not q:
            return
        self.del_q.setEnabled(q["id"] not in BUILTIN_QUEUES)
        (self.once if q.get("mode") == "once" else self.daily).setChecked(True)
        days = set((q.get("days") or "").split(","))
        for d, cb in self.days.items():
            cb.setChecked(d in days)
            cb.setEnabled(q.get("mode") != "once")
        self.start_on.setChecked(bool(q.get("start_enabled")))
        self.stop_on.setChecked(bool(q.get("stop_enabled")))
        self.start_time.setTime(QTime.fromString(q.get("start_time") or "02:00", "HH:mm"))
        self.stop_time.setTime(QTime.fromString(q.get("stop_time") or "07:00", "HH:mm"))
        self.start_time.setEnabled(self.start_on.isChecked())
        self.stop_time.setEnabled(self.stop_on.isChecked())
        self.retries.setValue(int(q.get("retries") or 0))
        self.parallel.setValue(int(q.get("max_parallel") or 1))
        action = q.get("on_complete") or "none"
        self.exit_done.setChecked(action == "exit")
        self.off_done.setChecked(action in ("shutdown", "sleep", "hibernate"))
        self.power.setEnabled(self.off_done.isChecked())
        idx = self.power.findData(action)
        self.power.setCurrentIndex(idx if idx >= 0 else 0)
        self._load_files()

    def _load_files(self) -> None:
        self.files.clear()
        m = self.ctx.manager
        for did in m.queue_members(self.queue_id):
            row = m.items.get(did)
            if row:
                item = QListWidgetItem(f"{row['filename']}    —  {row['status']}")
                item.setData(Qt.ItemDataRole.UserRole, did)
                self.files.addItem(item)

    def _new_queue(self) -> None:
        name, ok = QInputDialog.getText(self, "New queue", "Queue name:")
        if ok and name.strip():
            fut = self.ctx.engine.call(self.ctx.manager.create_queue, name.strip())
            self._fill_queues(fut.result(5))

    def _delete_queue(self) -> None:
        qid = self.queue_id
        if qid in BUILTIN_QUEUES or qid is None:
            return
        if QMessageBox.question(self, "Scheduler", "Delete this queue? Its files stay in the list.") \
                == QMessageBox.StandardButton.Yes:
            self.ctx.engine.call(self.ctx.manager.delete_queue, qid).result(5)
            self._fill_queues()

    def _fields(self) -> dict:
        if self.off_done.isChecked():
            action = self.power.currentData()
        elif self.exit_done.isChecked():
            action = "exit"
        else:
            action = "none"
        return {
            "mode": "once" if self.once.isChecked() else "daily",
            "days": ",".join(d for d, cb in self.days.items() if cb.isChecked()),
            "start_enabled": int(self.start_on.isChecked()),
            "stop_enabled": int(self.stop_on.isChecked()),
            "start_time": self.start_time.time().toString("HH:mm"),
            "stop_time": self.stop_time.time().toString("HH:mm"),
            "retries": self.retries.value(),
            "max_parallel": self.parallel.value(),
            "on_complete": action,
        }

    def _apply(self) -> None:
        if self.queue_id:
            self.ctx.engine.call(self.ctx.manager.update_queue, self.queue_id, **self._fields()).result(5)

    def _start_now(self) -> None:
        self._apply()
        self.ctx.call(self.ctx.manager.start_queue, self.queue_id)

    def _stop(self) -> None:
        self.ctx.call(self.ctx.manager.stop_queue, self.queue_id)

    # ---------------------------------------------------------------- files
    def _ids(self) -> list[int]:
        return [self.files.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.files.count())]

    def _save_order(self) -> None:
        self.ctx.call(self.ctx.manager.set_queue_order, self.queue_id, self._ids())

    def _move(self, delta: int) -> None:
        row = self.files.currentRow()
        new = row + delta
        if row < 0 or not 0 <= new < self.files.count():
            return
        item = self.files.takeItem(row)
        self.files.insertItem(new, item)
        self.files.setCurrentRow(new)
        self._save_order()

    def _remove_files(self) -> None:
        ids = [i.data(Qt.ItemDataRole.UserRole) for i in self.files.selectedItems()]
        if ids:
            self.ctx.engine.call(self.ctx.manager.remove_from_queue, ids).result(5)
            self._load_files()

    def _on_event(self, event: str, data: dict) -> None:
        if event == "queues_changed" and self.isVisible() and not self.files.hasFocus():
            self._load_files()
