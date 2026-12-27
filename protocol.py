"""Wire format of the simulator's localhost TCP front end (see ``docs/PROTOCOL.md``).

App-side adapters may keep their own copy of this file; ``client.py`` is a ready-made Python client.

Each message: 4-byte big-endian header length, a JSON header, then ``header["len"]`` raw
payload bytes (a frame: RGB8, row-major, ``w * h * 3`` bytes). Requests carry ``cmd``;
replies carry ``ok`` and, on failure, ``code`` (an MVS SDK error code).
"""
from __future__ import annotations

import json
import os
import socket
import struct
from typing import Dict, List, Tuple

HOST = "127.0.0.1"
DEFAULT_PORT = 5599
VENDOR = "Open Camera Simulator"  # vendor name of a simulated device in the MVS device list


def ports() -> List[int]:
    """Ports to look for simulators on: ``CAMSIM_PORTS`` (e.g. "5599,5600"), else 5599."""
    raw = os.environ.get("CAMSIM_PORTS", "")
    out = [int(p) for p in raw.replace(";", ",").split(",") if p.strip().isdigit()]
    return out or [DEFAULT_PORT]


def send_msg(sock: socket.socket, header: Dict, payload: bytes = b"") -> None:
    head = json.dumps({**header, "len": len(payload)}).encode("utf-8")
    sock.sendall(struct.pack("!I", len(head)) + head + payload)


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray(n)
    view, got = memoryview(buf), 0
    while got < n:
        k = sock.recv_into(view[got:], n - got)
        if k == 0:
            raise ConnectionError("simulator connection closed")
        got += k
    return bytes(buf)


def recv_msg(sock: socket.socket) -> Tuple[Dict, bytes]:
    (n,) = struct.unpack("!I", _recv_exact(sock, 4))
    header = json.loads(_recv_exact(sock, n).decode("utf-8"))
    size = int(header.get("len", 0))
    return header, (_recv_exact(sock, size) if size else b"")
