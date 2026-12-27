"""Python client for the simulator's localhost TCP front end (``docs/PROTOCOL.md``).

    from camera_simulator.client import SimClient
    with SimClient(5599) as cam:
        cam.open()
        cam.set("TriggerMode", 1); cam.set("TriggerSource", 7)
        cam.start()
        cam.command("TriggerSoftware")
        frame = cam.grab(1000)          # (h, w, 3) uint8 RGB, or None on timeout

Use it from test code, or as the model for an adapter that makes the simulator look like your camera SDK.
"""
from __future__ import annotations

import socket
import threading
from typing import Any, Dict, Optional, Tuple

import numpy as np

from camera_simulator.protocol import DEFAULT_PORT, HOST, recv_msg, send_msg


class SimError(RuntimeError):
    def __init__(self, cmd: str, code: int):
        super().__init__(f"{cmd} failed (0x{code:08X})")
        self.code = code


class SimClient:
    def __init__(self, port: int = DEFAULT_PORT, host: str = HOST, timeout: float = 5.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self._lock = threading.Lock()
        self.last_header: Dict[str, Any] = {}

    def request(self, cmd: str, **fields) -> Tuple[Dict[str, Any], bytes]:
        """Raw request: returns (reply header, payload); never raises on ``ok: false``."""
        with self._lock:
            send_msg(self.sock, {"cmd": cmd, **fields})
            return recv_msg(self.sock)

    def _call(self, cmd: str, **fields) -> Dict[str, Any]:
        head, _ = self.request(cmd, **fields)
        if not head.get("ok"):
            raise SimError(cmd, int(head.get("code", 0)))
        return head

    def info(self) -> Dict[str, Any]:
        return self._call("info")

    def open(self) -> None:
        self._call("open")

    def close(self) -> None:
        try:
            self._call("close")
        except (SimError, OSError):
            pass

    def start(self) -> None:
        self._call("start")

    def stop(self) -> None:
        self._call("stop")

    def set(self, name: str, value: Any) -> None:
        self._call("set", name=name, value=value)

    def get(self, name: str) -> Any:
        return self._call("get", name=name)["value"]

    def command(self, name: str) -> None:
        self._call("command", name=name)

    def line0(self, image: Optional[str] = None) -> bool:
        """Hardware trigger pulse (no ownership needed); True if the camera took it."""
        return bool(self._call("line0", image=image or "").get("accepted"))

    def grab(self, timeout_ms: int = 1000) -> Optional[np.ndarray]:
        head, raw = self.request("grab", timeout_ms=int(timeout_ms))
        if not head.get("ok"):
            return None
        self.last_header = head
        return np.frombuffer(raw, np.uint8).reshape(head["h"], head["w"], 3)

    def disconnect(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self) -> "SimClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
        self.disconnect()
