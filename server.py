"""The simulated camera: serves frames like a GigE Vision / USB3 Vision area-scan camera.

Behaves like a GenICam area-scan camera driven through a camera SDK:

* **Continuous** (``TriggerMode`` 0): a frame every ``1 / AcquisitionFrameRate`` s while grabbing.
* **Software trigger** (``TriggerMode`` 1, ``TriggerSource`` 7): one frame per ``TriggerSoftware``.
* **Hardware trigger** (``TriggerMode`` 1, ``TriggerSource`` 0 = Line0): one frame per
  :meth:`SimulatorServer.hardware_trigger`: the window's button / Space key / auto timer, or a
  ``line0`` request from any program (``python -m camera_simulator.trigger``, ``trigger.bat``).
  A trigger may name the image to send (:meth:`SimulatorServer.queue_image`); otherwise the
  folder's next image goes out.
* **Line outputs**: ``LineTriggerSoftware`` pulses the selected line (the app's reject signal);
  reported as a ``line`` event.
* One client at a time owns the camera (``open``); a second gets the vendor's "access denied" code.
* Error codes and enumeration integers on the TCP protocol follow the chosen vendor profile
  (:mod:`camera_simulator.vendors`; default Hikrobot MVS). Inside, values are canonical.

No Qt here: the window (:mod:`camera_simulator.window`) and the tests drive it directly.
Events go to ``on_event(kind, data)`` from server threads.
"""
from __future__ import annotations

import logging
import os
import random
import socket
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from camera_simulator import vendors
from camera_simulator.protocol import DEFAULT_PORT, HOST, recv_msg, send_msg

log = logging.getLogger(__name__)

EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff")
VIDEO_EXTENSIONS = (".mp4", ".avi", ".mov", ".mkv", ".wmv", ".m4v", ".mpg", ".mpeg", ".webm")
ORDERS = ("loop", "random", "once")
KINDS = ("folder", "video", "webcam", "stream")
STREAM_PREFIXES = ("rtsp://", "rtsps://", "http://", "https://", "udp://", "tcp://", "rtmp://")


def detect_kind(target: Optional[str]) -> str:
    """Source type from its text: webcam index, stream URL, video file, else image folder."""
    t = (target or "").strip()
    if t.isdigit():
        return "webcam"
    if t.lower().startswith(STREAM_PREFIXES):
        return "stream"
    if Path(t).suffix.lower() in VIDEO_EXTENSIONS:
        return "video"
    return "folder"

SOFTWARE = vendors.ENUMS["TriggerSource"]["Software"]  # canonical TriggerSource values
LINE0 = vendors.ENUMS["TriggerSource"]["Line0"]

DEFAULT_FEATURES: Dict[str, Any] = {
    "TriggerMode": 0, "TriggerSource": SOFTWARE, "AcquisitionFrameRate": 5.0,
    "AcquisitionFrameRateEnable": True, "ExposureTime": 5000.0, "ExposureAuto": 0, "Gain": 0.0,
    "LineSelector": 1, "LineMode": 8, "GevSCPSPacketSize": 1500,
    "TriggerActivation": 0, "GainAuto": 0, "UserSetSelector": 1, "UserSetDefault": 0,
}

# Camera memory, as on a GenICam camera: UserSetSave stores these features in the selected set, UserSetLoad
# restores them, and the set named by UserSetDefault is loaded at power-up (simulator start).
USER_SETS = ("Default", "UserSet1", "UserSet2", "UserSet3")  # UserSetSelector / UserSetDefault values 0..3
USER_SET_FEATURES = ("TriggerMode", "TriggerSource", "TriggerActivation", "AcquisitionFrameRate",
                     "AcquisitionFrameRateEnable", "ExposureTime", "ExposureAuto", "Gain", "GainAuto",
                     "LineSelector", "LineMode")


