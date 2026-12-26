"""Design tokens and the application style sheet.

The chrome is strictly neutral grey, like a grading suite: it does not tint how the
picture is perceived, and it leaves colour to one meaning only, the characters.
"""

from __future__ import annotations

import zlib

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from castsnap.core.project import HOTKEYS, Character

STAGE = "#0E0F10"
BASE = "#1A1B1D"
RAISED = "#26282B"
HOVER = "#313438"
LINE = "#36393E"
CONTROL_LINE = "#6D727A"
MUTED = "#A3A8B0"
TEXT = "#F0F1F2"
PAPER = "#F3F3F1"
INK = "#17181A"
ERROR = "#FF9A8F"

# One colour per hotkey. All are light enough to carry INK text.
CHARACTER_COLOURS = (
    "#FF8068",
    "#F4B63F",
    "#A5CC57",
    "#43C6A4",
    "#5BB4F2",
    "#9A97FA",
    "#DD84E3",
    "#F7739F",
    "#CDA57F",
)

RADIUS = 10


def character_colour(character: Character) -> QColor:
    """Return a colour that stays the same when other characters are removed."""
    if character.hotkey in HOTKEYS:
        index = HOTKEYS.index(character.hotkey)
    else:
        index = zlib.crc32(character.folder.encode()) % len(CHARACTER_COLOURS)
    return QColor(CHARACTER_COLOURS[index])


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    result = QFont(QApplication.font())
    result.setPixelSize(size)
    result.setWeight(weight)
    return result


def timecode_font(size: int) -> QFont:
    result = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    result.setPixelSize(size)
    result.setWeight(QFont.Weight.Medium)
    return result


STYLE_SHEET = f"""
* {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, QWidget#page {{ background: {BASE}; }}
QWidget#panel {{ background: {BASE}; border-left: 1px solid {LINE}; }}
QWidget#topBar {{ background: {BASE}; border-bottom: 1px solid {LINE}; }}
QWidget#footer {{ background: {BASE}; border-top: 1px solid {LINE}; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="lead"] {{ font-size: 16px; color: {MUTED}; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="setting"] {{ color: {MUTED}; }}
QLabel[role="chip"] {{
    color: {MUTED}; background: {RAISED}; border-radius: 13px; padding: 5px 12px;
}}
QLabel[role="chip"][active="true"] {{ color: {INK}; background: {PAPER}; font-weight: 600; }}

QPushButton, QToolButton {{
    background: {RAISED}; border: 1px solid transparent; border-radius: 8px;
    padding: 7px 14px; font-weight: 500;
}}
QToolButton {{ padding: 7px; }}
QToolButton::menu-indicator {{ image: none; }}
QPushButton:hover, QToolButton:hover {{ background: {HOVER}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {LINE}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {PAPER}; }}
QPushButton:disabled, QToolButton:disabled {{ color: #6A6E75; background: #202224; }}
QPushButton[role="primary"] {{
    background: {PAPER}; color: {INK}; font-size: 15px; font-weight: 600; padding: 12px 20px;
}}
QPushButton[role="primary"]:hover {{ background: #FFFFFF; }}
QPushButton[role="primary"]:pressed {{ background: #D6D6D3; }}
QPushButton[role="primary"]:focus {{ border: 2px solid {CHARACTER_COLOURS[4]}; }}
QPushButton[role="primary"]:disabled {{ background: {RAISED}; color: #7D828A; }}
QPushButton[role="quiet"], QToolButton[role="quiet"] {{ background: transparent; }}
QPushButton[role="quiet"]:hover, QToolButton[role="quiet"]:hover {{ background: {RAISED}; }}
QToolButton[role="toggle"] {{ background: transparent; }}
QToolButton[role="toggle"]:hover {{ background: {RAISED}; }}
QToolButton[role="toggle"]:checked {{ background: {LINE}; }}
QPushButton[role="link"] {{
    background: transparent; color: {MUTED}; padding: 2px 8px; border-radius: 6px;
}}
QPushButton[role="link"]:hover {{ color: {TEXT}; background: {RAISED}; }}
QWidget#footer QPushButton {{ font-weight: 400; }}
QPushButton[role="recent"] {{ text-align: left; padding: 12px 16px; }}

QFrame#segments {{ background: {STAGE}; border-radius: 8px; }}
QFrame#segments QPushButton {{
    background: transparent; color: {MUTED}; padding: 5px 12px; border-radius: 6px; margin: 2px;
}}
QFrame#segments[compact="true"] QPushButton {{ padding: 5px 4px; }}
QFrame#segments QPushButton:hover {{ color: {TEXT}; }}
QFrame#segments QPushButton:checked {{ background: {LINE}; color: {TEXT}; }}
QFrame#segments QPushButton:focus {{ border-color: {PAPER}; }}

QLineEdit, QSpinBox {{
    background: {STAGE}; border: 1px solid {LINE}; border-radius: 8px; padding: 7px 10px;
    selection-background-color: {CONTROL_LINE};
}}
QLineEdit:hover, QSpinBox:hover {{ border-color: {CONTROL_LINE}; }}
QLineEdit:focus, QSpinBox:focus {{ border-color: {PAPER}; }}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 3px; min-height: 32px;
    margin: 0 2px; }}
QScrollBar::handle:vertical:hover {{ background: {CONTROL_LINE}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; border: none; height: 0; }}

QMenu {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {LINE}; }}
QMenu::item:disabled {{ color: #6A6E75; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QMenuBar {{ background: {BASE}; }}
QMenuBar::item {{ padding: 5px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {RAISED}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px 8px; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: BASE,
        QPalette.ColorRole.Base: STAGE,
        QPalette.ColorRole.AlternateBase: RAISED,
        QPalette.ColorRole.Button: RAISED,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.PlaceholderText: "#858A92",
        QPalette.ColorRole.Highlight: CONTROL_LINE,
        QPalette.ColorRole.HighlightedText: TEXT,
    }
    for role, colour in roles.items():
        palette.setColor(role, QColor(colour))
    app.setPalette(palette)
    app.setStyleSheet(STYLE_SHEET)
