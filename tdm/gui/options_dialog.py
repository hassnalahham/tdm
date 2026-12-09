"""Options: every setting, in tabs."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from tdm.storage import credentials
from tdm.storage.settings import DEFAULT_CAPTURE, Settings

BROWSERS = [("chrome", "Chrome"), ("edge", "Edge"), ("firefox", "Firefox"), ("opera", "Opera"), ("brave", "Brave")]
CONNECTION_PRESETS = [("Low speed: Dial Up modem / ISDN", 1), ("Medium speed: DSL / Cable", 4),
                      ("High speed: Fibre / LAN", 8), ("Very high speed: Gigabit", 16)]


def _path_row(edit: QLineEdit, parent: QWidget, title: str) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addWidget(edit, 1)
    b = QPushButton("Browse...")

    def pick():
        folder = QFileDialog.getExistingDirectory(parent, title, edit.text())
        if folder:
            edit.setText(folder)

    b.clicked.connect(pick)
    row.addWidget(b)
    return row


class OptionsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("TDM Options")
        self.resize(620, 500)
        tabs = QTabWidget()
        tabs.addTab(self._general(), "General")
        tabs.addTab(self._file_types(), "File types")
        tabs.addTab(self._save_to(), "Save to")
        tabs.addTab(self._downloads(), "Downloads")
        tabs.addTab(self._connection(), "Connection")
        tabs.addTab(self._proxy(), "Proxy / Socks")
        tabs.addTab(self._logins(), "Site logins")
        tabs.addTab(self._sounds(), "Sounds")
        tabs.addTab(self._updates(), "Updates")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.Help)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primary", True)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        buttons.helpRequested.connect(self._help)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)

    # ------------------------------------------------------------------ tabs
    def _general(self) -> QWidget:
        s = self.s
        w = QWidget()
        lay = QVBoxLayout(w)
        self.launch = QCheckBox("Launch TDM on startup")
        self.launch.setChecked(s.get("launch_on_startup"))
        lay.addWidget(self.launch)
        box = QGroupBox("Capture downloads from browsers")
        bl = QHBoxLayout(box)
        self.browsers = {}
        enabled = set(s.get("capture_browsers"))
        for key, label in BROWSERS:
            cb = QCheckBox(label)
            cb.setChecked(key in enabled)
            self.browsers[key] = cb
            bl.addWidget(cb)
        lay.addWidget(box)
        self.alt = QCheckBox("Use Alt key to let the browser download (bypass TDM)")
        self.alt.setChecked(s.get("use_alt_bypass"))
        self.clip = QCheckBox("Monitor clipboard for download links")
        self.clip.setChecked(s.get("monitor_clipboard"))
        self.show_progress = QCheckBox("Show progress window when a download starts")
        self.show_progress.setChecked(s.get("show_progress_window"))
        self.show_info = QCheckBox("Show Download File Info dialog before downloading")
        self.show_info.setChecked(s.get("show_file_info_dialog"))
        self.tray = QCheckBox("Closing the main window minimises TDM to the tray")
        self.tray.setChecked(s.get("minimize_to_tray"))
        for cb in (self.alt, self.clip, self.show_progress, self.show_info, self.tray):
            lay.addWidget(cb)
        form = QFormLayout()
        self.theme = QComboBox()
        self.theme.addItems(["Light", "Dark"])
        self.theme.setCurrentIndex(1 if s.get("theme") == "dark" else 0)
        self.language = QComboBox()
        self.language.addItem("English", "en")
        form.addRow("Theme:", self.theme)
        form.addRow("Language:", self.language)
        lay.addLayout(form)
        lay.addStretch(1)
        return w

    def _file_types(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Automatically start downloading the following file types:"))
        self.extensions = QPlainTextEdit(self.s.get("capture_extensions"))
        self.extensions.setFixedHeight(90)
        lay.addWidget(self.extensions)
        reset = QPushButton("Default")
        reset.clicked.connect(lambda: self.extensions.setPlainText(DEFAULT_CAPTURE))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(reset)
        lay.addLayout(row)
        lay.addWidget(QLabel("Don't start downloading automatically from these sites (one per line, * allowed):"))
        self.exclude = QPlainTextEdit(self.s.get("capture_exclude_sites"))
        self.exclude.setFixedHeight(80)
        lay.addWidget(self.exclude)
        form = QFormLayout()
        self.min_size = QSpinBox()
        self.min_size.setRange(0, 10_000_000)
        self.min_size.setSuffix(" KB")
        self.min_size.setValue(int(self.s.get("capture_min_size_kb")))
        form.addRow("Don't capture files smaller than:", self.min_size)
        lay.addLayout(form)
        lay.addStretch(1)
        return w

    def _save_to(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()
        self.download_dir = QLineEdit(self.s.get("download_dir"))
        form.addRow("Default download folder:", _path_row(self.download_dir, self, "Download folder"))
        self.temp_dir = QLineEdit(self.s.get("temp_dir"))
        self.temp_dir.setPlaceholderText("Same folder as the file")
        form.addRow("Temporary folder (.tdmpart):", _path_row(self.temp_dir, self, "Temporary folder"))
        lay.addLayout(form)
        lay.addWidget(QLabel("Categories (an empty folder means <download folder>\\<category>):"))
        self.cats = QTableWidget(0, 3)
        self.cats.setHorizontalHeaderLabels(["Category", "File extensions", "Folder"])
        self.cats.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.cats.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.cats.verticalHeader().hide()
        for c in self.s.get("categories"):
            self._cat_row(c["name"], c["extensions"], c.get("folder", ""))
        lay.addWidget(self.cats)
        row = QHBoxLayout()
        add = QPushButton("Add")
        add.clicked.connect(lambda: self._cat_row("New category", "", ""))
        rem = QPushButton("Remove")
        rem.clicked.connect(lambda: self.cats.removeRow(self.cats.currentRow()) if self.cats.currentRow() >= 0 else None)
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _cat_row(self, name, exts, folder) -> None:
        r = self.cats.rowCount()
        self.cats.insertRow(r)
        for c, v in enumerate((name, exts, folder)):
            self.cats.setItem(r, c, QTableWidgetItem(v))

    def _downloads(self) -> QWidget:
        s = self.s
        w = QWidget()
        lay = QVBoxLayout(w)
        self.complete_dialog = QCheckBox("Show download complete dialog")
        self.complete_dialog.setChecked(s.get("show_complete_dialog"))
        lay.addWidget(self.complete_dialog)
        form = QFormLayout()
        self.autoclose = QSpinBox()
        self.autoclose.setRange(0, 3600)
        self.autoclose.setSuffix(" s")
        self.autoclose.setSpecialValueText("Never")
        self.autoclose.setValue(int(s.get("complete_dialog_autoclose")))
        form.addRow("Close the complete dialog after:", self.autoclose)
        self.duplicate = QComboBox()
        for label, key in (("Ask me", "ask"), ("Add with a numbered name", "number"),
                           ("Overwrite the existing file", "overwrite"), ("Resume the existing download", "resume")):
            self.duplicate.addItem(label, key)
        self.duplicate.setCurrentIndex(max(0, self.duplicate.findData(s.get("duplicate_action"))))
        form.addRow("When a download already exists:", self.duplicate)
        self.start_now = QComboBox()
        self.start_now.addItems(["Start immediately", "Add to the Main queue"])
        self.start_now.setCurrentIndex(0 if s.get("start_immediately") else 1)
        form.addRow("New downloads without the info dialog:", self.start_now)
        self.virus = QLineEdit(s.get("virus_scan_cmd"))
        self.virus.setPlaceholderText('e.g. "C:\\Scanner\\scan.exe" /scan %1')
        form.addRow("Virus scanner command line:", self.virus)
        lay.addLayout(form)
        lay.addStretch(1)
        return w

    def _connection(self) -> QWidget:
        s = self.s
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()
        self.preset = QComboBox()
        self.preset.addItem("Custom", None)
        for label, n in CONNECTION_PRESETS:
            self.preset.addItem(label, n)
        self.max_conn = QSpinBox()
        self.max_conn.setRange(1, 32)
        self.max_conn.setValue(int(s.get("max_connections")))
        self.preset.currentIndexChanged.connect(
            lambda i: self.max_conn.setValue(self.preset.itemData(i)) if self.preset.itemData(i) else None)
        form.addRow("Connection type / speed:", self.preset)
        form.addRow("Max. connections per download:", self.max_conn)
        self.max_active = QSpinBox()
        self.max_active.setRange(1, 50)
        self.max_active.setValue(int(s.get("max_active")))
        form.addRow("Max. simultaneous downloads:", self.max_active)
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 600)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(int(s.get("timeout")))
        form.addRow("Connection timeout:", self.timeout)
        self.retries = QSpinBox()
        self.retries.setRange(0, 100)
        self.retries.setValue(int(s.get("max_retries")))
        form.addRow("Retries per connection:", self.retries)
        self.min_split = QSpinBox()
        self.min_split.setRange(64, 1024 * 1024)
        self.min_split.setSuffix(" KB")
        self.min_split.setValue(int(s.get("min_split_kb")))
        form.addRow("Minimum part size to split:", self.min_split)
        lay.addLayout(form)
        lay.addWidget(QLabel("Connection limit exceptions (server → max connections):"))
        self.limits = QTableWidget(0, 2)
        self.limits.setHorizontalHeaderLabels(["Server", "Max connections"])
        self.limits.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.limits.verticalHeader().hide()
        for host, n in (s.get("server_limits") or {}).items():
            self._limit_row(host, n)
        lay.addWidget(self.limits)
        row = QHBoxLayout()
        add = QPushButton("Add")
        add.clicked.connect(lambda: self._limit_row("example.com", 2))
        rem = QPushButton("Remove")
        rem.clicked.connect(lambda: self.limits.removeRow(self.limits.currentRow()) if self.limits.currentRow() >= 0 else None)
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _limit_row(self, host, n) -> None:
        r = self.limits.rowCount()
        self.limits.insertRow(r)
        self.limits.setItem(r, 0, QTableWidgetItem(str(host)))
        self.limits.setItem(r, 1, QTableWidgetItem(str(n)))

    def _proxy(self) -> QWidget:
        s = self.s
        w = QWidget()
        lay = QVBoxLayout(w)
        self.p_none = QRadioButton("No proxy")
        self.p_system = QRadioButton("Use system settings")
        self.p_manual = QRadioButton("Manual proxy configuration")
        {"none": self.p_none, "system": self.p_system, "manual": self.p_manual}[s.get("proxy_mode")].setChecked(True)
        for r in (self.p_none, self.p_system, self.p_manual):
            lay.addWidget(r)
        box = QGroupBox()
        form = QFormLayout(box)
        self.p_type = QComboBox()
        self.p_type.addItem("HTTP / HTTPS", "http")
        self.p_type.addItem("SOCKS5", "socks5")
        self.p_type.setCurrentIndex(max(0, self.p_type.findData(s.get("proxy_type"))))
        self.p_host = QLineEdit(s.get("proxy_host"))
        self.p_port = QSpinBox()
        self.p_port.setRange(1, 65535)
        self.p_port.setValue(int(s.get("proxy_port")))
        self.p_user = QLineEdit(s.get("proxy_user"))
        self.p_pass = QLineEdit()
        self.p_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.p_pass.setPlaceholderText("unchanged" if s.get("proxy_user") else "")
        form.addRow("Type:", self.p_type)
        form.addRow("Address:", self.p_host)
        form.addRow("Port:", self.p_port)
        form.addRow("Login:", self.p_user)
        form.addRow("Password:", self.p_pass)
        box.setEnabled(self.p_manual.isChecked())
        self.p_manual.toggled.connect(box.setEnabled)
        lay.addWidget(box)
        lay.addWidget(QLabel("SOCKS5 needs the optional aiohttp-socks package."))
        lay.addStretch(1)
        return w

    def _logins(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Logins for sites that need authorization. Passwords are kept in the system keyring."))
        self.logins = QTableWidget(0, 2)
        self.logins.setHorizontalHeaderLabels(["Site (e.g. *.example.com)", "Login"])
        self.logins.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.logins.verticalHeader().hide()
        self.logins.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.logins.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for e in self.s.get("site_logins") or []:
            self._login_row(e["pattern"], e["username"])
        lay.addWidget(self.logins)
        self._new_passwords: dict[tuple[str, str], str] = {}
        self._removed_logins: list[tuple[str, str]] = []
        row = QHBoxLayout()
        add = QPushButton("Add...")
        add.clicked.connect(self._add_login)
        rem = QPushButton("Remove")
        rem.clicked.connect(self._remove_login)
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _login_row(self, pattern, user) -> None:
        r = self.logins.rowCount()
        self.logins.insertRow(r)
        self.logins.setItem(r, 0, QTableWidgetItem(pattern))
        self.logins.setItem(r, 1, QTableWidgetItem(user))

    def _add_login(self) -> None:
        pattern, ok = QInputDialog.getText(self, "Site login", "Site (wildcards allowed):")
        if not ok or not pattern.strip():
            return
        user, ok = QInputDialog.getText(self, "Site login", "Login:")
        if not ok or not user:
            return
        pw, ok = QInputDialog.getText(self, "Site login", "Password:", QLineEdit.EchoMode.Password)
        if not ok:
            return
        self._login_row(pattern.strip(), user)
        self._new_passwords[(pattern.strip(), user)] = pw

    def _remove_login(self) -> None:
        r = self.logins.currentRow()
        if r >= 0:
            self._removed_logins.append((self.logins.item(r, 0).text(), self.logins.item(r, 1).text()))
            self.logins.removeRow(r)

    def _sounds(self) -> QWidget:
        s = self.s
        w = QWidget()
        lay = QVBoxLayout(w)
        self.sounds = QCheckBox("Play sounds")
        self.sounds.setChecked(s.get("sounds_enabled"))
        lay.addWidget(self.sounds)
        form = QFormLayout()
        self.sound_edits = {}
        for key, label in (("sound_complete", "Download complete:"), ("sound_failed", "Download failed:"),
                           ("sound_queue", "Queue finished:")):
            edit = QLineEdit(s.get(key))
            edit.setPlaceholderText("System sound")
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            b = QPushButton("Browse...")
            b.clicked.connect(lambda _=False, e=edit: self._pick_wav(e))
            row.addWidget(b)
            form.addRow(label, row)
            self.sound_edits[key] = edit
        lay.addLayout(form)
        lay.addStretch(1)
        return w

    def _updates(self) -> QWidget:
        from tdm import __version__, updater

        s = self.s
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel(f"You are running TDM {__version__}."))
        self.upd_check = QCheckBox("Check for updates automatically")
        self.upd_check.setChecked(s.get("update_check"))
        self.upd_auto = QCheckBox("Download and install updates automatically (when no download is running)")
        self.upd_auto.setChecked(s.get("update_auto_install"))
        self.upd_check.toggled.connect(self.upd_auto.setEnabled)
        self.upd_auto.setEnabled(self.upd_check.isChecked())
        lay.addWidget(self.upd_check)
        lay.addWidget(self.upd_auto)
        lay.addSpacing(8)
        form = QFormLayout()
        self.upd_repo = QLineEdit(s.get("update_repo") or updater.DEFAULT_REPO)
        self.upd_repo.setPlaceholderText("owner/repository")
        self.upd_token = QLineEdit()
        self.upd_token.setEchoMode(QLineEdit.EchoMode.Password)
        self._had_token = bool(updater.get_token())
        self.upd_token.setPlaceholderText("Saved; type to replace" if self._had_token
                                          else "Only needed for a private repository")
        form.addRow("GitHub repository:", self.upd_repo)
        form.addRow("Access token:", self.upd_token)
        lay.addLayout(form)
        self.upd_clear_token = QCheckBox("Remove the saved access token")
        self.upd_clear_token.setVisible(self._had_token)
        lay.addWidget(self.upd_clear_token)
        note = QLabel("Updates come from the repository's GitHub Releases. The token is stored in the "
                      "Windows Credential Manager.")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _pick_wav(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose sound", edit.text(), "Wave files (*.wav)")
        if path:
            edit.setText(path)

    # ------------------------------------------------------------------ save
    def _help(self) -> None:
        QMessageBox.information(
            self, "TDM Options",
            "General: startup, browser capture and windows.\nFile types: which downloads TDM takes over.\n"
            "Save to: folders per category.\nConnection: parallel connections and limits.\n"
            "Proxy: how TDM reaches the internet.\nSite logins: saved credentials.\nSounds: notifications.")

    def _save(self) -> None:
        s = self.s
        cats = []
        for r in range(self.cats.rowCount()):
            name = (self.cats.item(r, 0).text() if self.cats.item(r, 0) else "").strip()
            if name:
                cats.append({"name": name,
                             "extensions": (self.cats.item(r, 1).text() if self.cats.item(r, 1) else "").lower().strip(),
                             "folder": (self.cats.item(r, 2).text() if self.cats.item(r, 2) else "").strip()})
        limits = {}
        for r in range(self.limits.rowCount()):
            host = self.limits.item(r, 0).text().strip().lower() if self.limits.item(r, 0) else ""
            try:
                n = int(self.limits.item(r, 1).text())
            except (AttributeError, ValueError):
                continue
            if host:
                limits[host] = max(1, min(32, n))
        logins = [{"pattern": self.logins.item(r, 0).text(), "username": self.logins.item(r, 1).text()}
                  for r in range(self.logins.rowCount())]
        for (pattern, user), pw in self._new_passwords.items():
            credentials.set_password(f"site:{pattern}", user, pw)
        for pattern, user in self._removed_logins:
            credentials.delete_password(f"site:{pattern}", user)
        if self.p_user.text() and self.p_pass.text():
            credentials.set_password("proxy", self.p_user.text(), self.p_pass.text())

        s.update({
            "launch_on_startup": self.launch.isChecked(),
            "capture_browsers": [k for k, cb in self.browsers.items() if cb.isChecked()],
            "use_alt_bypass": self.alt.isChecked(),
            "monitor_clipboard": self.clip.isChecked(),
            "show_progress_window": self.show_progress.isChecked(),
            "show_file_info_dialog": self.show_info.isChecked(),
            "minimize_to_tray": self.tray.isChecked(),
            "theme": "dark" if self.theme.currentIndex() == 1 else "light",
            "language": self.language.currentData(),
            "capture_extensions": " ".join(self.extensions.toPlainText().upper().split()),
            "capture_exclude_sites": self.exclude.toPlainText().strip(),
            "capture_min_size_kb": self.min_size.value(),
            "download_dir": self.download_dir.text().strip() or s.get("download_dir"),
            "temp_dir": self.temp_dir.text().strip(),
            "categories": cats,
            "show_complete_dialog": self.complete_dialog.isChecked(),
            "complete_dialog_autoclose": self.autoclose.value(),
            "duplicate_action": self.duplicate.currentData(),
            "start_immediately": self.start_now.currentIndex() == 0,
            "virus_scan_cmd": self.virus.text().strip(),
            "max_connections": self.max_conn.value(),
            "max_active": self.max_active.value(),
            "timeout": self.timeout.value(),
            "max_retries": self.retries.value(),
            "min_split_kb": self.min_split.value(),
            "server_limits": limits,
            "proxy_mode": "manual" if self.p_manual.isChecked() else "system" if self.p_system.isChecked() else "none",
            "proxy_type": self.p_type.currentData(),
            "proxy_host": self.p_host.text().strip(),
            "proxy_port": self.p_port.value(),
            "proxy_user": self.p_user.text().strip(),
            "site_logins": logins,
            "sounds_enabled": self.sounds.isChecked(),
            **{k: e.text().strip() for k, e in self.sound_edits.items()},
            "update_check": self.upd_check.isChecked(),
            "update_auto_install": self.upd_auto.isChecked(),
            "update_repo": self.upd_repo.text().strip() or s.get("update_repo"),
        })
        from tdm import updater

        if self.upd_token.text().strip():
            updater.set_token(self.upd_token.text().strip())
        elif self.upd_clear_token.isChecked():
            updater.set_token("")
        self.accept()
