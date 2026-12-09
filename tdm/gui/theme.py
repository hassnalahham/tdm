"""Colours and light/dark themes."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from tdm.paths import app_dir

ACCENT = "#0E8A7E"
ACCENT_BRIGHT = "#19C2B0"
TRACK = "#E6E6E6"
STATUS_COLORS = {
    "downloading": ACCENT,
    "connecting": ACCENT,
    "finishing": ACCENT,
    "paused": "#D99100",
    "complete": "#2E9E3E",
    "error": "#C62828",
    "link_expired": "#C62828",
}

_current = "light"


def current() -> str:
    return _current


def is_dark() -> bool:
    return _current == "dark"


def colors() -> dict[str, str]:
    if is_dark():
        return {"bg": "#1F1F1F", "panel": "#2B2B2B", "text": "#E8E8E8", "muted": "#9A9A9A",
                "border": "#3A3A3A", "track": "#3A3A3A", "pending": "#2B2B2B", "glyph": "#D6D6D6"}
    return {"bg": "#F3F3F3", "panel": "#FFFFFF", "text": "#1F1F1F", "muted": "#6B6B6B",
            "border": "#D0D0D0", "track": TRACK, "pending": "#FFFFFF", "glyph": "#3A3F44"}


def _check_image() -> str:
    path = app_dir() / "check.svg"
    if not path.exists():
        path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
            '<path d="M2.5 6.2 5 8.6 9.6 3.4" fill="none" stroke="white" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>', encoding="utf-8")
    return path.as_posix()


def apply(app: QApplication, theme: str) -> None:
    global _current
    _current = "dark" if theme == "dark" else "light"
    c = colors()
    app.setStyle("Fusion")
    font = QFont("Segoe UI", 9)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(c["bg"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(c["panel"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#262626" if is_dark() else "#F7F9F9"))
    pal.setColor(QPalette.ColorRole.Text, QColor(c["text"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(c["panel"] if is_dark() else "#F0F0F0"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(c["panel"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(c["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.Link, QColor(ACCENT))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(c["muted"]))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)

    check = _check_image()
    app.setStyleSheet(f"""
        QToolBar {{ border: none; border-bottom: 1px solid {c['border']}; spacing: 2px; padding: 2px; }}
        QToolButton {{ padding: 3px 6px; border: 1px solid transparent; border-radius: 3px; }}
        QToolButton:hover {{ border-color: {c['border']}; background: {'#333' if is_dark() else '#E9F4F3'}; }}
        QToolButton:focus {{ border-color: {ACCENT}; }}
        QTreeView, QTableView, QListWidget {{ border: 1px solid {c['border']}; }}
        QHeaderView::section {{ padding: 3px 6px; border: none; border-right: 1px solid {c['border']};
            border-bottom: 1px solid {c['border']}; background: {c['bg']}; }}
        QProgressBar {{ border: 1px solid {c['border']}; background: {c['track']}; height: 14px;
            text-align: center; border-radius: 0px; }}
        QProgressBar::chunk {{ background: {ACCENT}; }}
        QPushButton[primary="true"] {{ background: {ACCENT}; color: white; border: 1px solid {ACCENT};
            padding: 4px 14px; border-radius: 2px; }}
        QPushButton[primary="true"]:hover {{ background: #0B776D; }}
        QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {ACCENT}; }}
        QStatusBar {{ border-top: 1px solid {c['border']}; }}
        QCheckBox::indicator, QGroupBox::indicator {{ width: 13px; height: 13px; border-radius: 2px;
            border: 1px solid {'#7A7A7A' if is_dark() else '#8A8A8A'}; background: {c['panel']}; }}
        QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
        QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({check}); }}
        QCheckBox::indicator:disabled {{ border-color: {c['border']}; background: {c['bg']}; }}
        QCheckBox::indicator:checked:disabled {{ background: {c['muted']}; border-color: {c['muted']}; }}
        QToolButton[dialogButton="true"] {{ padding: 4px 22px 4px 12px; border: 1px solid {c['border']};
            border-radius: 2px; background: {'#333' if is_dark() else '#F7F7F7'}; }}
    """)
