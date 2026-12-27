"""Crimson Cam Simulator window: serves images, a video, a webcam or a stream as a machine-vision camera.

    python -m camera_simulator [--folder DIR | --video FILE | --webcam N | --stream URL]
                               [--order loop|random|once] [--fps 5]
                               [--port 5599] [--name Simulator]
                               [--gige [--ip IP] [--width W --height H]]

--gige serves the camera as a real GigE Vision device (UDP 3956): GigE Vision clients (for example the Hikrobot
MVS SDK) list it as "GigE: <name> SIM-GEV (<ip>)" with no change to the app (see README, GigE mode).
Without --gige, apps reach it over the localhost TCP protocol (docs/PROTOCOL.md, client.py).
Continuous, software trigger, Line0 (hardware) trigger, exposure / gain / frame rate, line outputs and
User Sets behave like the camera.
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np
from PyQt5.QtCore import QEasingCurve, QObject, QPropertyAnimation, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QShortcut,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from camera_simulator import icons, profiles, theme
from camera_simulator.widgets import STATE_ICONS, Card, Chip, StatGrid, StatusHeader
from camera_simulator import vendors
from camera_simulator.server import ORDERS, USER_SETS, VIDEO_EXTENSIONS, SimulatorServer, list_webcams

SOURCE_TYPES = [("Image folder", "folder"), ("Video file", "video"), ("Webcam", "webcam"), ("Stream URL", "stream")]
PLACEHOLDERS = {
    "folder": "Folder of images (jpg, png, bmp, tif); empty = test pattern",
    "video": "Video file (mp4, avi, mov, mkv, ...): one video frame per camera frame",
    "webcam": "Webcam index: 0 = first webcam (Scan lists them)",
    "stream": "rtsp://user:pass@ip:554/stream  or  http://ip:8080/video  (IP camera, phone camera app)",
}

_PREVIEW_W = 480
SOURCE_LABELS = {"folder": "Folder", "video": "Video", "webcam": "Webcam", "stream": "Stream"}
TRIGGER_SOURCES = {0: "Line0", 1: "Line1", 2: "Line2", 7: "Software"}
_LOG_MAX = 500


def _friendly(name: str, value) -> str:
    """Log text for a feature change: names and values a person reads, not register values."""
    try:
        if name == "TriggerMode":
            return "Trigger mode " + ("On" if int(value) else "Off")
        if name == "TriggerSource":
            return "Trigger source " + str(TRIGGER_SOURCES.get(int(value), value))
        if name == "AcquisitionFrameRate":
            return f"Frame rate {float(value):g} fps"
        if name == "ExposureTime":
            return f"Exposure {float(value):g} µs"
        if name == "Gain":
            return f"Gain {float(value):g} dB"
        if name == "LineSelector":
            return f"Line selector Line{int(value)}"
        if name in ("UserSetSelector", "UserSetDefault"):
            return f"{name} {USER_SETS[int(value)]}"
    except (TypeError, ValueError, IndexError):
        pass
    return f"{name} = {value}"


class _Events(QObject):
    """Server events (server threads) -> GUI thread."""
    event = pyqtSignal(str, object)


class FloatingTrigger(QWidget):
    """Trigger bar: slim, frameless, always on top, top-centre of the screen.

    The TRIGGER button sends one Line0 pulse; drag the bar anywhere to move it; right-click for more. Line 1 says
    whether a pulse will count, line 2 who is connected. In trigger mode it grows for a few seconds on each frame
    to show the image sent, and on an ignored pulse or a reject output.
    """
    H, W, H_WIDE, W_WIDE = 56, 400, 88, 500
    GREEN, AMBER, GREY = "#34c759", "#ffb340", "#8e8e93"

    def __init__(self, win: "SimulatorWindow"):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Trigger")
        self.win = win
        self.armed = False
        self.wide = False
        self._has_thumb = False
        self._press = None
        self.dot = QLabel()
        self.dot.setFixedSize(18, 18)
        self.state = QLabel("…")
        self.state.setStyleSheet("color:white;background:transparent;font-weight:700;font-size:14px;")
        self.sub = QLabel()
        self.sub.setStyleSheet("color:#aeb4c2;background:transparent;font-size:11px;")
        self.detail = QLabel()
        self.detail.setStyleSheet("color:#ffffff;background:transparent;font-size:12px;")
        self.detail.hide()
        self.thumb = QLabel()
        self.thumb.setFixedSize(80, 60)
        self.thumb.setStyleSheet("background:#1c2633;border-radius:8px;")
        self.thumb.hide()
        self.btn = QPushButton("TRIGGER")
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setFixedSize(116, 44)
        self.btn.setToolTip("Line0 pulse: the camera sends one frame (F8 while the simulator has focus)")
        self.btn.clicked.connect(win.fire)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(self.state)
        text.addWidget(self.detail)
        text.addWidget(self.sub)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 6, 6, 6)
        row.addWidget(self.dot)
        row.addSpacing(10)
        row.addWidget(self.thumb)
        row.addLayout(text, 1)
        row.addSpacing(8)
        row.addWidget(self.btn, 0, Qt.AlignVCenter)
        self._collapse = QTimer(self)
        self._collapse.setSingleShot(True)
        self._collapse.setInterval(3000)
        self._collapse.timeout.connect(lambda: self._expand(False))
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        area = QApplication.primaryScreen().availableGeometry()
        self.setGeometry(area.center().x() - self.W // 2, area.top() + 10, self.W, self.H)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(theme.NAVY_DARK))
        p.setPen(QPen(QColor(self.GREEN if self.armed else "#2a3646"), 2))
        r = self.rect().adjusted(1, 1, -1, -1)
        radius = min(r.height() / 2.0, 28.0)
        p.drawRoundedRect(r, radius, radius)

    def update_state(self, armed: bool, state: str, sub: str, level: str = "idle"):
        """``state``: will a pulse count; ``sub``: who is connected, frames; ``level``: ok / warn / idle."""
        self.armed = armed
        color = {"ok": self.GREEN, "warn": self.AMBER}.get(level, self.GREY)
        self.dot.setPixmap(icons.pixmap(STATE_ICONS.get(level, "ring"), color, 18))
        self.state.setText(state)
        self.sub.setText(sub)
        bg = theme.GRADIENT if armed else "#3a4556"
        self.btn.setStyleSheet(f"QPushButton{{color:white;font-weight:800;font-size:13px;border:none;"
                               f"border-radius:22px;background:{bg};min-height:44px;padding:0;}}"
                               "QPushButton:pressed{background:#1d2f74;}")
        self.update()

    def _expand(self, on: bool):
        self.detail.setVisible(on and bool(self.detail.text()))
        self.thumb.setVisible(on and self._has_thumb)
        if on == self.wide:
            return
        self.wide = on
        g = self.geometry()
        w, h = (self.W_WIDE, self.H_WIDE) if on else (self.W, self.H)
        self._anim.stop()
        self._anim.setStartValue(g)
        self._anim.setEndValue(QRect(g.center().x() - w // 2, g.top(), w, h))
        self._anim.start()

    def flash(self, text: str, rgb: Optional[np.ndarray] = None):
        """Grow for a few seconds: ``text`` and, for a frame, its thumbnail."""
        self._has_thumb = rgb is not None
        if rgb is not None:
            hh, ww = rgb.shape[:2]
            img = QImage(rgb.data, ww, hh, rgb.strides[0], QImage.Format_RGB888).copy()
            self.thumb.setPixmap(QPixmap.fromImage(img).scaled(80, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.detail.setText(text)
        self._expand(True)
        self._collapse.start()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._press is not None:
            self._anim.stop()
            self.move(e.globalPos() - self._press)

    def mouseReleaseEvent(self, e):
        self._press = None

    def enterEvent(self, e):
        self._collapse.stop()
        if self.detail.text():
            self._expand(True)

    def leaveEvent(self, e):
        self._collapse.start()

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction("Trigger (Line0)", self.win.fire)
        a = m.addAction("Send selected image", self.win.send_selected)
        a.setEnabled(self.win.server.source.kind == "folder")
        m.addAction("Show main window", lambda: (self.win.showNormal(), self.win.raise_(), self.win.activateWindow()))
        m.addSeparator()
        m.addAction("Close", self.close)
        m.exec_(e.globalPos())

    def closeEvent(self, event):
        self.win.float_btn.setChecked(False)
        super().closeEvent(event)


class SimulatorWindow(QMainWindow):
    def __init__(self, server: SimulatorServer, profile: dict = None):
        super().__init__()
        self.server = server
        self.profile = profiles.merged(profile or {"camera_name": server.name, "port": server.port})
        self.floating = None
        self.gige = None  # GigEDevice, set by main() when GigE mode is on
        self._last_preview = 0.0
        self._fps_marks: list = []

        # -- header: is the camera in use, by whom, and will a trigger count?
        self.header = StatusHeader()
        self.hw = self.header.trigger
        self.hw.clicked.connect(self.fire)
        QShortcut(QKeySequence(Qt.Key_F8), self, activated=self.fire, context=Qt.ApplicationShortcut)

        # -- toolbar: profile, trigger bar
        self.profile_box = QComboBox()
        self.profile_box.setMinimumWidth(220)
        self.profile_box.setToolTip("Saved settings: source, rate, trigger, camera memory. Pick one to load it.")
        self.profile_box.activated[str].connect(self.load_profile)
        save_btn = QPushButton("Save")
        save_btn.setToolTip("Save the current settings into this profile")
        save_btn.clicked.connect(lambda: self.save_profile())
        more = QToolButton()
        more.setIcon(icons.icon("more", theme.TEXT, 20))
        more.setToolTip("More profile actions")
        more.setMinimumWidth(52)
        more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(more)
        menu.addAction("Save as new profile…", self.save_profile_as)
        menu.addAction("Delete this profile…", self.delete_profile)
        more.setMenu(menu)
        self.float_btn = QPushButton("Trigger bar")
        self.float_btn.setCheckable(True)
        self.float_btn.setToolTip("Slim always-on-top trigger bar at the top of the screen")
        self.float_btn.toggled.connect(self.toggle_floating)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        label = QLabel("Profile")
        label.setObjectName("muted")
        toolbar.addWidget(label)
        toolbar.addWidget(self.profile_box)
        toolbar.addWidget(save_btn)
        toolbar.addWidget(more)
        toolbar.addStretch(1)
        toolbar.addWidget(self.float_btn)

        # -- source
        self.kind = QComboBox()
        for text, kind in SOURCE_TYPES:
            self.kind.addItem(text, kind)
        self.kind.setCurrentIndex([k for _, k in SOURCE_TYPES].index(server.source.kind))
        self.folder = QLineEdit(server.source.target)
        self.folder.editingFinished.connect(self.apply_source)
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(self.browse)
        self.order = QComboBox()
        self.order.addItems(ORDERS)
        self.order.setCurrentText(server.source.order)
        self.order.setToolTip("Folder / video: loop, random, or once (hold the last)")
        self.order.currentTextChanged.connect(lambda _: self.apply_source())
        self.kind.currentIndexChanged.connect(self.kind_changed)
        self.images = QLabel()
        self.images.setObjectName("muted")
        self.images.setWordWrap(True)
        source = Card("Source")
        r1 = QHBoxLayout()
        r1.addWidget(self.kind, 1)
        r1.addWidget(self.order)
        r2 = QHBoxLayout()
        r2.addWidget(self.folder, 1)
        r2.addWidget(self.browse_btn)
        source.body.addLayout(r1)
        source.body.addLayout(r2)
        source.body.addWidget(self.images)
        self.kind_changed(apply=False)

        # -- acquisition
        self.fps = QDoubleSpinBox()
        self.fps.setRange(0.1, 120.0)
        self.fps.setDecimals(1)
        self.fps.setValue(float(server.features["AcquisitionFrameRate"]))
        self.fps.setSuffix(" fps")
        self.fps.setMinimumWidth(120)
        self.fps.setToolTip("Frame rate in continuous mode (the app may change it)")
        self.fps.editingFinished.connect(lambda: server.set_fps(self.fps.value()))
        self.pause = QPushButton("Pause  (F9)")
        self.pause.setCheckable(True)
        self.pause.setToolTip("Hold back frames, like a stopped line")
        self.pause.toggled.connect(self.toggle_pause)
        QShortcut(QKeySequence(Qt.Key_F9), self, activated=self.pause.toggle, context=Qt.ApplicationShortcut)
        self.auto = QCheckBox("Auto trigger every")
        self.auto.setToolTip("Line0 pulses at a steady rate, like parts passing a sensor")
        self.auto_ms = QSpinBox()
        self.auto_ms.setRange(20, 60000)
        self.auto_ms.setValue(1000)
        self.auto_ms.setSuffix(" ms")
        self.auto_ms.setMinimumWidth(120)
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.fire)
        self.auto.toggled.connect(self.toggle_auto)
        self.auto_ms.valueChanged.connect(lambda v: self.auto_timer.setInterval(v))
        acq = Card("Acquisition")
        grid = QFormLayout()
        grid.setVerticalSpacing(8)
        grid.addRow("Continuous rate", self.fps)
        grid.addRow(self.auto, self.auto_ms)
        acq.body.addLayout(grid)
        acq.body.addWidget(self.pause)

        # -- images: pick the exact one to send (folder sources)
        self.files = QListWidget()
        self.files.setToolTip("Double-click: send this image now. Right-click: more")
        self.files.itemDoubleClicked.connect(lambda _: self.send_selected())
        self.files.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.files_menu)
        send_now = QPushButton("Send selected now")
        send_now.setObjectName("primary")
        send_now.setToolTip("Line0 pulse with this image (counts in hardware trigger mode)")
        send_now.clicked.connect(self.send_selected)
        self.files_card = Card("Send a specific image")
        self.files_card.body.addWidget(self.files, 1)
        self.files_card.body.addWidget(send_now)

        # -- preview
        self.preview = QLabel("No frame served yet")
        self.preview.setObjectName("preview")
        self.preview.setAccessibleName("Last frame sent")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(_PREVIEW_W, int(_PREVIEW_W * 0.75))
        self.caption = QLabel("—")
        self.caption.setObjectName("muted")
        self.caption.setFont(theme.mono_font(9))

        # -- statistics
        self.stats = StatGrid([("frames", "Frames sent"), ("rate", "Actual rate"), ("triggers", "Triggers"),
                               ("pulses", "Reject pulses"), ("exposure", "Exposure"), ("gain", "Gain")], columns=3)
        stats = Card("Statistics")
        stats.body.addWidget(self.stats)

        # -- advanced (restart-only device settings, camera memory)
        self.cam_name = QLineEdit(self.profile["camera_name"])
        self.cam_name.setToolTip("Device name apps show when they list cameras")
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(self.profile["port"]))
        self.port.setToolTip("TCP port of the simulator")
        self.vendor = QComboBox()
        for v in vendors.all_vendors().values():
            self.vendor.addItem(v.label, v.key)
            self.vendor.setItemData(self.vendor.count() - 1, v.sdk, Qt.ToolTipRole)
        self.vendor.setCurrentIndex(max(0, self.vendor.findData(self.server.vendor.key)))
        self.vendor.setToolTip("SDK the app-side TCP adapter is written for: sets error codes and enum values.\n"
                               "GigE mode is standard GigE Vision and works with any vendor's client.")
        self.vendor.currentIndexChanged.connect(lambda _: self.server.set_vendor(self.vendor.currentData()))
        self.gige_on = QCheckBox("Be a GigE Vision camera")
        self.gige_on.setChecked(bool(self.profile["gige"]["enabled"]))
        self.gige_on.setToolTip("GigE Vision apps find the simulator on the network")
        self.power_up = QComboBox()
        self.power_up.addItems(USER_SETS)
        self.power_up.setToolTip("Camera memory loaded at start (UserSetDefault). Apps save settings into\n"
                                 "UserSet1-3 with User Set Save; they are kept in the profile.")
        self.power_up.currentIndexChanged.connect(
            lambda i: self.server.set_feature("UserSetDefault", int(i), by="simulator"))
        self.sets_label = QLabel()
        self.sets_label.setObjectName("faint")
        self.restart_badge = Chip("Restart the simulator to apply name, port and GigE", "warn", 11)
        self.restart_badge.hide()
        for w in (self.cam_name, self.port):
            w.editingFinished.connect(self._restart_check)
        self.gige_on.toggled.connect(lambda _: self._restart_check())
        self.adv_btn = QPushButton("Advanced")
        self.adv_btn.setIcon(icons.icon("chevron-right", theme.TEXT, 16))
        self.adv_btn.setLayoutDirection(Qt.RightToLeft)
        self.adv_btn.setCheckable(True)
        self.adv_btn.setToolTip("Device name, port, GigE, power-up settings")
        self.adv_body = QWidget()
        form = QFormLayout(self.adv_body)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(8)
        form.addRow("Name", self.cam_name)
        form.addRow("TCP port", self.port)
        form.addRow("SDK style", self.vendor)
        form.addRow(self.gige_on)
        form.addRow("Power-up settings", self.power_up)
        form.addRow(self.sets_label)
        form.addRow(self.restart_badge)
        self.adv_body.hide()
        self.adv_btn.toggled.connect(lambda on: (self.adv_body.setVisible(on),
                                                 self.adv_btn.setIcon(icons.icon(
                                                     "chevron-down" if on else "chevron-right", theme.TEXT, 16))))
        adv = Card()
        adv.body.addWidget(self.adv_btn)
        adv.body.addWidget(self.adv_body)

        # -- log
        self.log = QListWidget()
        self.log.setObjectName("log")
        self.log.setFont(theme.mono_font(9))
        self.log.setWordWrap(True)
        self.log.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        log = Card("Activity")
        log.body.addWidget(self.log, 1)

        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(source)
        left.addWidget(acq)
        left.addWidget(self.files_card, 1)
        center = QVBoxLayout()
        center.setSpacing(6)
        center.addWidget(self.preview, 1)
        center.addWidget(self.caption)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(stats)
        right.addWidget(adv)
        right.addWidget(log, 1)
        body = QHBoxLayout()
        body.setSpacing(14)
        lw, rw = QWidget(), QWidget()
        lw.setLayout(left)
        rw.setLayout(right)
        left.setContentsMargins(0, 0, 0, 0)
        right.setContentsMargins(0, 0, 0, 0)
        lw.setFixedWidth(380)
        rw.setFixedWidth(360)
        body.addWidget(lw)
        body.addLayout(center, 1)
        body.addWidget(rw)
        root = QVBoxLayout()
        root.setContentsMargins(16, 14, 16, 10)
        root.setSpacing(12)
        root.addWidget(self.header)
        root.addLayout(toolbar)
        root.addLayout(body, 1)
        w = QWidget()
        w.setObjectName("root")
        w.setLayout(root)
        self.setCentralWidget(w)
        self.statusBar().setSizeGripEnabled(False)
        self.resize(1400, 860)

        self.events = _Events()
        self.events.event.connect(self.on_event, Qt.QueuedConnection)  # keep event order across threads
        server.on_event = lambda kind, data: self.events.event.emit(kind, data)
        self.fill_profiles()
        self.apply_profile(self.profile, power_up=True)
        self.refresh()

    # -- profiles -----------------------------------------------------------
    def fill_profiles(self):
        names = profiles.list_profiles()
        current = self.profile["name"]
        if current not in names:
            names.append(current)
        self.profile_box.blockSignals(True)
        self.profile_box.clear()
        self.profile_box.addItems(sorted(names, key=str.lower))
        self.profile_box.setCurrentText(current)
        self.profile_box.blockSignals(False)

    def collect_profile(self) -> dict:
        p = profiles.merged(self.profile)
        p["source"] = {"kind": self.current_kind(), "target": self.folder.text().strip().strip('"'),
                       "order": self.order.currentText()}
        p["fps"] = float(self.fps.value())
        p["camera_name"] = self.cam_name.text().strip() or "Simulator"
        p["port"] = int(self.port.value())
        p["vendor"] = self.vendor.currentData() or vendors.DEFAULT
        p["gige"] = dict(p["gige"], enabled=self.gige_on.isChecked())
        pos = self.floating.pos() if self.floating is not None else None
        p["trigger"] = {"auto": self.auto.isChecked(), "auto_ms": int(self.auto_ms.value()),
                        "floating": self.float_btn.isChecked(),
                        "floating_pos": [pos.x(), pos.y()] if pos is not None else p["trigger"].get("floating_pos")}
        p["user_sets"] = {k: dict(v) for k, v in self.server.user_sets.items()}
        p["user_set_default"] = int(self.server.features.get("UserSetDefault", 0))
        return p

    def apply_profile(self, p: dict, power_up: bool = False):
        """Puts a profile into the running simulator. Name, port and GigE take effect at the next start."""
        p = profiles.merged(p)
        src = p["source"]
        self.kind.blockSignals(True)
        self.kind.setCurrentIndex([k for _, k in SOURCE_TYPES].index(src.get("kind", "folder")))
        self.kind.blockSignals(False)
        self.order.blockSignals(True)
        self.order.setCurrentText(src.get("order", "loop"))
        self.order.blockSignals(False)
        self.folder.setText(src.get("target", ""))
        self.kind_changed(apply=False)
        self.folder.setText(src.get("target", "") or ("0" if src.get("kind") == "webcam" else ""))
        self.apply_source()
        self.fps.setValue(float(p["fps"]))
        self.server.set_fps(float(p["fps"]))
        idx = self.vendor.findData(p.get("vendor") or vendors.DEFAULT)
        if idx >= 0:
            self.vendor.setCurrentIndex(idx)
        trig = p["trigger"]
        self.auto_ms.setValue(int(trig.get("auto_ms", 1000)))
        self.auto.setChecked(bool(trig.get("auto")))
        self.server.set_user_sets(p.get("user_sets") or {}, int(p.get("user_set_default", 0)), power_up=power_up)
        self.power_up.blockSignals(True)
        self.power_up.setCurrentIndex(int(self.server.features.get("UserSetDefault", 0)))
        self.power_up.blockSignals(False)
        self.profile = p
        if trig.get("floating"):
            self.float_btn.setChecked(True)
            if trig.get("floating_pos") and self.floating is not None:
                self.floating.move(*trig["floating_pos"])
        else:
            self.float_btn.setChecked(False)
        self.fill_profiles()

    def load_profile(self, name: str):
        if not name:
            return
        p = profiles.load(name)
        self.cam_name.setText(p["camera_name"])
        self.port.setValue(int(p["port"]))
        self.gige_on.setChecked(bool(p["gige"]["enabled"]))
        self.apply_profile(p)
        profiles.set_last(name)
        self.add_log(f"Profile '{name}' loaded")
        self.toast(f"Profile '{name}' loaded", "ok")
        self._restart_check()

    def save_profile(self, name: str = None, quiet: bool = False):
        p = self.collect_profile()
        if name:
            p["name"] = name
        path = profiles.save(p)
        self.profile = p
        self.fill_profiles()
        if not quiet:
            self.add_log(f"Profile '{p['name']}' saved ({path})")
            self.toast(f"Profile '{p['name']}' saved", "ok")

    def save_profile_as(self):
        name, ok = QInputDialog.getText(self, "Save profile as", "Profile name:", text=self.profile["name"])
        if ok and name.strip():
            self.save_profile(name.strip())

    def delete_profile(self):
        name = self.profile_box.currentText()
        if not name or QMessageBox.question(self, "Delete profile", f"Delete profile '{name}'?") != QMessageBox.Yes:
            return
        profiles.delete(name)
        self.add_log(f"Profile '{name}' deleted")
        self.toast(f"Profile '{name}' deleted", "info")
        if name == self.profile["name"]:
            self.profile["name"] = profiles.DEFAULT_NAME
        self.fill_profiles()

    def toggle_floating(self, on: bool):
        if on:
            if self.floating is None:
                self.floating = FloatingTrigger(self)
                pos = self.profile["trigger"].get("floating_pos")
                if pos:
                    self.floating.move(*pos)
            self.floating.show()
            self.floating.raise_()
            self.refresh()
        elif self.floating is not None and self.floating.isVisible():
            self.floating.hide()

    # -- controls -----------------------------------------------------------
    def fire(self):
        """One Line0 pulse (header button, trigger bar, F8, auto timer)."""
        self.server.hardware_trigger()

    def files_menu(self, pos):
        item = self.files.itemAt(pos)
        if item is None:
            return
        self.files.setCurrentItem(item)
        m = QMenu(self)
        m.addAction("Send now (Line0 pulse)", self.send_selected)
        m.addAction("Use for the next frame (any mode)", self.queue_selected)
        m.exec_(self.files.mapToGlobal(pos))

    def toast(self, text: str, state: str = "info", ms: int = 5000):
        """Message in the status bar with a state icon; clears itself after ``ms``."""
        bar = self.statusBar()
        if not hasattr(self, "_toast"):
            self._toast = Chip()
            self._toast_timer = QTimer(self)
            self._toast_timer.setSingleShot(True)
            self._toast_timer.timeout.connect(lambda: self._toast.hide())
            bar.addWidget(self._toast)
            bar.setStyleSheet(f"QStatusBar{{background:{theme.SURFACE_1};border-top:1px solid {theme.BORDER};"
                              "min-height:40px;}QStatusBar::item{border:none;}")
        self._toast.set(text, state)
        self._toast.show()
        self._toast_timer.start(ms)

    def _restart_check(self):
        running = (self.server.name, self.server.port, self.gige is not None)
        wanted = (self.cam_name.text().strip() or "Simulator", int(self.port.value()), self.gige_on.isChecked())
        self.restart_badge.setVisible(running != wanted)
        if running != wanted and not self.adv_btn.isChecked():
            self.adv_btn.setChecked(True)

    def current_kind(self) -> str:
        return self.kind.currentData()

    def kind_changed(self, *_, apply: bool = True):
        kind = self.current_kind()
        self.folder.setPlaceholderText(PLACEHOLDERS[kind])
        self.browse_btn.setText({"webcam": "Scan…", "stream": "Connect"}.get(kind, "Browse…"))
        self.order.setEnabled(kind in ("folder", "video"))
        if kind == "webcam" and not self.folder.text().strip().isdigit():
            self.folder.setText("0")
        elif kind != self.server.source.kind:
            self.folder.clear()
        if apply:
            self.apply_source()

    def browse(self):
        kind, start = self.current_kind(), self.folder.text() or os.getcwd()
        if kind == "folder":
            d = QFileDialog.getExistingDirectory(self, "Image folder", start)
        elif kind == "video":
            exts = " ".join("*" + e for e in VIDEO_EXTENSIONS)
            d, _ = QFileDialog.getOpenFileName(self, "Video file", start, f"Videos ({exts});;All files (*)")
        elif kind == "webcam":
            self.add_log("Scanning webcams 0-5…")
            threading.Thread(target=lambda: self.events.event.emit("webcams", {"found": list_webcams()}),
                             daemon=True).start()
            return
        else:
            d = self.folder.text()
        if d:
            self.folder.setText(d)
            self.apply_source()

    def apply_source(self):
        kind = self.current_kind()
        target = self.folder.text().strip().strip('"') or None
        error = ""
        if target and kind == "folder" and not Path(target).is_dir():
            error = f"Folder not found: {target}"
        if target and kind == "video" and not Path(target).is_file():
            error = f"Video not found: {target}"
        if kind == "webcam" and not (target or "").isdigit():
            error = "Webcam: enter an index (0, 1, ...)"
        self.folder.setStyleSheet(f"border:2px solid {theme.DANGER};" if error else "")
        if error:
            self.add_log(error)
            self.toast(error, "error")
            if kind == "webcam":
                return
        if kind != "folder" and target:
            self.add_log(f"Opening {kind} {target}…")
        self.server.set_source(target, self.order.currentText(), kind)

    def _selected_path(self):
        item = self.files.currentItem()
        if item is None or self.server.source.folder is None:
            self.add_log("Select an image in the list first")
            return None
        return str(self.server.source.folder / item.text())

    def send_selected(self):
        path = self._selected_path()
        if path:
            self.server.hardware_trigger(path)

    def queue_selected(self):
        path = self._selected_path()
        if path:
            self.server.queue_image(path)

    def fill_files(self):
        names = [p.name for p in self.server.source.images]
        if names != [self.files.item(i).text() for i in range(self.files.count())]:
            self.files.clear()
            self.files.addItems(names)

    def toggle_pause(self, paused: bool):
        self.pause.setText("Resume  (F9)" if paused else "Pause  (F9)")
        self.server.set_paused(paused)

    def toggle_auto(self, on: bool):
        self.auto_timer.setInterval(self.auto_ms.value())
        self.auto_timer.start() if on else self.auto_timer.stop()

    # -- events -------------------------------------------------------------
    def add_log(self, text: str):
        self.log.addItem(time.strftime("%H:%M:%S  ") + text)
        if self.log.count() > _LOG_MAX:
            self.log.takeItem(0)
        self.log.scrollToBottom()

    def on_event(self, kind: str, data: dict):
        if kind == "frame":
            now = time.monotonic()
            self._fps_marks = [t for t in self._fps_marks if now - t < 5.0] + [now]
            self.caption.setText(f"#{data['n']}   {data['name']}   {data['w']}×{data['h']}")
            if now - self._last_preview > 0.1:  # at most 10 previews a second
                self._last_preview = now
                self.show_preview(data["image"])
            if self._bar() and self.server.features.get("TriggerMode"):
                self.floating.flash(f"#{data['n']}  {data['name']}", data["image"])
        elif kind == "client":
            self.add_log(("App connected " if data["connected"] else "App disconnected ") + data["addr"])
        elif kind == "vendor":
            self.add_log(f"SDK style: {data['label']} (error codes and enum values on the TCP protocol)")
        elif kind == "grabbing":
            self.add_log("Grabbing started" if data["grabbing"] else "Grabbing stopped")
        elif kind == "feature":
            self.add_log(f"{data['by']}: {_friendly(data['name'], data['value'])}")
            if data["name"] == "AcquisitionFrameRate" and not self.fps.hasFocus():
                self.fps.setValue(float(data["value"]))
            if data["name"] == "UserSetDefault":
                self.power_up.blockSignals(True)
                self.power_up.setCurrentIndex(int(data["value"]))
                self.power_up.blockSignals(False)
        elif kind == "trigger":
            why = "app not grabbing" if not self.server.grabbing else f"camera is in {data['mode']}"
            self.add_log(f"{data['source']} trigger" + ("" if data["accepted"] else f" ignored: {why}"))
            if not data["accepted"]:
                self.toast(f"{data['source']} pulse ignored: {why}", "warn", 3000)
                if self._bar():
                    self.floating.flash(f"Pulse ignored: {why}")
            else:
                self._flash_trigger()
        elif kind == "line":
            self.add_log(f"Reject output: Line {data['line']} pulse")
            self.toast(f"Reject pulse on Line {data['line']}", "info", 2500)
            if self._bar():
                self.floating.flash(f"Reject pulse · Line {data['line']}")
        elif kind == "source":
            if data.get("kind", "folder") == "folder":
                self.add_log(f"Images: {data['images']} in {data['folder'] or '(none: test pattern)'} ({data['order']})")
            else:
                self.add_log(f"Source: {data['description']}")
        elif kind == "webcams":
            found = data["found"]
            self.add_log("Webcams: " + (", ".join(f"{i} ({size})" for i, size in found) if found else "none found"))
            if found and not self.folder.text().strip().isdigit():
                self.folder.setText(str(found[0][0]))
        elif kind == "queued":
            self.add_log(f"Next frame: {data['image']}" if data["ok"] else f"Cannot use {data['image']}")
        elif kind == "paused":
            self.add_log("Paused" if data["paused"] else "Resumed")
        elif kind == "user_set":
            if data["action"] == "saved":
                self.add_log(f"Camera memory: settings saved to {data['set']} (kept in profile "
                             f"'{self.profile['name']}')")
                self.toast(f"App saved camera settings to {data['set']}", "ok")
                self.save_profile(quiet=True)
            elif data["action"] == "loaded":
                self.add_log(f"Camera memory: {data['set']} loaded")
            else:
                self.add_log(f"Camera memory: {data['set']} is empty")
        elif kind == "server":
            self.add_log(f"GigE Vision camera on {data['gige']}")
        elif kind == "stream":
            self.add_log("GigE stream to {}:{} (packet {} bytes)".format(*data["dest"][:3]))
        self.refresh()

    def _bar(self) -> bool:
        return self.floating is not None and self.floating.isVisible()

    def show_preview(self, rgb: np.ndarray):
        h, w = rgb.shape[:2]
        image = QImage(rgb.data, w, h, rgb.strides[0], QImage.Format_RGB888).copy()
        self.preview.setPixmap(QPixmap.fromImage(image).scaled(
            self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _flash_trigger(self):
        label = self.stats.values["triggers"]
        label.setStyleSheet(f"color:{theme.CRIMSON};")
        QTimer.singleShot(350, lambda: label.setStyleSheet(""))

    def status(self) -> dict:
        """Everything the header shows, from the server and the GigE front end."""
        s, f = self.server, self.server.features
        ctrl = self.gige.controller if self.gige is not None else None
        tcp = s.owner is not None
        if ctrl:
            who = f"{ctrl[0]} over GigE Vision"
        elif tcp:
            who = f"an app over TCP ({s.owner_addr})"
        else:
            who = ""
        trig_on, src = bool(f.get("TriggerMode")), f.get("TriggerSource")
        if trig_on:
            mode = f"{TRIGGER_SOURCES.get(src, src)} trigger"
        else:
            mode = f"Continuous {float(f.get('AcquisitionFrameRate', 0)):g} fps"
        armed = s.grabbing and not s.paused and trig_on and src == 0
        return {"ctrl": ctrl, "tcp": tcp, "who": who, "trig_on": trig_on, "src": src, "mode": mode,
                "armed": armed}

    def refresh(self):
        s, f = self.server, self.server.features
        st = self.status()
        who, mode, armed = st["who"], st["mode"], st["armed"]
        if self.gige is not None:
            find = f"In your app, find GigE: {s.name} SIM-GEV ({self.gige.ip})."
        else:
            find = f"TCP clients connect to 127.0.0.1:{s.port}. Turn on GigE in Advanced for GigE Vision apps."
        if s.paused:
            label, state = "PAUSED", "warn"
            detail = "Frames are held back (F9 to resume)." + (f" Connected: {who}." if who else "")
        elif s.grabbing:
            label, state, detail = "LIVE", "ok", f"Streaming to {who or 'an app'}  ·  {mode}."
        elif who:
            label, state, detail = "CONNECTED", "info", f"Opened by {who}; acquisition not started."
        else:
            label, state, detail = "WAITING FOR APP", "idle", f"No app connected. {find}"
        self.header.set_state(label, state, detail)
        chips = self.header.chips
        if st["tcp"]:
            chips["tcp"].set(f"TCP · {s.owner_addr}", "info")
        else:
            chips["tcp"].set(f"TCP :{s.port} · listening", "idle")
        if self.gige is None:
            chips["gige"].set("GigE off", "idle", "Turn on in Advanced, then restart")
        elif st["ctrl"]:
            chips["gige"].set(f"GigE · {st['ctrl'][0]}", "info")
        else:
            chips["gige"].set(f"GigE {self.gige.ip} · listening", "idle")
        if armed:
            chips["trigger"].set("ARMED · Line0", "ok")
            hint = "Armed: one frame per press"
        elif st["trig_on"] and st["src"] == 0:
            chips["trigger"].set("Line0 · app not grabbing", "warn")
            hint = "Not armed: app not grabbing"
        elif s.grabbing:
            chips["trigger"].set(mode, "info")
            hint = f"Not armed: {mode.lower()}"
        else:
            chips["trigger"].set(mode, "idle")
            hint = "Start acquisition in your app"
        self.header.set_trigger(armed, hint)
        src = s.source
        err = src.feed.error if src.feed is not None else ""
        if err and not err.startswith("opening"):
            chips["source"].set(f"{SOURCE_LABELS[src.kind]} unavailable", "error", err)
        elif err:
            chips["source"].set(f"{SOURCE_LABELS[src.kind]} opening", "warn", err, icon="clock")
        elif src.kind == "folder":
            n = len(src.images)
            chips["source"].set(f"Folder · {n} images" if n else "Test pattern", "idle", src.description)
        else:
            chips["source"].set(f"{SOURCE_LABELS[src.kind]} · {Path(src.target).name or src.target}", "idle",
                                src.description)
        self.images.setText(src.description)
        self.images.setStyleSheet(f"color:{theme.DANGER};" if err and not err.startswith("opening") else "")
        self.files_card.setVisible(src.kind == "folder")
        self.fill_files()
        marks = self._fps_marks
        rate = (len(marks) - 1) / (marks[-1] - marks[0]) if len(marks) > 2 and marks[-1] > marks[0] else None
        if not s.grabbing or (marks and time.monotonic() - marks[-1] > 5.0):
            rate = None
        self.stats.set("frames", str(s.frame_no))
        self.stats.set("rate", "—" if rate is None else f"{rate:.1f} fps")
        self.stats.set("triggers", str(s.triggers))
        self.stats.set("pulses", str(s.pulses))
        self.stats.set("exposure", f"{float(f.get('ExposureTime', 0)):g} µs")
        self.stats.set("gain", f"{float(f.get('Gain', 0)):g} dB")
        self.sets_label.setText("Saved: " + ", ".join(sorted(s.user_sets)) if s.user_sets else "")
        self.setWindowTitle(f"{label.title()} – {icons.APP_NAME} ({s.name})")
        if self._bar():
            if armed:
                istate, level = "ARMED", "ok"
            elif st["trig_on"] and st["src"] == 0:
                istate, level = "Not armed: app not grabbing", "warn"
            elif s.grabbing:
                istate, level = f"Not armed: {mode.lower()}", "idle"
            else:
                istate, level = "Waiting for app", "idle"
            link = (f"GigE {st['ctrl'][0]}" if st["ctrl"] else ("TCP" if st["tcp"] else "no app"))
            self.floating.update_state(armed, istate, f"{label.title()} · {link} · {s.frame_no} frames", level)

    def closeEvent(self, event):
        try:
            self.save_profile(quiet=True)  # remember everything for next start
        except OSError:
            pass
        if self.floating is not None:
            self.floating.close()
        self.auto_timer.stop()
        if getattr(self, "gige", None) is not None:
            self.gige.stop()
        self.server.stop()
        super().closeEvent(event)


def main() -> int:
    ap = argparse.ArgumentParser(prog="camera_simulator", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--folder", default=None, help="folder of images (default: test pattern)")
    src.add_argument("--video", default=None, help="video file: one video frame per camera frame")
    src.add_argument("--webcam", type=int, default=None, help="webcam index (0 = first webcam)")
    src.add_argument("--stream", default=None, help="stream URL: rtsp://..., http://.../video (IP / phone camera)")
    ap.add_argument("--profile", default=None, help="saved profile to start with (default: the last one used)")
    ap.add_argument("--order", choices=ORDERS, default=None)
    ap.add_argument("--fps", type=float, default=None, help="continuous frame rate")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--name", default=None, help="device name shown in Find camera")
    ap.add_argument("--vendor", choices=vendors.keys(), default=None,
                    help="SDK style of the TCP protocol: error codes / enum values (default: hikrobot)")
    ap.add_argument("--gige", action="store_true", help="also serve as a GigE Vision camera (any GigE Vision client finds it)")
    ap.add_argument("--ip", default=None, help="GigE: IP the camera reports (default: this PC's main IPv4)")
    ap.add_argument("--width", type=int, default=0, help="GigE: fixed image width (default: first image)")
    ap.add_argument("--height", type=int, default=0, help="GigE: fixed image height (default: first image)")
    args = ap.parse_args()

    icons.set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName(icons.APP_NAME)
    app.setWindowIcon(icons.app_icon())
    theme.apply(app)
    prof = profiles.load(args.profile or profiles.last())  # command-line options override the profile
    src = prof["source"]
    if args.video:
        src.update(kind="video", target=args.video)
    elif args.webcam is not None:
        src.update(kind="webcam", target=str(args.webcam))
    elif args.stream:
        src.update(kind="stream", target=args.stream)
    elif args.folder:
        src.update(kind="folder", target=args.folder)
    if args.order:
        src["order"] = args.order
    for key, value in (("fps", args.fps), ("port", args.port), ("camera_name", args.name), ("vendor", args.vendor)):
        if value is not None:
            prof[key] = value
    if args.gige:
        prof["gige"]["enabled"] = True
    for key, value in (("ip", args.ip), ("width", args.width), ("height", args.height)):
        if value:
            prof["gige"][key] = value
    port, name = int(prof["port"]), prof["camera_name"]
    server = SimulatorServer(src.get("target") or None, port=port, order=src.get("order", "loop"),
                             fps=float(prof["fps"]), name=name, serial=f"SIM{port}", kind=src.get("kind"),
                             vendor=prof.get("vendor") if prof.get("vendor") in vendors.keys() else vendors.DEFAULT)
    try:
        server.start()
    except OSError as exc:
        QMessageBox.critical(None, "Camera simulator", f"Cannot listen on port {port}: {exc}\n"
                             "Is another simulator running? Use --port (clients read CAMSIM_PORTS).")
        return 1
    win = SimulatorWindow(server, prof)
    win.add_log(f"Profile '{prof['name']}'. Listening on {server.host}:{server.port}. Apps using the TCP "
                f"protocol find '{name}' on this port.")
    g = prof["gige"]
    if g.get("enabled"):
        from camera_simulator.gige import start_gige
        try:
            win.gige, _ = start_gige(server, g.get("ip") or None, int(g.get("width") or 0), int(g.get("height") or 0))
            win.refresh()
            win.add_log(f"GigE: {win.gige.width}x{win.gige.height} RGB8. GigE Vision clients list "
                        f"'GigE: {name} SIM-GEV ({win.gige.ip})'.")
        except OSError as exc:
            win.add_log(f"GigE mode off: cannot open UDP 3956 ({exc}). Close other camera clients (MVS, pylon viewer, ...) / simulators.")
    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