class CaptureFeed:
    """A video file, webcam or stream through ``cv2.VideoCapture``.

    * video: each frame the camera sends is the file's next frame (loop / once = hold last / random frame).
    * webcam, stream: live; a reader thread keeps only the newest frame, so a trigger gets "now", not a
      buffered old frame. A stream that drops is reopened every 2 s.
    """

    def __init__(self, kind: str, target: str):
        self.kind, self.target = kind, target
        self.error = ""
        self.size: Optional[Tuple[int, int]] = None
        self.fps = 0.0
        self.count = 0
        self.position = 0
        self._latest: Optional[np.ndarray] = None
        self._latest_no = 0
        self._lock = threading.Lock()
        self._run = True
        self._last: Optional[np.ndarray] = None
        self._cap: Optional["cv2.VideoCapture"] = None
        if kind == "video":
            self._cap = self._open()
        else:  # opening a webcam / stream can take seconds: never on the caller's (GUI) thread
            self.error = f"opening {kind} {target}"
            threading.Thread(target=self._reader, name=f"sim-{kind}", daemon=True).start()

    def _open(self) -> Optional["cv2.VideoCapture"]:
        if self.kind == "webcam":
            idx = int(self.target)
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(idx)
            if not cap.isOpened():
                cap = cv2.VideoCapture(idx)
        elif self.kind == "stream":
            try:
                cap = cv2.VideoCapture(self.target, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                                                                     cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
            except (TypeError, AttributeError, cv2.error):  # OpenCV older than 4.5.2: no timeouts
                cap = cv2.VideoCapture(self.target)
        else:
            cap = cv2.VideoCapture(self.target)
        if not cap.isOpened():
            self.error = f"cannot open {self.kind} {self.target}"
            cap.release()
            return None
        self.error = ""
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.size = (w, h) if w > 0 and h > 0 else self.size
        self.fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self.count = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)) if self.kind == "video" else 0
        return cap

    @property
    def description(self) -> str:
        if self.error:
            return self.error
        size = f"{self.size[0]}x{self.size[1]}" if self.size else "?"
        extra = f", {self.count} frames" if self.count else ""
        rate = f" @ {self.fps:g} fps" if self.fps > 0 else ""
        return f"{self.kind} {self.target}: {size}{rate}{extra}"

    def _reader(self) -> None:
        first = True
        while self._run:
            cap = self._cap
            if cap is None:
                if not first:
                    time.sleep(2.0)
                first = False
                if self._run:
                    cap = self._open()
                    if not self._run and cap is not None:
                        cap.release()  # closed while opening
                        return
                    self._cap = cap
                continue
            ok, bgr = cap.read()
            if not ok or bgr is None:
                if self.kind == "stream":
                    cap.release()
                    self._cap = None
                    self.error = f"stream {self.target} dropped, reconnecting"
                else:
                    time.sleep(0.05)
                continue
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            with self._lock:
                self._latest, self._latest_no = rgb, self._latest_no + 1
                self.size = (rgb.shape[1], rgb.shape[0])

    def read(self, order: str) -> Optional[Tuple[str, np.ndarray]]:
        if self.kind != "video":
            with self._lock:
                if self._latest is None:
                    return None
                return f"{self.kind} {self.target} #{self._latest_no}", self._latest
        cap = self._cap
        if cap is None:
            return None
        if order == "random" and self.count > 1:
            cap.set(cv2.CAP_PROP_POS_FRAMES, random.randrange(self.count))
        ok, bgr = cap.read()
        if not ok or bgr is None:
            if order == "once" and self._last is not None:
                return f"{Path(self.target).name} #{self.position} (end)", self._last
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)  # loop
            ok, bgr = cap.read()
            if not ok or bgr is None:
                self.error = f"cannot read video {self.target}"
                return None
        self.position = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
        self._last = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        self.size = (self._last.shape[1], self._last.shape[0])
        return f"{Path(self.target).name} #{self.position}", self._last

    def close(self) -> None:
        self._run = False
        cap, self._cap = self._cap, None
        if cap is not None:
            cap.release()


def list_webcams(max_index: int = 6) -> List[Tuple[int, str]]:
    """``(index, "WxH")`` of webcams that open (slow: tries each index)."""
    found = []
    for i in range(max_index):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(i)
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                found.append((i, f"{frame.shape[1]}x{frame.shape[0]}"))
        cap.release()
    return found


