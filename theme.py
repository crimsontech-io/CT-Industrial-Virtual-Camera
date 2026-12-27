"""Look of the simulator window: one palette and one Qt stylesheet.

Light theme with a crimson-to-navy accent and dark image panels. Every interactive control is at least 44 px
high (touch). Change the tokens below to re-skin the app.
"""
from __future__ import annotations

from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPalette

CRIMSON, CRIMSON_H = "#be1e45", "#a91a3c"
NAVY, NAVY_H = "#263b90", "#1d2f74"
NAVY_DARK = "#0b1a2a"  # image panels, trigger bar
INK = "#ffffff"
SURFACE_1, SURFACE_2, SURFACE_3 = "#f7f8fb", "#f2f3f8", "#e9ecf4"
BORDER, BORDER_BRIGHT = "#e4e7ef", "#cfd5e3"
TEXT, TEXT_MUTED, TEXT_FAINT = "#1c1c1c", "#55606f", "#9aa2b0"
SUCCESS, WARNING, DANGER, INFO = "#15803d", "#b45309", "#b91c1c", "#1d4ed8"
SUCCESS_BG, WARNING_BG, DANGER_BG, INFO_BG, IDLE_BG = "#e7f6ec", "#fdf1e3", "#fbe9e9", "#e8eefc", "#eef0f5"

TOUCH = 44  # minimum control height, px
RADIUS_SM, RADIUS_MD, RADIUS_LG = 8, 14, 18
GRADIENT = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {CRIMSON}, stop:1 {NAVY})"
GRADIENT_H = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {CRIMSON_H}, stop:1 {NAVY_H})"

# state name -> (text colour, background) for status chips
STATES = {
    "ok": (SUCCESS, SUCCESS_BG),
    "warn": (WARNING, WARNING_BG),
    "error": (DANGER, DANGER_BG),
    "info": (NAVY, INFO_BG),
    "idle": (TEXT_MUTED, IDLE_BG),
}


def ui_font(size: int = 10, weight: int = QFont.Normal) -> QFont:
    families = set(QFontDatabase().families())
    family = next((f for f in ("Montserrat", "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans") if f in families),
                  "Sans Serif")
    font = QFont(family, size)
    font.setWeight(weight)
    return font


def mono_font(size: int = 9) -> QFont:
    families = set(QFontDatabase().families())
    family = next((f for f in ("JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono") if f in families),
                  "Monospace")
    return QFont(family, size)


def chip_style(state: str, size: int = 12) -> str:
    fg, bg = STATES.get(state, STATES["idle"])
    return (f"color:{fg};background:{bg};border:1px solid {fg}33;border-radius:{TOUCH // 2 - 8}px;"
            f"padding:4px 12px;font-size:{size}px;font-weight:600;")


