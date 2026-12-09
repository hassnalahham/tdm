"""The main window: menu, toolbar, categories, download list, status bar."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from PySide6.QtCore import QByteArray, QMimeData, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QSystemTrayIcon,
    QTableView,
    QToolBar,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
)

from tdm import __version__
from tdm.engine.errors import LinkExpiredError
from tdm.gui import icons, theme
from tdm.gui.add_url_dialog import AddUrlDialog
from tdm.gui.complete_dialog import CompleteDialog
from tdm.gui.context import Context
from tdm.gui.dialogs import (
    BatchDialog,
    CountdownDialog,
    DuplicateDialog,
    ErrorDialog,
    LinkListDialog,
    PropertiesDialog,
    RefreshAddressDialog,
    about,
)
from tdm.gui.file_info_dialog import FileInfoDialog
from tdm.gui.models import COLUMNS, ROW_ROLE, DownloadFilter, DownloadModel, StatusDelegate
from tdm.gui.options_dialog import OptionsDialog
from tdm.gui.progress_window import ProgressWindow
from tdm.gui.scheduler_dialog import POWER_ACTIONS, SchedulerDialog
from tdm.gui.shell import open_file, open_folder, open_with, play_sound
from tdm.gui.tray import Tray
from tdm.gui.updates import UpdateController
from tdm.manager.scheduler import power_action
from tdm.storage.db import MAIN_QUEUE
from tdm.util import filename_from_url, find_urls, format_speed, sanitize_filename

log = logging.getLogger(__name__)
MIME_IDS = "application/x-tdm-ids"


class _DragModel(DownloadModel):
    def flags(self, index):
        f = super().flags(index)
        return f | Qt.ItemFlag.ItemIsDragEnabled if index.isValid() else f

    def mimeTypes(self):
        return [MIME_IDS]

    def mimeData(self, indexes):
        ids = sorted({self.rows[i.row()]["id"] for i in indexes})
        md = QMimeData()
        md.setData(MIME_IDS, QByteArray(json.dumps(ids).encode()))
        return md


class CategoryTree(QTreeWidget):
    """Category/queue tree; downloads can be dropped onto a queue."""

    def __init__(self, on_drop) -> None:
        super().__init__()
        self.on_drop = on_drop
        self.setHeaderLabel("Categories")
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)

    def _queue_at(self, pos):
        item = self.itemAt(pos)
        if item:
            kind, value = item.data(0, Qt.ItemDataRole.UserRole)
            if kind == "queue":
                return value
        return None

    def dragEnterEvent(self, e):
        e.acceptProposedAction() if e.mimeData().hasFormat(MIME_IDS) else e.ignore()

    def dragMoveEvent(self, e):
        e.acceptProposedAction() if self._queue_at(e.position().toPoint()) else e.ignore()

    def dropEvent(self, e):
        qid = self._queue_at(e.position().toPoint())
        if qid and e.mimeData().hasFormat(MIME_IDS):
            ids = json.loads(bytes(e.mimeData().data(MIME_IDS)).decode())
            self.on_drop(ids, qid)
            e.acceptProposedAction()


class MainWindow(QMainWindow):
    def __init__(self, ctx: Context, clipboard=None) -> None:
        super().__init__()
        self.ctx = ctx
        self.m = ctx.manager
        self.s = ctx.settings
        self.clipboard = clipboard
        self.progress_windows: dict[int, ProgressWindow] = {}
        self.pending_refresh: tuple[int, RefreshAddressDialog] | None = None
        self._quitting = False

        self.setWindowTitle("TDM - Download Manager")
        self.setWindowIcon(icons.app_icon())
        self.resize(900, 560)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_central()
        self._build_statusbar()
        self._restore_window()

        self.tray = Tray(self) if QSystemTrayIcon.isSystemTrayAvailable() else None
        if self.tray:
            self.tray.show()
        self.updates = UpdateController(self)
        self.updates.start()

        ctx.bridge.event.connect(self.on_event)
        if clipboard is not None:
            clipboard.urlDetected.connect(lambda url: self.add_url(url))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()

    # =============================================================== building
    def _act(self, key, text, slot, shortcut=None, icon=None) -> QAction:
        a = QAction(text, self)
        if icon:
            a.setIcon(icons.icon(icon))
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        a.triggered.connect(lambda *_: slot())
        self.actions_[key] = a
        self.addAction(a)
        return a

    def _build_actions(self) -> None:
        self.actions_: dict[str, QAction] = {}
        A = self._act
        A("add", "Add URL", self.add_url, "Ctrl+N", "add")
        A("batch", "Add batch download...", self.add_batch)
        A("batch_clip", "Add batch download from clipboard", self.add_batch_from_clipboard)
        A("export", "Export download list...", self.export_list)
        A("import", "Import download list...", self.import_list)
        A("exit", "Exit", self.quit_app)
        A("open", "Open", self.open_selected, "Return")
        A("open_with", "Open with...", lambda: self._for_complete(open_with))
        A("open_folder", "Open folder", self.open_folder_selected)
        A("rename", "Move/Rename...", self.move_rename, "F2")
        A("redownload", "Redownload", self.redownload)
        A("delete", "Delete", self.delete_selected, "Del", "delete")
        A("properties", "Properties", self.properties, "Alt+Return")
        A("resume", "Resume", self.resume_selected, "Ctrl+R", "resume")
        A("stop", "Stop", self.stop_selected, "Ctrl+S", "stop")
        A("stop_all", "Stop All", self.stop_all, "Ctrl+Shift+S", "stop_all")
        A("delete_completed", "Delete Completed", self.delete_completed, None, "delete_completed")
        A("find", "Find...", self.find, "Ctrl+F")
        A("scheduler", "Scheduler", self.open_scheduler, None, "scheduler")
        A("options", "Options", self.open_options, None, "options")
        A("start_queue", "Start Queue", self.start_main_queue, None, "start_queue")
        A("stop_queue", "Stop Queue", lambda: self.ctx.call(self.m.stop_queue, MAIN_QUEUE), None, "stop_queue")
        A("refresh_address", "Refresh download address", self.refresh_address)
        A("copy_url", "Copy URL", self.copy_url)
        A("remove_from_queue", "Delete from queue", self.remove_from_queue)
        A("guide", "User guide", self.user_guide, "F1")
        A("updates", "Check for updates", self.check_updates)
        A("about", "About TDM", lambda: about(self))

    def _queue_menu(self, title: str, slot) -> QMenu:
        menu = QMenu(title, self)

        def fill():
            menu.clear()
            for q in self.m.queues.all():
                menu.addAction(icons.icon("queue"), q["name"], lambda qid=q["id"]: slot(qid))

        menu.aboutToShow.connect(fill)
        return menu

    def _build_menus(self) -> None:
        a = self.actions_
        mb = self.menuBar()
        tasks = mb.addMenu("&Tasks")
        tasks.addAction(a["add"])
        a["add"].setText("Add new download...")
        tasks.addAction(a["batch"])
        tasks.addAction(a["batch_clip"])
        tasks.addSeparator()
        tasks.addAction(a["export"])
        tasks.addAction(a["import"])
        tasks.addSeparator()
        tasks.addAction(a["exit"])

        f = mb.addMenu("&File")
        for k in ("open", "open_with", "open_folder", "rename", "redownload", "delete", "properties"):
            f.addAction(a[k])

        d = mb.addMenu("&Downloads")
        for k in ("resume", "stop", "stop_all", "delete_completed", "find", "scheduler"):
            d.addAction(a[k])
        d.addMenu(self._queue_menu("Start queue", lambda q: self.ctx.call(self.m.start_queue, q)))
        d.addMenu(self._queue_menu("Stop queue", lambda q: self.ctx.call(self.m.stop_queue, q)))
        lim = d.addMenu("Speed limiter")
        self.limit_action = QAction("Turn on", self, checkable=True)
        self.limit_action.triggered.connect(lambda on: self.ctx.call(self.m.set_speed_limiter, on))
        lim.addAction(self.limit_action)
        lim.addAction("Settings...", self.speed_limit_settings)
        lim.aboutToShow.connect(lambda: self.limit_action.setChecked(bool(self.s.get("speed_limit_enabled"))))
        d.addSeparator()
        d.addAction(a["options"])

        v = mb.addMenu("&View")
        self.show_cats = QAction("Show categories", self, checkable=True)
        self.show_cats.setChecked(bool(self.s.get("show_categories")))
        self.show_cats.toggled.connect(self._toggle_categories)
        v.addAction(self.show_cats)
        tb = v.addMenu("Toolbar")
        self.tb_large = QAction("Large buttons", self, checkable=True)
        self.tb_large.setChecked(bool(self.s.get("toolbar_large")))
        self.tb_large.toggled.connect(self._toolbar_style)
        self.tb_labels = QAction("Show labels", self, checkable=True)
        self.tb_labels.setChecked(bool(self.s.get("toolbar_labels")))
        self.tb_labels.toggled.connect(self._toolbar_style)
        tb.addAction(self.tb_large)
        tb.addAction(self.tb_labels)
        arrange = v.addMenu("Arrange files")
        for label, col in (("By name", 0), ("By size", 1), ("By status", 2), ("By date", 5)):
            arrange.addAction(label, lambda c=col: self.table.sortByColumn(c, Qt.SortOrder.AscendingOrder))
        self.columns_menu = v.addMenu("Columns")
        th = v.addMenu("Theme")
        grp = QActionGroup(self)
        for label, key in (("Light", "light"), ("Dark", "dark")):
            act = QAction(label, self, checkable=True)
            act.setChecked(self.s.get("theme") == key)
            act.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            grp.addAction(act)
            th.addAction(act)
        lang = v.addMenu("Language")
        en = QAction("English", self, checkable=True)
        en.setChecked(True)
        lang.addAction(en)

        h = mb.addMenu("&Help")
        for k in ("guide", "updates", "about"):
            h.addAction(a[k])

    def _build_toolbar(self) -> None:
        a = self.actions_
        self.toolbar = QToolBar("Toolbar", self)
        self.toolbar.setObjectName("main_toolbar")
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)
        a["add"].setIconText("Add URL")
        for k in ("add", "resume", "stop", "stop_all", "delete", "delete_completed", "options", "scheduler"):
            self.toolbar.addAction(a[k])
        for key, slot in (("start_queue", lambda q: self.ctx.call(self.m.start_queue, q)),
                          ("stop_queue", lambda q: self.ctx.call(self.m.stop_queue, q))):
            self.toolbar.addAction(a[key])
            btn = self.toolbar.widgetForAction(a[key])
            if isinstance(btn, QToolButton):
                btn.setMenu(self._queue_menu(a[key].text(), slot))
                btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self._toolbar_style()

    def _toolbar_style(self) -> None:
        large, labels = self.tb_large.isChecked(), self.tb_labels.isChecked()
        self.s.set("toolbar_large", large)
        self.s.set("toolbar_labels", labels)
        self.toolbar.setIconSize(QSize(32, 32) if large else QSize(16, 16))
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon if labels
                                        else Qt.ToolButtonStyle.ToolButtonIconOnly)

    def _build_central(self) -> None:
        self.tree = CategoryTree(self._dropped_on_queue)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.currentItemChanged.connect(self._tree_changed)
        self.tree.setMinimumWidth(170)

        self.model = _DragModel(self)
        self.proxy = DownloadFilter(self)
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setDragEnabled(True)
        self.table.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setItemDelegateForColumn(COLUMNS.index("Status"), StatusDelegate(self.table))
        header = self.table.horizontalHeader()
        header.setSectionsMovable(True)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        for col, w in zip(range(len(COLUMNS)), (280, 80, 110, 90, 90, 130, 140, 200, 36)):
            self.table.setColumnWidth(col, w)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(lambda pos: self.columns_menu.exec(header.mapToGlobal(pos)))
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._list_menu)
        self.table.doubleClicked.connect(lambda _: self.open_selected())
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_actions())

        hidden = set(self.s.get("hidden_columns") or [])
        for i, name in enumerate(COLUMNS):
            act = QAction(name, self, checkable=True)
            act.setChecked(name not in hidden)
            act.setEnabled(name != "File Name")
            act.toggled.connect(lambda on, c=i: self._set_column(c, on))
            self.columns_menu.addAction(act)
            self.table.setColumnHidden(i, name in hidden)

        self.splitter = QSplitter()
        self.splitter.addWidget(self.tree)
        self.splitter.addWidget(self.table)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([190, 710])
        self.tree.setVisible(self.show_cats.isChecked())
        self.setCentralWidget(self.splitter)
        self.rebuild_tree()

    def _build_statusbar(self) -> None:
        self.status_left = QLabel()
        self.limit_btn = QPushButton()
        self.limit_btn.setFlat(True)
        self.limit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.limit_btn.clicked.connect(
            lambda: self.ctx.call(self.m.set_speed_limiter, not self.s.get("speed_limit_enabled")))
        self.statusBar().addWidget(self.status_left, 1)
        self.statusBar().addPermanentWidget(self.limit_btn)

    def _set_column(self, col: int, visible: bool) -> None:
        self.table.setColumnHidden(col, not visible)
        self.s.set("hidden_columns", [COLUMNS[i] for i in range(len(COLUMNS)) if self.table.isColumnHidden(i)])

    def _toggle_categories(self, on: bool) -> None:
        self.tree.setVisible(on)
        self.s.set("show_categories", on)

    # ================================================================== tree
    def rebuild_tree(self) -> None:
        current = self.tree.currentItem().data(0, Qt.ItemDataRole.UserRole) if self.tree.currentItem() else ("all", None)
        self.tree.blockSignals(True)
        self.tree.clear()
        names = self.m.categories.names()
        select = None
        for label, kind in (("All Downloads", "all"), ("Unfinished", "unfinished"), ("Finished", "finished")):
            top = QTreeWidgetItem([label])
            top.setIcon(0, icons.icon("folder"))
            top.setData(0, Qt.ItemDataRole.UserRole, (kind, None))
            self.tree.addTopLevelItem(top)
            if (kind, None) == tuple(current):
                select = top
            for name in names:
                child = QTreeWidgetItem([name])
                child.setIcon(0, icons.icon(name))
                child.setData(0, Qt.ItemDataRole.UserRole, (kind, name))
                top.addChild(child)
                if (kind, name) == tuple(current):
                    select = child
            top.setExpanded(kind != "finished")
        qtop = QTreeWidgetItem(["Queues"])
        qtop.setIcon(0, icons.icon("queue"))
        qtop.setData(0, Qt.ItemDataRole.UserRole, ("queues", None))
        self.tree.addTopLevelItem(qtop)
        for q in self.m.queues.all():
            child = QTreeWidgetItem([q["name"]])
            child.setIcon(0, icons.icon("queue"))
            child.setData(0, Qt.ItemDataRole.UserRole, ("queue", q["id"]))
            qtop.addChild(child)
            if ("queue", q["id"]) == tuple(current):
                select = child
        qtop.setExpanded(True)
        self.tree.setCurrentItem(select or self.tree.topLevelItem(0))
        self.tree.blockSignals(False)
        self._tree_changed()

    def _tree_changed(self, *_) -> None:
        item = self.tree.currentItem()
        kind, value = item.data(0, Qt.ItemDataRole.UserRole) if item else ("all", None)
        self.proxy.set_filter(kind, value)
        q_hidden = "Q" in (self.s.get("hidden_columns") or [])
        self.table.setColumnHidden(COLUMNS.index("Q"), q_hidden and kind not in ("queue", "queues"))
        if kind == "queue":
            self.table.sortByColumn(COLUMNS.index("Q"), Qt.SortOrder.AscendingOrder)

    def _tree_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        kind, value = item.data(0, Qt.ItemDataRole.UserRole) if item else (None, None)
        menu = QMenu(self)
        if kind == "queue":
            menu.addAction("Start queue", lambda: self.ctx.call(self.m.start_queue, value))
            menu.addAction("Stop queue", lambda: self.ctx.call(self.m.stop_queue, value))
            menu.addAction("Edit queue...", lambda: self.open_scheduler(value))
        else:
            menu.addAction("Add category...", self.add_category)
            if value and kind in ("all", "unfinished", "finished"):
                menu.addAction("Edit category...", lambda: self.edit_category(value))
                menu.addAction("Delete category", lambda: self.delete_category(value))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def add_category(self) -> None:
        self.edit_category(None)

    def edit_category(self, name: str | None) -> None:
        cat = self.m.categories.get(name) if name else {"name": "", "extensions": "", "folder": ""}
        new_name, ok = QInputDialog.getText(self, "Category", "Name:", text=cat["name"])
        if not ok or not new_name.strip():
            return
        exts, ok = QInputDialog.getText(self, "Category", "File extensions (space separated):", text=cat["extensions"])
        if not ok:
            return
        folder = QFileDialog.getExistingDirectory(self, "Default folder (Cancel = automatic)", cat.get("folder") or "")
        self.m.categories.upsert(new_name.strip(), exts.lower().strip(), folder or cat.get("folder", ""), old_name=name)
        self.rebuild_tree()

    def delete_category(self, name: str) -> None:
        if QMessageBox.question(self, "TDM", f"Delete the category \"{name}\"?") == QMessageBox.StandardButton.Yes:
            self.m.categories.remove(name)
            self.rebuild_tree()

    def _dropped_on_queue(self, ids: list[int], qid: int) -> None:
        self.ctx.call(self.m.add_to_queue, ids, qid)

    # ============================================================== refreshing
    def refresh(self) -> None:
        rows = self.m.snapshot()
        selected = {r["id"] for r in self.selected_rows()}
        if self.model.set_rows(rows):
            self.proxy.invalidate()
            self._reselect(selected)
        else:
            self.proxy.refilter()
        totals = self.m.totals()
        counts = totals["counts"]
        parts = []
        active = sum(1 for r in rows if r["status"] in ("downloading", "connecting", "finishing"))
        if active:
            parts.append(f"{active} downloading")
        for key, label in (("paused", "paused"), ("queued", "queued"), ("error", "failed"), ("link_expired", "expired")):
            if counts.get(key):
                parts.append(f"{counts[key]} {label}")
        if not parts:
            parts.append(f"{len(rows)} files")
        speed = format_speed(totals["speed"])
        self.status_left.setText(" · ".join(parts) + (f" · Total {speed}" if speed else ""))
        on = self.s.get("speed_limit_enabled")
        self.limit_btn.setText(f"Speed limiter: {self.s.get('speed_limit_kbps')} KB/s" if on else "Speed limiter: Off")
        if self.tray:
            self.tray.refresh(rows, totals)
        self._update_actions()

    def _reselect(self, ids: set[int]) -> None:
        if not ids:
            return
        sel = self.table.selectionModel()
        for r in range(self.proxy.rowCount()):
            row = self.proxy.index(r, 0).data(ROW_ROLE)
            if row and row["id"] in ids:
                sel.select(self.proxy.index(r, 0),
                           sel.SelectionFlag.Select | sel.SelectionFlag.Rows)

    def selected_rows(self) -> list[dict]:
        if not hasattr(self, "table"):
            return []
        rows = []
        for idx in self.table.selectionModel().selectedRows():
            row = idx.data(ROW_ROLE)
            if row:
                rows.append(row)
        return rows

    def _update_actions(self) -> None:
        rows = self.selected_rows()
        a = self.actions_
        can_resume = any(r["status"] in ("queued", "paused", "error") and not r["running"] for r in rows)
        can_stop = any(r["running"] or r["status"] == "queued" for r in rows)
        complete = any(r["status"] == "complete" for r in rows)
        a["resume"].setEnabled(can_resume)
        a["stop"].setEnabled(can_stop)
        a["delete"].setEnabled(bool(rows))
        for k in ("properties", "copy_url", "redownload"):
            a[k].setEnabled(len(rows) == 1)
        a["rename"].setEnabled(len(rows) == 1 and not rows[0]["running"])
        a["open"].setEnabled(len(rows) == 1)
        a["open_with"].setEnabled(complete)
        a["open_folder"].setEnabled(bool(rows))
        a["refresh_address"].setEnabled(len(rows) == 1 and rows[0]["status"] != "complete")
        a["remove_from_queue"].setEnabled(any(r.get("queue_id") for r in rows))

    # ================================================================= adding
    def add_url(self, url: str | None = None) -> None:
        self.show_and_raise()
        dlg = AddUrlDialog(self, url)
        if dlg.exec():
            self.start_add_flow(dlg.url, auth=dlg.auth)

    def start_add_flow(self, url: str, *, headers: dict | None = None, referrer: str | None = None,
                       filename: str | None = None, size: int | None = None,
                       auth: tuple[str, str] | None = None, description: str = "") -> None:
        headers = dict(headers or {})
        if referrer:
            headers.setdefault("Referer", referrer)
        self.statusBar().showMessage("Requesting file information...", 5000)
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)

        def done(info):
            QApplication.restoreOverrideCursor()
            name = filename or info.filename
            self._confirm_add(url, name, info.size if info.size is not None else size, info.resumable,
                              headers, referrer, auth, description)

        def failed(err):
            QApplication.restoreOverrideCursor()
            note = f"Could not get file information: {err}"
            if isinstance(err, LinkExpiredError):
                note = str(err)
            name = filename or filename_from_url(url) or "download"
            self._confirm_add(url, name, size, None, headers, referrer, auth, description, note=note)

        self.ctx.run(self.m.probe(url, headers, auth), done, failed)

    def _confirm_add(self, url, filename, size, resumable, headers, referrer, auth, description, note=None):
        filename = sanitize_filename(filename)
        if self.s.get("show_file_info_dialog") or note:
            self.show_and_raise()
            dlg = FileInfoDialog(self.m.categories, self.m.queues.all(), url, filename, size, resumable, note, self)
            if description:
                dlg.description.setText(description)
            if not dlg.exec():
                return
            url, path, start, queue_id = dlg.url, dlg.path, dlg.result_start, dlg.result_queue
            category, description = dlg.category.currentText(), dlg.description.text()
        else:
            category = self.m.categories.category_for(filename)
            path = self.m.categories.folder_for(category) / filename
            start = bool(self.s.get("start_immediately"))
            queue_id = None if start else MAIN_QUEUE

        overwrite = False
        dup = self.m.find_duplicate(url, path)
        if dup is not None or path.exists():
            action = self.s.get("duplicate_action")
            if action == "ask":
                box = DuplicateDialog(path.name, self)
                action = box.choice()
                if box.dont_ask.isChecked() and action in ("number", "overwrite", "resume"):
                    self.s.set("duplicate_action", action)
            if action == "cancel":
                return
            if action == "show" and dup is not None:
                self.select_download(dup)
                return
            if action == "resume" and dup is not None:
                self.ctx.call(self.m.start, dup)
                self.select_download(dup)
                return
            if action == "overwrite":
                overwrite = True
                if dup is not None:
                    self.ctx.run(self.m.delete([dup]))
            if action in ("number", "show", "resume"):  # show/resume without a list entry: keep both
                path = _numbered(path, self.m)

        def added(download_id):
            if start and self.s.get("show_progress_window"):
                self.show_progress(download_id)

        self.ctx.call(
            lambda: self.m.add(
                url, filename=path.name, save_dir=str(path.parent),
                category=category,
                description=description, referrer=referrer, headers=headers, size=size,
                resumable=resumable, start=start, queue_id=queue_id, auth=auth, overwrite=overwrite,
            ),
            on_done=added,
        )

    def add_batch(self) -> None:
        dlg = BatchDialog(self)
        if dlg.exec() and dlg.urls:
            self._add_many(dlg.urls)

    def add_batch_from_clipboard(self) -> None:
        urls = find_urls(QGuiApplication.clipboard().text() or "")
        if not urls:
            QMessageBox.information(self, "TDM", "The clipboard does not contain any links.")
            return
        self._add_many(urls)

    def _add_many(self, urls: list[str], headers: dict | None = None, referrer: str | None = None,
                  filter_exts: set[str] | None = None) -> None:
        self.show_and_raise()
        dlg = LinkListDialog(urls, self.m.queues.all(), parent=self, filter_exts=filter_exts)
        if not dlg.exec() or not dlg.urls:
            return
        qid = dlg.queue_id
        chosen = dlg.urls

        def add_all():
            for u in chosen:
                self.m.add(u, headers=headers, referrer=referrer, start=qid is None, queue_id=qid)

        self.ctx.call(add_all)

    # ============================================================== captures
    def handle_capture(self, msg: dict) -> None:
        action = msg.get("action")
        if action == "show":
            self.show_and_raise()
            return
        headers = {}
        if msg.get("cookies"):
            headers["Cookie"] = msg["cookies"]
        if msg.get("userAgent"):
            headers["User-Agent"] = msg["userAgent"]
        referrer = msg.get("referrer") or None
        if action == "add_batch":
            urls = [i if isinstance(i, str) else i.get("url") for i in msg.get("items", [])]
            self._add_many([u for u in urls if u], headers, referrer, self.s.capture_extensions())
            return
        url = msg.get("url")
        if not url:
            return
        if self.pending_refresh and self._matches_refresh(msg):
            download_id, dlg = self.pending_refresh
            self.pending_refresh = None
            dlg.accept()
            if referrer:
                headers["Referer"] = referrer
            self.ctx.call(self.m.update_url, download_id, url, headers)
            self.ctx.call(self.m.start, download_id)
            self.statusBar().showMessage("Download address updated", 5000)
            return
        size = msg.get("fileSize")
        self.start_add_flow(url, headers=headers, referrer=referrer, filename=msg.get("filename") or None,
                            size=int(size) if size and int(size) > 0 else None,
                            description=msg.get("description") or "")

    def _matches_refresh(self, msg: dict) -> bool:
        download_id, _ = self.pending_refresh
        row = self.m.items.get(download_id)
        if not row:
            return False
        name = sanitize_filename(msg.get("filename") or filename_from_url(msg["url"]) or "")
        size = msg.get("fileSize")
        if name and name == row["filename"]:
            return True
        return bool(size and row.get("size") and int(size) == row["size"])

    # ============================================================== list ops
    def _list_menu(self, pos) -> None:
        a = self.actions_
        menu = QMenu(self)
        for k in ("open", "open_with", "open_folder", None, "resume", "stop", "redownload", "refresh_address",
                  None, "rename", "delete"):
            menu.addSeparator() if k is None else menu.addAction(a[k])
        menu.addMenu(self._queue_menu("Add to queue", lambda q: self.ctx.call(
            self.m.add_to_queue, [r["id"] for r in self.selected_rows()], q)))
        menu.addAction(a["remove_from_queue"])
        menu.addSeparator()
        menu.addAction(a["copy_url"])
        menu.addAction(a["properties"])
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def select_download(self, download_id: int) -> None:
        self.refresh()
        for r in range(self.proxy.rowCount()):
            idx = self.proxy.index(r, 0)
            if idx.data(ROW_ROLE)["id"] == download_id:
                self.table.selectRow(r)
                self.table.scrollTo(idx)
                return

    def open_selected(self) -> None:
        rows = self.selected_rows()
        if len(rows) != 1:
            return
        row = rows[0]
        if row["status"] == "complete":
            path = Path(row["save_dir"]) / row["filename"]
            if path.exists():
                open_file(path)
            else:
                QMessageBox.warning(self, "TDM", f"The file no longer exists:\n{path}")
        else:
            self.show_progress(row["id"])

    def _for_complete(self, fn) -> None:
        for r in self.selected_rows():
            if r["status"] == "complete":
                fn(Path(r["save_dir"]) / r["filename"])

    def open_folder_selected(self) -> None:
        rows = self.selected_rows()
        if rows:
            r = rows[0]
            path = Path(r["save_dir"]) / r["filename"]
            open_folder(path if path.exists() else Path(r["save_dir"]))

    def resume_selected(self) -> None:
        rows = self.selected_rows()
        for r in rows:
            if r["status"] in ("queued", "paused", "error") and not r["running"]:
                self.ctx.call(self.m.start, r["id"])
                if len(rows) == 1 and self.s.get("show_progress_window"):
                    self.show_progress(r["id"])
            elif r["status"] == "link_expired":
                self.refresh_address()

    def stop_selected(self) -> None:
        for r in self.selected_rows():
            if r["running"] and r.get("resumable") == 0 and r["status"] == "downloading":
                if QMessageBox.warning(self, "TDM", f"{r['filename']} cannot be resumed. Stop anyway?",
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                        != QMessageBox.StandardButton.Yes:
                    continue
            self.ctx.call(self.m.stop, r["id"])

    def stop_all(self) -> None:
        self.ctx.call(self.m.stop_all)

    def start_main_queue(self) -> None:
        self.ctx.call(self.m.start_queue, MAIN_QUEUE)

    def delete_selected(self) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        text = f"Delete {rows[0]['filename']}?" if len(rows) == 1 else f"Delete {len(rows)} downloads?"
        box = QMessageBox(QMessageBox.Icon.Question, "Delete", text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        also = QCheckBox("Also delete the downloaded files from disk")
        if any(r["status"] == "complete" for r in rows):
            box.setCheckBox(also)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        ids = [r["id"] for r in rows]
        for i in ids:
            w = self.progress_windows.get(i)
            if w:
                w.close()
        self.ctx.run(self.m.delete(ids, also.isChecked()))

    def delete_completed(self) -> None:
        if QMessageBox.question(self, "TDM", "Remove all completed downloads from the list?\n"
                                "(The files stay on disk.)") == QMessageBox.StandardButton.Yes:
            self.ctx.run(self.m.delete_completed())

    def redownload(self) -> None:
        rows = self.selected_rows()
        if len(rows) == 1:
            if QMessageBox.question(self, "TDM", f"Download {rows[0]['filename']} again from the start?") \
                    == QMessageBox.StandardButton.Yes:
                self.ctx.run(self.m.redownload(rows[0]["id"]))

    def move_rename(self) -> None:
        rows = self.selected_rows()
        if len(rows) != 1 or rows[0]["running"]:
            return
        r = rows[0]
        current = str(Path(r["save_dir"]) / r["filename"])
        path, _ = QFileDialog.getSaveFileName(self, "Move/Rename", current)
        if path and Path(path) != Path(current):
            self.ctx.call(self.m.move, r["id"], path,
                          on_error=lambda e: QMessageBox.warning(self, "TDM", f"Could not move the file:\n{e}"))

    def properties(self) -> None:
        rows = self.selected_rows()
        if len(rows) != 1:
            return
        r = rows[0]
        dlg = PropertiesDialog(r, self)
        if dlg.exec():
            fields = {"description": dlg.description.text()}
            if dlg.url.text().strip() and dlg.url.text().strip() != r["url"]:
                self.ctx.call(self.m.update_url, r["id"], dlg.url.text().strip())
            self.ctx.call(lambda: self.m.update_fields(r["id"], **fields))

    def copy_url(self) -> None:
        rows = self.selected_rows()
        if rows:
            if self.clipboard is not None:
                self.clipboard.ignore_next()
            QGuiApplication.clipboard().setText(rows[0]["url"])

    def remove_from_queue(self) -> None:
        ids = [r["id"] for r in self.selected_rows() if r.get("queue_id")]
        if ids:
            self.ctx.call(self.m.remove_from_queue, ids)

    def refresh_address(self, download_id: int | None = None) -> None:
        if download_id is None:
            rows = self.selected_rows()
            if len(rows) != 1:
                return
            download_id = rows[0]["id"]
        row = self.m.items.get(download_id)
        if not row:
            return
        if self.pending_refresh:
            self.pending_refresh[1].reject()
        dlg = RefreshAddressDialog(row, self)
        self.pending_refresh = (download_id, dlg)

        def closed(_result):
            if self.pending_refresh and self.pending_refresh[1] is dlg:
                self.pending_refresh = None

        dlg.finished.connect(closed)
        dlg.show()

    def find(self) -> None:
        text, ok = QInputDialog.getText(self, "Find", "File name or address contains (empty = show all):",
                                        text=self.proxy.search)
        if ok:
            self.proxy.set_search(text)
            if text:
                self.statusBar().showMessage(f'Showing files matching "{text}" — Find again with an empty text to clear')

    # ============================================================ windows
    def show_progress(self, download_id: int) -> None:
        w = self.progress_windows.get(download_id)
        if w is None:
            w = ProgressWindow(self.ctx, download_id)
            w.closedFor.connect(lambda i: self.progress_windows.pop(i, None))
            self.progress_windows[download_id] = w
        w.show()
        w.raise_()
        w.activateWindow()

    def open_options(self) -> None:
        old_theme = self.s.get("theme")
        old_autostart = self.s.get("launch_on_startup")
        dlg = OptionsDialog(self.s, self)
        if dlg.exec():
            self.ctx.call(self.m.apply_settings)
            if self.s.get("theme") != old_theme:
                self.set_theme(self.s.get("theme"))
            if self.s.get("launch_on_startup") != old_autostart:
                try:
                    from tdm.integration.autostart import set_enabled

                    set_enabled(bool(self.s.get("launch_on_startup")))
                except OSError as e:
                    QMessageBox.warning(self, "TDM", f"Could not change the startup setting:\n{e}")
            self.rebuild_tree()

    def open_scheduler(self, queue_id: int | None = None) -> None:
        SchedulerDialog(self.ctx, self, queue_id).exec()
        self.rebuild_tree()

    def speed_limit_settings(self) -> None:
        kbps, ok = QInputDialog.getInt(self, "Speed limiter", "Maximum download speed (KB/sec):",
                                       int(self.s.get("speed_limit_kbps")), 1, 10_000_000)
        if ok:
            self.ctx.call(self.m.set_speed_limiter, True, kbps)

    def set_theme(self, name: str) -> None:
        self.s.set("theme", name)
        theme.apply(QApplication.instance(), name)
        icons.clear_cache()
        a = self.actions_
        for key, name_ in (("add", "add"), ("resume", "resume"), ("stop", "stop"), ("stop_all", "stop_all"),
                           ("delete", "delete"), ("delete_completed", "delete_completed"), ("options", "options"),
                           ("scheduler", "scheduler"), ("start_queue", "start_queue"), ("stop_queue", "stop_queue")):
            a[key].setIcon(icons.icon(name_))
        self.rebuild_tree()

    def user_guide(self) -> None:
        root = Path(__file__).resolve().parents[2]
        for p in (root / "README.md", root / "docs" / "README.md"):
            if p.exists():
                open_file(p)
                return
        QMessageBox.information(self, "TDM", "The user guide (README.md) was not found next to the program.")

    def check_updates(self) -> None:
        self.updates.check(manual=True)

    def export_list(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export download list", "tdm-downloads.json", "JSON (*.json)")
        if path:
            Path(path).write_text(json.dumps(self.m.export_list(), indent=2), encoding="utf-8")

    def import_list(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import download list", "", "JSON (*.json);;Text (*.txt)")
        if not path:
            return
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        try:
            entries = json.loads(text)
            if not isinstance(entries, list):
                raise ValueError
        except ValueError:
            entries = [{"url": u} for u in find_urls(text)]
        self.ctx.call(self.m.import_list, entries,
                      on_done=lambda n: self.statusBar().showMessage(f"Imported {n} downloads", 5000))

    # ================================================================ events
    def on_event(self, event: str, data: dict) -> None:
        if event in ("added", "removed"):
            self.refresh()
        elif event == "queues_changed":
            names = {self.tree.topLevelItem(3).child(i).text(0) for i in range(self.tree.topLevelItem(3).childCount())} \
                if self.tree.topLevelItemCount() > 3 else set()
            if names != {q["name"] for q in self.m.queues.all()}:
                self.rebuild_tree()
        elif event == "complete":
            self._on_complete(data["id"])
        elif event == "failed":
            self._on_failed(data["id"])
        elif event == "file_changed":
            row = self.m.items.get(data["id"])
            if row and QMessageBox.question(
                    self, "File changed",
                    f"{row['filename']} changed on the server since the download started.\n"
                    "Restart the download from the beginning?") == QMessageBox.StandardButton.Yes:
                self.ctx.run(self.m.redownload(data["id"]))
        elif event == "queue_finished":
            if self.s.get("sounds_enabled"):
                play_sound(self.s.get("sound_queue"))
            self._after_done(data.get("on_complete") or "none")

    def _on_complete(self, download_id: int) -> None:
        row = self.m.items.get(download_id)
        if not row:
            return
        if self.s.get("sounds_enabled"):
            play_sound(self.s.get("sound_complete"))
        w = self.progress_windows.get(download_id)
        opts = w.options() if w else {"complete_dialog": True, "exit": False, "shutdown": False}
        if w:
            w.close()
        if opts["complete_dialog"] and self.s.get("show_complete_dialog") and w is not None:
            CompleteDialog(dict(row), self.s, self).show()
        elif self.tray and self.tray.supportsMessages() and not self.isActiveWindow():
            self.tray.showMessage("Download complete", row["filename"], icons.app_icon(), 4000)
        if opts.get("shutdown"):
            self._after_done("shutdown", force=opts.get("force", False))
        elif opts.get("exit"):
            self._after_done("exit")

    def _on_failed(self, download_id: int) -> None:
        row = self.m.items.get(download_id)
        if not row:
            return
        if self.s.get("sounds_enabled"):
            play_sound(self.s.get("sound_failed"), "failed")
        if download_id in self.progress_windows:
            choice = ErrorDialog(dict(row), self.progress_windows[download_id]).choice()
            if choice == ErrorDialog.RETRY:
                self.ctx.call(self.m.start, download_id)
            elif choice == ErrorDialog.REFRESH:
                self.refresh_address(download_id)

    def _after_done(self, action: str, force: bool = False) -> None:
        if action == "exit":
            self.quit_app()
        elif action in ("shutdown", "sleep", "hibernate"):
            label = dict((k, v) for v, k in POWER_ACTIONS).get(action, action)
            if CountdownDialog(f"{label} will start", 30, self).exec():
                power_action(action, force)

    # ============================================================ visibility
    def show_and_raise(self) -> None:
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def toggle_visible(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_and_raise()

    def _restore_window(self) -> None:
        geo = self.s.get("window_geometry")
        if geo:
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))

    def _save_window(self) -> None:
        self.s.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode())

    def closeEvent(self, event) -> None:
        self._save_window()
        if not self._quitting and self.tray and self.s.get("minimize_to_tray"):
            event.ignore()
            self.hide()
            if not self.s.get("_tray_hint_shown"):
                self.s.set("_tray_hint_shown", True)
                self.tray.showMessage("TDM", "TDM keeps running in the tray. Right-click the icon to exit.",
                                      icons.app_icon(), 4000)
            return
        event.accept()
        self.quit_app()

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._save_window()
        for w in list(self.progress_windows.values()):
            w.close()
        if self.tray:
            self.tray.hide()
        QApplication.instance().quit()


def _numbered(path: Path, manager) -> Path:
    taken = {(Path(r["save_dir"]) / r["filename"]).as_posix().lower() for r in manager.items.values()}
    stem, suffix = path.stem, path.suffix
    candidate, i = path, 2
    while candidate.exists() or candidate.as_posix().lower() in taken:
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        i += 1
    return candidate