class FrameSource:
    """Where frames come from: an image folder (sorted loop / once, or random), a video file, a webcam or a
    stream URL (:class:`CaptureFeed`). A test pattern when there is nothing to show."""

    def __init__(self, folder: Optional[str] = None, order: str = "loop", kind: Optional[str] = None):
        self.folder: Optional[Path] = None
        self.kind, self.target = "folder", ""
        self.feed: Optional[CaptureFeed] = None
        self.order = "loop"
        self.images: List[Path] = []
        self.index = 0
        self._mtime: Optional[float] = None
        self.queued: List[Path] = []  # images to send next, before the source's own order
        self.set(folder, order, kind)

    def set(self, folder: Optional[str], order: str = "loop", kind: Optional[str] = None) -> None:
        """``folder`` is the source text: folder, video path, webcam index or stream URL (``kind`` or detected)."""
        target = (folder or "").strip().strip('"')
        kind = kind if kind in KINDS else detect_kind(target)
        order = order if order in ORDERS else "loop"
        if (kind, target) != (self.kind, self.target):
            if self.feed is not None:
                self.feed.close()
                self.feed = None
        if kind != "folder" and target:
            if self.feed is None:
                self.feed = CaptureFeed(kind, target)
            self.kind, self.target, self.folder, self.images, self.order = kind, target, None, [], order
            return
        new = Path(target) if target else None
        if new != self.folder or order != self.order:
            self.index, self._mtime = 0, None
        self.kind, self.target = "folder", target
        self.folder, self.order = new, order
        self.rescan()

    @property
    def description(self) -> str:
        if self.feed is not None:
            return self.feed.description
        n = len(self.images)
        return f"{n} image(s) in {self.folder}" if n else "No images: the test pattern is served"

    def frame_size(self) -> Optional[Tuple[int, int]]:
        """Width x height the source will deliver (first image / capture size), if known."""
        if self.feed is not None:
            for _ in range(30):  # a live feed reports its size once the first frame is in
                if self.feed.size or self.feed.error:
                    break
                time.sleep(0.1)
            return self.feed.size
        for path in self.images:
            img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                return img.shape[1], img.shape[0]
        return None

    def close(self) -> None:
        if self.feed is not None:
            self.feed.close()
            self.feed = None

    def rescan(self) -> None:
        if self.folder is None:
            self.images = []
            return
        try:
            mtime = os.path.getmtime(self.folder)
        except OSError:
            self.images, self._mtime = [], None
            return
        if mtime != self._mtime:
            self._mtime = mtime
            self.images = sorted(p for p in self.folder.iterdir() if p.suffix.lower() in EXTENSIONS)
            self.index = min(self.index, len(self.images))

    def _pick(self) -> Optional[Path]:
        if not self.images:
            return None
        if self.order == "random":
            return random.choice(self.images)
        if self.index >= len(self.images):
            if self.order == "once":
                return self.images[-1]
            self.index = 0
        path = self.images[self.index]
        self.index += 1
        return path

    def next(self, frame_no: int) -> Tuple[str, np.ndarray]:
        """``(name, RGB image)`` of the next frame (a queued image first)."""
        while self.queued:
            path = self.queued.pop(0)
            bgr = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR) if path.is_file() else None
            if bgr is not None:
                return path.name, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            log.error("simulator: cannot read queued image %s", path)
        if self.feed is not None:
            got = self.feed.read(self.order)
            if got is not None:
                return got
            return "test pattern", test_pattern(frame_no, None, self.feed.error or f"waiting for {self.kind}")
        self.rescan()
        for _ in range(max(1, len(self.images))):
            path = self._pick()
            if path is None:
                break
            bgr = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
            if bgr is not None:
                return path.name, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            log.error("simulator: cannot read %s", path)
        return "test pattern", test_pattern(frame_no, self.folder)


