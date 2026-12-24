"""Colours and the application style sheet."""

from ..paths import RES_DIR

ACCENT = "#d9b25f"
BG = "#0f1013"
SURFACE = "#17181d"
SURFACE_2 = "#20222a"
BORDER = "#282a33"
TEXT = "#f0eff2"
MUTED = "#a3a5b3"
SUBTLE = "#767988"
GOOD = "#5fc58a"
BAD = "#ef7a72"
BLUE = "#7db4f0"

ERAS = {"Lith": "#c79a6b", "Meso": "#b8bcc6", "Neo": "#8fb7d9", "Axi": "#e6c35c", "Requiem": "#e0716c",
        "Omnia": "#b99bf0"}
RARITY = {"COMMON": "#c79a6b", "UNCOMMON": "#c3c7d1", "RARE": "#e6c35c"}
TIPS = {"relic": BLUE, "claim": GOOD, "build": GOOD, "sell": ACCENT, "baro": "#b99bf0", "rank": MUTED}
CHECK = (RES_DIR / "check.svg").as_posix()

STYLE = f"""
QWidget {{ color: {TEXT}; font-size: 10.5pt; }}
QMainWindow, QDialog, QWidget#page, QWidget#root {{ background: {BG}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 18pt; font-weight: 700; }}
QLabel#brand {{ font-size: 14pt; font-weight: 700; color: {ACCENT}; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="small"] {{ color: {MUTED}; font-size: 9.5pt; }}
QLabel[role="heading"] {{ font-size: 12pt; font-weight: 700; }}
QLabel[role="number"] {{ font-size: 16pt; font-weight: 700; }}
QLabel[state="good"] {{ color: {GOOD}; }}
QLabel[state="bad"] {{ color: {BAD}; }}

QFrame#sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QFrame#sidebar QPushButton {{
    background: transparent; border: none; border-radius: 8px; padding: 10px 14px;
    text-align: left; color: {MUTED}; font-size: 11pt; font-weight: 600;
}}
QFrame#sidebar QPushButton:hover {{ color: {TEXT}; background: {SURFACE_2}; }}
QFrame#sidebar QPushButton:checked {{ color: {TEXT}; background: {SURFACE_2}; border-left: 3px solid {ACCENT}; }}
QFrame#sidebar QPushButton:focus {{ color: {TEXT}; }}

QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#tip {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#tip[clickable="true"]:hover, QFrame#tip[clickable="true"]:focus {{ background: {SURFACE_2}; border-color: {SUBTLE}; }}

QPushButton {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover, QPushButton:focus {{ border-color: {SUBTLE}; }}
QPushButton#primary {{ background: {ACCENT}; color: #1b1608; border: none; font-weight: 700; padding: 9px 18px; }}
QPushButton#primary:hover, QPushButton#primary:focus {{ background: #e8c679; }}
QPushButton#chip {{ background: transparent; border-radius: 15px; padding: 5px 13px; color: {MUTED}; }}
QPushButton#chip:hover {{ color: {TEXT}; }}
QPushButton#chip:checked {{ background: {ACCENT}; color: #1b1608; border-color: {ACCENT}; font-weight: 600; }}

QLineEdit, QSpinBox, QComboBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 10px;
    selection-background-color: {ACCENT}; selection-color: #1b1608;
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QSpinBox::up-button, QSpinBox::down-button {{ background: transparent; border: none; width: 20px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; border: 1px solid {BORDER}; selection-background-color: {ACCENT}; selection-color: #1b1608; }}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid {SUBTLE}; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({CHECK}); }}

QTableView {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 4px; outline: none; alternate-background-color: #1a1b21; }}
QTableView::item {{ padding: 0 10px; border: none; }}
QTableView::item:selected {{ background: #37301f; color: {TEXT}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER}; padding: 9px 10px; font-size: 9.5pt; font-weight: 600; }}
QHeaderView::up-arrow, QHeaderView::down-arrow {{ subcontrol-position: top center; width: 9px; height: 9px; }}
QHeaderView::section:hover {{ color: {TEXT}; }}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3a3d49; border-radius: 3px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {SUBTLE}; }}
QScrollBar:horizontal {{ height: 0; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; width: 0; background: none; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; color: #1b1608; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px 7px; }}
"""
