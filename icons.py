"""Small vector icons drawn with QPainter: no image files, crisp at any DPI, coloured per state."""
from __future__ import annotations

from functools import lru_cache

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import QApplication

NAMES = ("tick", "check", "warn", "error", "dot", "ring", "clock", "chevron-right", "chevron-down", "more", "bolt")


def _pen(color: QColor, width: float) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _draw(p: QPainter, name: str, color: QColor, s: float) -> None:
    w = max(1.5, s / 9.0)
    c = QPointF(s / 2, s / 2)
    if name == "tick":  # bare tick in ``color`` (checkbox mark)
        path = QPainterPath(QPointF(s * 0.2, s * 0.52))
        path.lineTo(s * 0.42, s * 0.74)
        path.lineTo(s * 0.8, s * 0.3)
        p.setPen(_pen(color, max(2.0, s / 7.0)))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    elif name == "check":  # filled circle, white tick
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QRectF(0.5, 0.5, s - 1, s - 1))
        path = QPainterPath(QPointF(s * 0.28, s * 0.52))
        path.lineTo(s * 0.44, s * 0.67)
        path.lineTo(s * 0.73, s * 0.36)
        p.setPen(_pen(QColor("white"), w * 1.1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    elif name == "warn":  # filled triangle, white "!"
        tri = QPainterPath(QPointF(s / 2, s * 0.06))
        tri.lineTo(s * 0.96, s * 0.9)
        tri.lineTo(s * 0.04, s * 0.9)
        tri.closeSubpath()
        p.setPen(_pen(color, w * 0.8))
        p.setBrush(color)
        p.drawPath(tri)
        p.setPen(_pen(QColor("white"), w * 1.1))
        p.drawLine(QPointF(s / 2, s * 0.36), QPointF(s / 2, s * 0.6))
        p.drawPoint(QPointF(s / 2, s * 0.76))
    elif name == "error":  # filled circle, white cross
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QRectF(0.5, 0.5, s - 1, s - 1))
        p.setPen(_pen(QColor("white"), w * 1.1))
        p.drawLine(QPointF(s * 0.34, s * 0.34), QPointF(s * 0.66, s * 0.66))
        p.drawLine(QPointF(s * 0.66, s * 0.34), QPointF(s * 0.34, s * 0.66))
    elif name == "dot":  # solid dot with a soft halo (connected / live)
        halo = QColor(color)
        halo.setAlpha(60)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QRectF(0.5, 0.5, s - 1, s - 1))
        p.setBrush(color)
        p.drawEllipse(c, s * 0.27, s * 0.27)
    elif name == "ring":  # hollow circle (idle / listening)
        p.setPen(_pen(color, w))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, s / 2 - w, s / 2 - w)
    elif name == "clock":  # opening / waiting
        p.setPen(_pen(color, w))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, s / 2 - w, s / 2 - w)
        p.drawLine(c, QPointF(s / 2, s * 0.26))
        p.drawLine(c, QPointF(s * 0.7, s * 0.58))
    elif name in ("chevron-right", "chevron-down"):
        path = QPainterPath()
        if name == "chevron-right":
            path.moveTo(s * 0.38, s * 0.22)
            path.lineTo(s * 0.66, s * 0.5)
            path.lineTo(s * 0.38, s * 0.78)
        else:
            path.moveTo(s * 0.22, s * 0.38)
            path.lineTo(s * 0.5, s * 0.66)
            path.lineTo(s * 0.78, s * 0.38)
        p.setPen(_pen(color, w * 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    elif name == "more":  # three dots
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for x in (0.2, 0.5, 0.8):
            p.drawEllipse(QPointF(s * x, s / 2), s * 0.09, s * 0.09)
    elif name == "bolt":  # trigger pulse
        path = QPainterPath(QPointF(s * 0.58, s * 0.04))
        for x, y in ((0.2, 0.56), (0.47, 0.56), (0.4, 0.96), (0.8, 0.42), (0.53, 0.42)):
            path.lineTo(s * x, s * y)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(path)


@lru_cache(maxsize=256)
def pixmap(name: str, color: str, size: int = 16) -> QPixmap:
    app = QApplication.instance()
    ratio = app.devicePixelRatio() if app is not None else 1.0
    px = QPixmap(int(size * ratio), int(size * ratio))
    px.setDevicePixelRatio(ratio)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    _draw(p, name, QColor(color), float(size))
    p.end()
    return px


def icon(name: str, color: str, size: int = 16) -> QIcon:
    return QIcon(pixmap(name, color, size))


APP_NAME = "Crimson Cam Simulator"


def app_pixmap(size: int = 256) -> QPixmap:
    """The app icon: crimson-to-navy tile with a white machine-vision camera (body, lens, status light)."""
    s = float(size)
    px = QPixmap(size, size)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    grad = QLinearGradient(0, 0, s, s)
    grad.setColorAt(0.0, QColor("#be1e45"))
    grad.setColorAt(1.0, QColor("#263b90"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)
    white = QColor("white")
    p.setBrush(white)  # camera body + lens hood on the right (side view of an industrial camera)
    p.drawRoundedRect(QRectF(s * 0.14, s * 0.32, s * 0.48, s * 0.38), s * 0.06, s * 0.06)
    p.drawRoundedRect(QRectF(s * 0.6, s * 0.38, s * 0.24, s * 0.26), s * 0.04, s * 0.04)
    p.setBrush(QColor("#263b90"))  # lens glass
    p.drawEllipse(QPointF(s * 0.72, s * 0.51), s * 0.075, s * 0.075)
    p.setBrush(QColor("#be1e45"))  # status light
    p.drawEllipse(QPointF(s * 0.24, s * 0.42), s * 0.04, s * 0.04)
    p.setPen(_pen(QColor(255, 255, 255, 170), max(1.5, s * 0.035)))  # cable / trigger line under the camera
    p.setBrush(Qt.NoBrush)
    path = QPainterPath(QPointF(s * 0.26, s * 0.7))
    path.cubicTo(QPointF(s * 0.26, s * 0.84), QPointF(s * 0.44, s * 0.84), QPointF(s * 0.5, s * 0.82))
    p.drawPath(path)
    p.end()
    return px


def app_icon() -> QIcon:
    icon_ = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon_.addPixmap(app_pixmap(size))
    return icon_


def set_windows_app_id(app_id: str = "crimson.camsimulator") -> None:
    """Windows: own taskbar entry and icon instead of python.exe's. No-op elsewhere."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        pass
