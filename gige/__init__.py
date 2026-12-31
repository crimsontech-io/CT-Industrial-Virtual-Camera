"""GigE Vision front end of the camera simulator.

Makes the simulated camera a real GigE Vision device on the network: GigE Vision clients and SDKs
(for example the Hikrobot MVS SDK and apps built on it) discover, open, configure and stream from it with no
change to the app. GVCP control is :mod:`.gvcp`, the GenICam XML :mod:`.genicam`, GVSP streaming :mod:`.gvsp`.

    python -m camera_simulator --gige [--ip 192.168.1.50] [--width 1280 --height 960]
    python -m camera_simulator.gige ...   (same, no window)
"""
from __future__ import annotations

import socket
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np

from camera_simulator.gige.gvcp import GVCP_PORT, GigEDevice
from camera_simulator.gige.gvsp import Streamer

__all__ = ["GVCP_PORT", "GigEDevice", "Streamer", "host_ip", "first_image_size", "start_gige"]


def host_ip() -> str:
    """IPv4 address of the interface that carries the default route (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def first_image_size(images) -> Optional[Tuple[int, int]]:
    for path in images:
        img = cv2.imdecode(np.fromfile(str(Path(path)), np.uint8), cv2.IMREAD_COLOR)
        if img is not None:
            return img.shape[1], img.shape[0]
    return None


def start_gige(server, ip: Optional[str] = None, width: int = 0, height: int = 0) -> Tuple[GigEDevice, Streamer]:
    """Serve ``server`` (a :class:`camera_simulator.server.SimulatorServer`) as a GigE Vision camera.

    Width x Height is fixed for the session (GigE cameras do not change size per frame): the given size, else the
    first image / video / webcam size, else 640x480. Other images are letterboxed to it.
    """
    if not (width and height):
        width, height = server.source.frame_size() or (640, 480)
    device = GigEDevice(server, ip or host_ip(), model="SIM-GEV", vendor="Open Camera Simulator",
                        serial=f"GEV{server.serial}"[:15], user_name=server.name[:15],
                        find_ip=None if ip else host_ip,
                        on_event=lambda kind, data: server.on_event(kind, data))
    device.set_format(width, height)
    streamer = Streamer(device, server)
    device.on_acquisition = streamer.set_running
    device.start()
    return device, streamer
