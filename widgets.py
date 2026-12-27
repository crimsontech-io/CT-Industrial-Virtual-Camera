"""Building blocks of the simulator window: cards, status chips, the camera status header, stat tiles."""
from __future__ import annotations

from typing import Dict, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from camera_simulator import icons, theme

STATE_ICONS = {"ok": "check", "warn": "warn", "error": "error", "info": "dot", "idle": "ring"}


class Card(QFrame):
    """White rounded panel with a small uppercase title; put content in ``card.body``."""

    def __init__(self, title: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 16)
        outer.setSpacing(10)
        if title:
            label = QLabel(title.upper())
            label.setObjectName("cardTitle")
            outer.addWidget(label)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)


class Chip(QFrame):
    """Status pill: icon + words. ``set(text, state)`` with state ok / warn / error / info / idle. The icon shape
    and the text carry the meaning; colour is a second signal, never the only one."""

    def __init__(self, text: str = "", state: str = "idle", size: int = 12):
        super().__init__()
        self.setObjectName("chip")
        self._size = size
        self.icon = QLabel()
        self.icon.setFixedSize(14, 14)
        self.label = QLabel()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 12, 4)
        lay.setSpacing(6)
        lay.addWidget(self.icon)
        lay.addWidget(self.label)
        self.setMinimumHeight(30)
        self.set(text, state)

    def set(self, text: str, state: str = "idle", tooltip: str = "", icon: str = "") -> None:
        fg, bg = theme.STATES.get(state, theme.STATES["idle"])
        self.setStyleSheet(f"QFrame#chip{{background:{bg};border:1px solid {fg}40;border-radius:15px;}}"
                           f"QLabel{{color:{fg};background:transparent;border:none;font-size:{self._size}px;"
                           "font-weight:600;}")
        self.icon.setPixmap(icons.pixmap(icon or STATE_ICONS.get(state, "ring"), fg, 14))
        self.label.setText(text)
        self.setToolTip(tooltip)


class StatusHeader(QFrame):
    """Answers "is the camera in use?" at a glance.

    Big state (LIVE / CONNECTED / READY / PAUSED), one sentence saying who is connected and how, chips for both
    front ends, trigger and source, and the big trigger button.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("header")
        accent = QFrame()
        accent.setObjectName("accent")
        accent.setFixedWidth(5)
        self.dot = QLabel()
        self.dot.setFixedSize(20, 20)
        self.state = QLabel("READY")
        self.state.setFont(theme.ui_font(18, QFont.ExtraBold))
        self.detail = QLabel()
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        self.chips: Dict[str, Chip] = {k: Chip() for k in ("tcp", "gige", "trigger", "source")}
        self.trigger = QPushButton("TRIGGER")
        self.trigger.setObjectName("trigger")
        self.trigger.setCursor(Qt.PointingHandCursor)
        self.trigger.setToolTip("Line0 pulse (photo sensor): the camera sends one frame   [F8]")
        self.trigger_hint = QLabel()
        self.trigger_hint.setObjectName("faint")
        self.trigger_hint.setAlignment(Qt.AlignCenter)

        title = QHBoxLayout()
        title.setSpacing(10)
        title.addWidget(self.dot)
        title.addWidget(self.state)
        title.addStretch(1)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        for key in ("tcp", "gige", "trigger", "source"):
            chips.addWidget(self.chips[key])
        chips.addStretch(1)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addLayout(title)
        left.addWidget(self.detail)
        left.addLayout(chips)
        right = QVBoxLayout()
        right.setSpacing(4)
        right.addWidget(self.trigger)
        right.addWidget(self.trigger_hint)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 18, 0)
        row.setSpacing(16)
        row.addWidget(accent)
        inner = QHBoxLayout()
        inner.setContentsMargins(4, 14, 0, 14)
        inner.addLayout(left, 1)
        row.addLayout(inner, 1)
        row.addLayout(right)

    def set_state(self, label: str, state: str, detail: str) -> None:
        fg, _ = theme.STATES.get(state, theme.STATES["idle"])
        self.dot.setPixmap(icons.pixmap({"warn": "warn", "error": "error", "idle": "ring"}.get(state, "dot"), fg, 20))
        self.state.setText(label)
        self.state.setStyleSheet(f"color:{fg};")
        self.detail.setText(detail)

    def set_trigger(self, armed: bool, hint: str) -> None:
        self.trigger_hint.setText(hint)
        self.trigger_hint.setStyleSheet(f"color:{theme.SUCCESS if armed else theme.TEXT_MUTED};font-size:12px;"
                                        "font-weight:600;")


class StatGrid(QWidget):
    """Tiles of value + label (frames, rate, triggers, ...)."""

    def __init__(self, items, columns: int = 2, parent: Optional[QWidget] = None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        self.values: Dict[str, QLabel] = {}
        for i, (key, label) in enumerate(items):
            value = QLabel("—")
            value.setObjectName("statValue")
            value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            caption = QLabel(label)
            caption.setObjectName("statLabel")
            box = QVBoxLayout()
            box.setSpacing(0)
            box.addWidget(value)
            box.addWidget(caption)
            grid.addLayout(box, i // columns, i % columns)
            self.values[key] = value

    def set(self, key: str, text: str) -> None:
        self.values[key].setText(text)
        self.values[key].setToolTip(text)
