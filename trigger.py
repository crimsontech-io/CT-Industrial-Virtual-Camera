"""Fire the simulator's Line0 (hardware trigger) from a script, another program or a .bat.

    python -m camera_simulator.trigger [--image PATH] [--count N] [--interval-ms MS] [--port 5599]

Each pulse makes the simulated camera send one frame (the named image, else the folder's next one)
when the app has it in hardware trigger mode (Camera ON does that). Exit code 0 if every pulse was
accepted, 1 if a pulse was ignored (camera not in Line0 mode, not grabbing), 2 if no simulator answers.
"""
from __future__ import annotations

import argparse
import socket
import sys
import time

from camera_simulator.protocol import DEFAULT_PORT, HOST, recv_msg, send_msg


def pulse(port: int = DEFAULT_PORT, image: str = "", host: str = HOST, timeout: float = 2.0) -> dict:
    """One Line0 pulse; returns the simulator's reply (``accepted``, ``mode``, ``grabbing``)."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        send_msg(sock, {"cmd": "line0", "image": image})
        reply, _ = recv_msg(sock)
        return reply


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="camera_simulator.trigger", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", default="", help="image file to send with the pulse (default: folder's next)")
    ap.add_argument("--count", type=int, default=1, help="number of pulses")
    ap.add_argument("--interval-ms", type=int, default=500, help="time between pulses")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args(argv)
    ignored = 0
    for i in range(max(1, args.count)):
        if i:
            time.sleep(args.interval_ms / 1000.0)
        try:
            reply = pulse(args.port, args.image)
        except OSError as exc:
            print(f"No simulator on port {args.port}: {exc}")
            return 2
        ok = reply.get("accepted")
        ignored += not ok
        print(f"pulse {i + 1}: " + ("sent" if ok else f"ignored - camera is in {reply.get('mode')}"
                                     + ("" if reply.get("grabbing") else ", not grabbing (press Camera ON)")))
    return 1 if ignored else 0


if __name__ == "__main__":
    sys.exit(main())