def test_pattern(frame_no: int, folder: Optional[Path], message: str = "") -> np.ndarray:
    img = np.full((480, 640, 3), 60, np.uint8)
    for x in range(0, 640, 40):
        img[:, x] = 90
    for y in range(0, 480, 40):
        img[y, :] = 90
    lines = ["Crimson Cam Simulator", f"frame {frame_no}",
             "no images in" if folder else (message or "no source chosen"), str(folder or "")[-48:]]
    for i, text in enumerate(lines):
        cv2.putText(img, text, (24, 180 + 40 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return img


class SimulatorServer:
    def __init__(self, folder: Optional[str] = None, *, port: int = DEFAULT_PORT, order: str = "loop",
                 name: str = "Simulator", serial: str = "SIM0001", model: str = "SIM-AREA",
                 fps: float = 5.0, on_event: Optional[Callable[[str, Dict[str, Any]], None]] = None,
                 host: str = HOST, kind: Optional[str] = None, vendor: str = vendors.DEFAULT):
        self.host, self.port = host, port
        self.vendor = vendors.get(vendor)
        self.name, self.serial, self.model = name, serial, model
        self.on_event = on_event or (lambda kind, data: None)
        self.source = FrameSource(folder, order, kind)
        self.features: Dict[str, Any] = dict(DEFAULT_FEATURES, AcquisitionFrameRate=float(fps))
        self.user_sets: Dict[str, Dict[str, Any]] = {}  # "UserSet1".. -> saved features (see USER_SETS)
        self.paused = False
        self.grabbing = False
        self.owner: Optional[socket.socket] = None
        self.owner_addr = ""
        self.frame_no = 0
        self.triggers = 0
        self.pulses = 0
        self._pending = 0
        self._next_due = 0.0
        self._cond = threading.Condition()
        self._listener: Optional[socket.socket] = None
        self._running = False

    # -- lifecycle --------------------------------------------------------
    def start(self) -> "SimulatorServer":
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind((self.host, self.port))  # no SO_REUSEADDR: two simulators must not share a port
        sock.listen(4)
        self.port = sock.getsockname()[1]
        self._listener, self._running = sock, True
        threading.Thread(target=self._accept_loop, name="sim-accept", daemon=True).start()
        self._event("server", {"listening": f"{self.host}:{self.port}"})
        return self

    def stop(self) -> None:
        self._running = False
        if self._listener:
            try:
                self._listener.close()
            except OSError:
                pass
        with self._cond:
            owner, self.owner = self.owner, None
            self._cond.notify_all()
        if owner:
            try:
                owner.close()
            except OSError:
                pass
        self.source.close()

    def _accept_loop(self) -> None:
        while self._running:
            try:
                conn, addr = self._listener.accept()
            except OSError:
                return
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self._serve, args=(conn, f"{addr[0]}:{addr[1]}"),
                             name="sim-client", daemon=True).start()

    # -- controls (window / tests) ---------------------------------------
    @property
    def mode(self) -> str:
        if not self.features.get("TriggerMode"):
            return f"Continuous @ {float(self.features['AcquisitionFrameRate']):g} fps"
        return "Trigger: " + ("Software" if self.features.get("TriggerSource") == SOFTWARE else "Line0 (hardware)")

    def set_source(self, folder: Optional[str], order: str = "loop", kind: Optional[str] = None) -> None:
        """Folder, video file, webcam index or stream URL (``kind`` or detected from the text)."""
        with self._cond:
            self.source.set(folder, order, kind)
        src = self.source
        self._event("source", {"folder": str(folder or ""), "order": order, "images": len(src.images),
                               "kind": src.kind, "description": src.description})

    def set_paused(self, paused: bool) -> None:
        with self._cond:
            self.paused = paused
            self._cond.notify_all()
        self._event("paused", {"paused": paused})

    def set_fps(self, fps: float) -> None:
        self._set_feature("AcquisitionFrameRate", float(fps), by="simulator")

    def queue_image(self, path: str) -> bool:
        """Send this image with the next frame (then the folder order continues)."""
        p = Path(path)
        if p.suffix.lower() not in EXTENSIONS or not p.is_file():
            self._event("queued", {"image": str(path), "ok": False})
            return False
        with self._cond:
            self.source.queued.append(p)
        self._event("queued", {"image": p.name, "ok": True})
        return True

    def hardware_trigger(self, image: Optional[str] = None) -> bool:
        """A pulse on Line0 (photo sensor), optionally with the image to send. Counts only in hardware
        trigger mode, as on the camera (then the image is not queued either)."""
        if image and self._line0_armed():
            if not self.queue_image(image):
                return False
        with self._cond:
            ok = self.grabbing and bool(self.features.get("TriggerMode")) and self.features.get("TriggerSource") == LINE0
            if ok:
                self._pending += 1
                self.triggers += 1
                self._cond.notify_all()
        self._event("trigger", {"source": "Line0", "accepted": ok, "mode": self.mode})
        return ok

    def _line0_armed(self) -> bool:
        return bool(self.features.get("TriggerMode")) and self.features.get("TriggerSource") == LINE0

    # -- protocol ---------------------------------------------------------
    def _serve(self, conn: socket.socket, addr: str) -> None:
        try:
            while self._running:
                req, _ = recv_msg(conn)
                reply, payload = self._handle(conn, addr, req)
                send_msg(conn, reply, payload)
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            released = False
            with self._cond:
                if self.owner is conn:
                    self.owner, self.grabbing, released = None, False, True
                    self._cond.notify_all()
            if released:
                self._event("client", {"connected": False, "addr": addr})
            try:
                conn.close()
            except OSError:
                pass

    def _handle(self, conn: socket.socket, addr: str, req: Dict[str, Any]) -> Tuple[Dict[str, Any], bytes]:
        cmd = req.get("cmd")
        if cmd == "line0":  # external sensor / PLC / script: no camera ownership needed
            accepted = self.hardware_trigger(req.get("image") or None)
            return {"ok": True, "accepted": accepted, "mode": self.mode, "grabbing": self.grabbing}, b""
        if cmd == "info":
            return {"ok": True, "name": self.name, "serial": self.serial, "model": self.model,
                    "busy": self.owner is not None, "vendor": self.vendor.key}, b""
        if cmd == "open":
            with self._cond:
                if self.owner is not None and self.owner is not conn:
                    return self._fail("access_denied"), b""
                self.owner, self.owner_addr = conn, addr
            self._event("client", {"connected": True, "addr": addr})
            return {"ok": True}, b""
        if self.owner is not conn:
            return self._fail("handle"), b""
        if cmd == "close":
            with self._cond:
                self.owner, self.grabbing = None, False
                self._cond.notify_all()
            self._event("client", {"connected": False, "addr": addr})
            return {"ok": True}, b""
        if cmd in ("start", "stop"):
            with self._cond:
                self.grabbing = cmd == "start"
                self._pending, self._next_due = 0, time.monotonic()
                self._cond.notify_all()
            self._event("grabbing", {"grabbing": self.grabbing})
            return {"ok": True}, b""
        if cmd == "set":
            name = str(req.get("name"))
            try:
                value = self.vendor.to_canonical(name, req.get("value"))
            except (KeyError, TypeError, ValueError):
                return self._fail("property"), b""
            self._set_feature(name, value, by="app")
            return {"ok": True}, b""
        if cmd == "get":
            name = str(req.get("name"))
            if name not in self.features:
                return self._fail("property"), b""
            value = self.features[name]
            reply = {"ok": True, "value": self.vendor.from_canonical(name, value)}
            symbol = self.vendor.symbol(name, value)
            if symbol:
                reply["symbol"] = symbol
            return reply, b""
        if cmd == "command":
            return self._command(str(req.get("name"))), b""
        if cmd == "grab":
            return self._grab(float(req.get("timeout_ms", 1000)) / 1000.0)
        return self._fail("support"), b""

    def _fail(self, error: str) -> Dict[str, Any]:
        return {"ok": False, "code": self.vendor.error(error)}

    def set_vendor(self, key: str) -> None:
        """Switches the TCP protocol's error codes / enumeration values (takes effect on the next request)."""
        self.vendor = vendors.get(key)
        self._event("vendor", {"vendor": key, "label": self.vendor.label})

    # -- public API (used by the GigE Vision front end) -------------------
    def set_feature(self, name: str, value: Any, by: str = "app") -> None:
        self._set_feature(name, value, by)

    # -- camera memory (User Sets) ------------------------------------------
    def factory_features(self) -> Dict[str, Any]:
        return {k: DEFAULT_FEATURES[k] for k in USER_SET_FEATURES if k in DEFAULT_FEATURES}

    def user_set_save(self, index: Optional[int] = None) -> bool:
        index = int(self.features.get("UserSetSelector", 1) if index is None else index)
        if not 1 <= index < len(USER_SETS):
            return False  # "Default" is read-only (factory settings)
        name = USER_SETS[index]
        with self._cond:
            self.user_sets[name] = {k: self.features[k] for k in USER_SET_FEATURES if k in self.features}
        self._event("user_set", {"action": "saved", "set": name, "user_sets": dict(self.user_sets),
                                 "default": int(self.features.get("UserSetDefault", 0))})
        return True

    def user_set_load(self, index: Optional[int] = None, by: str = "app") -> bool:
        index = int(self.features.get("UserSetSelector", 1) if index is None else index)
        if not 0 <= index < len(USER_SETS):
            return False
        name = USER_SETS[index]
        values = self.factory_features() if index == 0 else self.user_sets.get(name)
        if values is None:
            self._event("user_set", {"action": "empty", "set": name})
            return False
        for key, value in values.items():
            self._set_feature(key, value, by=by)
        self._event("user_set", {"action": "loaded", "set": name})
        return True

    def set_user_sets(self, sets: Dict[str, Dict[str, Any]], default: int = 0, power_up: bool = True) -> None:
        """Restore the camera memory (from a profile); with ``power_up`` also load the power-up set, as a camera
        does at start."""
        self.user_sets = {k: dict(v) for k, v in (sets or {}).items() if k in USER_SETS[1:]}
        default = int(default) if 0 <= int(default) < len(USER_SETS) else 0
        self.features["UserSetDefault"] = default
        if default and power_up:
            self.user_set_load(default, by="power-up")

    def command(self, name: str) -> bool:
        return bool(self._command(name).get("ok"))

    def set_grabbing(self, on: bool) -> None:
        with self._cond:
            if self.grabbing == on:
                return
            self.grabbing = on
            self._pending, self._next_due = 0, time.monotonic()
            self._cond.notify_all()
        self._event("grabbing", {"grabbing": on})

    def grab_frame(self, timeout: float):
        """(header, rgb ndarray) of the next frame, or None on timeout."""
        head, raw = self._grab(timeout)
        if not head.get("ok"):
            return None
        return head, np.frombuffer(raw, np.uint8).reshape(head["h"], head["w"], 3)

    def _set_feature(self, name: str, value: Any, by: str) -> None:
        with self._cond:
            old = self.features.get(name)
            self.features[name] = value
            if name in ("TriggerMode", "TriggerSource") and old != value:
                self._pending = 0
            if name == "AcquisitionFrameRate":
                self._next_due = time.monotonic()
            self._cond.notify_all()
        if old != value:
            self._event("feature", {"name": name, "value": value, "by": by, "mode": self.mode})

    def _command(self, name: str) -> Dict[str, Any]:
        if name in ("UserSetSave", "UserSetLoad"):
            ok = self.user_set_save() if name == "UserSetSave" else self.user_set_load()
            return {"ok": True} if ok else self._fail("property")
        if name == "TriggerSoftware":
            with self._cond:
                ok = bool(self.features.get("TriggerMode")) and self.features.get("TriggerSource") == SOFTWARE
                if ok:
                    self._pending += 1
                    self.triggers += 1
                    self._cond.notify_all()
            self._event("trigger", {"source": "Software", "accepted": ok, "mode": self.mode})
            return {"ok": True}  # the camera accepts the command; it only grabs in software trigger mode
        if name == "LineTriggerSoftware":
            line = self.features.get("LineSelector")
            self.pulses += 1
            self._event("line", {"line": line, "pulses": self.pulses})
            return {"ok": True}
        return self._fail("support")

    def _ready(self, now: float) -> bool:
        if self.paused or not self.grabbing:
            return False
        if not self.features.get("TriggerMode"):
            return now >= self._next_due
        return self._pending > 0

    def _grab(self, timeout: float) -> Tuple[Dict[str, Any], bytes]:
        deadline = time.monotonic() + max(0.0, timeout)
        with self._cond:
            while True:
                now = time.monotonic()
                if self._ready(now):
                    break
                left = deadline - now
                if left <= 0:
                    return self._fail("no_data"), b""
                if self.grabbing and not self.paused and not self.features.get("TriggerMode"):
                    left = min(left, max(0.0, self._next_due - now))
                self._cond.wait(left)
            if not self.features.get("TriggerMode"):
                fps = max(0.01, float(self.features.get("AcquisitionFrameRate") or 1.0))
                self._next_due = max(self._next_due + 1.0 / fps, time.monotonic())
            else:
                self._pending -= 1
            self.frame_no += 1
            frame_no = self.frame_no
            name, rgb = self.source.next(frame_no)
        rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
        h, w = rgb.shape[:2]
        self._event("frame", {"n": frame_no, "name": name, "w": w, "h": h, "image": rgb})
        return {"ok": True, "w": w, "h": h, "n": frame_no, "name": name, "pixel": "RGB8"}, rgb.tobytes()

    def _event(self, kind: str, data: Dict[str, Any]) -> None:
        try:
            self.on_event(kind, data)
        except Exception:
            log.exception("simulator event handler failed")