STYLESHEET = f"""
QMainWindow, QWidget#root {{ background:{SURFACE_1}; }}
QWidget {{ color:{TEXT}; }}
QToolTip {{ color:{INK}; background:{NAVY_DARK}; border:none; padding:6px 8px; border-radius:6px; }}

QFrame#card {{ background:{INK}; border:1px solid {BORDER}; border-radius:{RADIUS_MD}px; }}
QLabel#cardTitle {{ color:{TEXT_MUTED}; font-size:11px; font-weight:700; letter-spacing:1px; }}
QLabel#muted {{ color:{TEXT_MUTED}; }}
QLabel#faint {{ color:{TEXT_FAINT}; font-size:11px; }}
QLabel#statValue {{ font-size:18px; font-weight:700; color:{TEXT}; }}
QLabel#statLabel {{ color:{TEXT_MUTED}; font-size:12px; font-weight:600; }}

QPushButton, QToolButton {{
    min-height:{TOUCH}px; padding:0 18px; border-radius:{RADIUS_SM + 2}px;
    background:{INK}; color:{TEXT}; border:1px solid {BORDER_BRIGHT}; font-weight:600;
}}
QPushButton:hover, QToolButton:hover {{ background:{SURFACE_2}; border-color:{NAVY}; }}
QPushButton:pressed, QToolButton:pressed {{ background:{SURFACE_3}; }}
QPushButton:checked {{ background:{INFO_BG}; color:{NAVY}; border:2px solid {NAVY}; }}
QPushButton:disabled {{ color:{TEXT_FAINT}; background:{SURFACE_2}; border-color:{BORDER}; }}
QPushButton:focus, QToolButton:focus {{ border:2px solid {NAVY}; }}
QToolButton::menu-indicator {{ image:none; width:0; }}

QPushButton#primary {{ background:{GRADIENT}; color:{INK}; border:none; }}
QPushButton#primary:hover {{ background:{GRADIENT_H}; }}
QPushButton#primary:pressed {{ background:{NAVY_H}; }}
QPushButton#primary:disabled {{ background:{BORDER_BRIGHT}; color:{INK}; }}
QPushButton#trigger {{
    background:{GRADIENT}; color:{INK}; border:none; min-height:64px; min-width:180px;
    border-radius:{RADIUS_MD}px; font-size:17px; font-weight:800; letter-spacing:1px;
}}
QPushButton#trigger:hover {{ background:{GRADIENT_H}; }}
QPushButton#trigger:pressed {{ background:{NAVY_H}; padding-top:2px; }}
QPushButton#trigger:focus {{ border:2px solid {NAVY_DARK}; }}
QPushButton#danger {{ color:{DANGER}; }}
QPushButton#danger:hover {{ background:{DANGER_BG}; border-color:{DANGER}; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    min-height:{TOUCH}px; padding:0 12px; background:{INK}; border:1px solid {BORDER_BRIGHT};
    border-radius:{RADIUS_SM}px; selection-background-color:{NAVY};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border:2px solid {CRIMSON}; }}
QComboBox::drop-down {{ width:36px; border:none; }}
QComboBox QAbstractItemView {{ background:{INK}; border:1px solid {BORDER}; selection-background-color:{INFO_BG};
    selection-color:{NAVY}; outline:0; }}
QComboBox QAbstractItemView::item {{ min-height:{TOUCH - 4}px; padding:0 10px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width:28px; border:none; background:transparent; }}

QCheckBox {{ min-height:{TOUCH}px; spacing:10px; font-weight:600; }}
QCheckBox::indicator {{ width:22px; height:22px; border-radius:6px; border:2px solid {BORDER_BRIGHT};
    background:{INK}; }}
QCheckBox::indicator:checked {{ background:{CRIMSON}; border-color:{CRIMSON}; }}
QCheckBox::indicator:focus {{ border-color:{NAVY}; }}

QListWidget {{ background:{INK}; border:1px solid {BORDER}; border-radius:{RADIUS_SM}px; outline:0; padding:4px; }}
QListWidget::item {{ min-height:{TOUCH - 4}px; padding:0 10px; border-radius:6px; }}
QListWidget::item:selected {{ background:{INFO_BG}; color:{NAVY}; }}
QListWidget::item:hover {{ background:{SURFACE_2}; }}
QListWidget#log {{ font-size:12px; }}
QListWidget#log::item {{ min-height:22px; }}

QScrollBar:vertical {{ width:12px; background:transparent; margin:2px; }}
QScrollBar::handle:vertical {{ background:{BORDER_BRIGHT}; border-radius:4px; min-height:32px; }}
QScrollBar:horizontal {{ height:12px; background:transparent; margin:2px; }}
QScrollBar::handle:horizontal {{ background:{BORDER_BRIGHT}; border-radius:4px; min-width:32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}

QMenu {{ background:{INK}; border:1px solid {BORDER}; padding:6px; border-radius:{RADIUS_SM}px; }}
QMenu::item {{ min-height:{TOUCH - 8}px; padding:0 24px 0 14px; border-radius:6px; }}
QMenu::item:selected {{ background:{INFO_BG}; color:{NAVY}; }}
QMenu::separator {{ height:1px; background:{BORDER}; margin:6px 4px; }}

QLabel#preview {{ background:{NAVY_DARK}; color:{TEXT_FAINT}; border-radius:{RADIUS_MD}px; }}
QFrame#header {{ background:{INK}; border:1px solid {BORDER}; border-radius:{RADIUS_LG}px; }}
QFrame#accent {{ background:{GRADIENT}; border:none; border-radius:2px; }}
"""


def apply(app) -> None:
    """Theme the whole application."""
    import os
    import tempfile

    from camera_simulator import icons

    tick = os.path.join(tempfile.gettempdir(), "camsim_tick.png").replace("\\", "/")
    icons.pixmap("tick", INK, 22).save(tick)  # Qt stylesheets take checkbox marks only from files
    app.setStyle("Fusion")
    app.setFont(ui_font(10))
    pal = app.palette()
    for role, color in ((QPalette.Window, SURFACE_1), (QPalette.Base, INK), (QPalette.Text, TEXT),
                        (QPalette.Button, INK), (QPalette.ButtonText, TEXT), (QPalette.Highlight, NAVY),
                        (QPalette.HighlightedText, INK), (QPalette.WindowText, TEXT)):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET + f"QCheckBox::indicator:checked {{ image:url({tick}); }}\n")
