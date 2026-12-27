"""GigE Vision stream channel (GVSP) of the simulated camera.

While acquisition runs, pulls frames from the simulator (same continuous / software / Line0 trigger logic as the
TCP front end), fits them to the camera's fixed Width x Height and sends each as leader, payload packets and trailer
to the address the client wrote in stream channel 0 (SCDA:SCP0), packet size from SCPS.
"""
from __future__ import annotations

import logging
import socket
import struct
import threading
import time

import cv2
import numpy as np

from camera_simulator.gige import genicam

log = logging.getLogger(__name__)

FMT_LEADER, FMT_TRAILER, FMT_PAYLOAD = 1, 2, 3
PAYLOAD_IMAGE = 0x0001
IP_UDP_GVSP_HEADERS = 20 + 8 + 8


def fit(rgb: np.ndarray, width: int, height: int) -> np.ndarray:
    """Letterbox ``rgb`` into width x height (keeps aspect, black bars), no copy when it already fits."""
    h, w = rgb.shape[:2]
    if (w, h) == (width, height):
        return rgb
    scale = min(width / w, height / h)
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    out = np.zeros((height, width, 3), np.uint8)
    x, y = (width - nw) // 2, (height - nh) // 2
    out[y:y + nh, x:x + nw] = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
    return out


class Streamer:
    def __init__(self, device, camera):
        self.device, self.camera = device, camera
        self.block_id = 0
        self.sent = 0
        self._run = False
        self._thread = None
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8 * 1024 * 1024)
        self._sock.bind(("0.0.0.0", 0))
        device.set_source_port(self._sock.getsockname()[1])
        device.on_test_packet = self.send_test_packet

    def send_test_packet(self) -> None:
        """GigE Vision test packet: one datagram of exactly the stream packet size (IP + UDP headers included)."""
        ip, port, packet_size, _ = self.device.stream_dest
        if port and ip != "0.0.0.0":
            size = max(8, (packet_size or 576) - 28)
            self._sock.sendto(struct.pack(">HHI", 0, 0, (4 << 24)) + bytes(size - 8), (ip, port))

    def set_running(self, on: bool) -> None:
        if on and not self._run:
            self._run = True
            self._thread = threading.Thread(target=self._loop, name="gvsp", daemon=True)
            self._thread.start()
        elif not on:
            self._run = False

    def _loop(self) -> None:
        while self._run:
            got = self.camera.grab_frame(0.2)
            if got is None or not self._run:
                continue
            try:
                self.send(got[1])
            except OSError as exc:
                log.warning("GVSP send failed: %s", exc)

    def send(self, rgb: np.ndarray) -> None:
        dev = self.device
        ip, port, packet_size, delay = dev.stream_dest
        if not port or ip == "0.0.0.0":
            return  # client has not configured the stream channel yet
        width, height, pix = dev.width, dev.height, dev.pixel_format
        img = fit(rgb, width, height)
        if pix == genicam.PIXEL_MONO8:
            img = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        data = np.ascontiguousarray(img).tobytes()
        self.block_id = (self.block_id % 0xFFFF) + 1
        bid, dest = self.block_id, (ip, port)
        chunk = max(64, (packet_size or 1500) - IP_UDP_GVSP_HEADERS)
        ts = time.monotonic_ns()

        def head(fmt: int, pid: int) -> bytes:
            return struct.pack(">HHI", 0, bid, (fmt << 24) | (pid & 0xFFFFFF))

        send = self._sock.sendto
        send(head(FMT_LEADER, 0) + struct.pack(">HHIIIIIIIHH", 0, PAYLOAD_IMAGE, ts >> 32, ts & 0xFFFFFFFF,
                                                pix, width, height, 0, 0, 0, 0), dest)
        pid = 1
        pause = delay / 1e9 if delay else 0.0  # SCPD is in timestamp ticks (ns here)
        for off in range(0, len(data), chunk):
            send(head(FMT_PAYLOAD, pid) + data[off:off + chunk], dest)
            pid += 1
            if pause:
                time.sleep(pause)
            elif pid % 256 == 0:
                time.sleep(0)  # let the receiver drain its socket buffer
        send(head(FMT_TRAILER, pid) + struct.pack(">HHI", 0, PAYLOAD_IMAGE, height), dest)
        self.sent += 1
        log.debug("GVSP block %d sent to %s:%d (%d packets of %d bytes)", bid, ip, port, pid + 1, chunk)
