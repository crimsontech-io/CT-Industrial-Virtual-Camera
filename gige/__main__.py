"""Headless GigE Vision simulator: python -m camera_simulator.gige [--folder DIR] [--ip IP] [--width W --height H]."""
import argparse
import logging
import sys
import time

from camera_simulator.gige import GVCP_PORT, start_gige
from camera_simulator.server import ORDERS, SimulatorServer


def main() -> int:
    ap = argparse.ArgumentParser(prog="camera_simulator.gige", description=__doc__)
    ap.add_argument("--folder", "--source", dest="folder", default=None,
                    help="image folder, video file, webcam index (0) or stream URL (detected)")
    ap.add_argument("--order", choices=ORDERS, default="loop")
    ap.add_argument("--fps", type=float, default=5.0)
    ap.add_argument("--name", default="SimGigE")
    ap.add_argument("--ip", default=None, help="IP the camera reports (default: this PC's main IPv4)")
    ap.add_argument("--width", type=int, default=0)
    ap.add_argument("--height", type=int, default=0)
    ap.add_argument("--debug", action="store_true", help="log every GVCP request")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(asctime)s %(name)s %(message)s")

    def on_event(kind, data):
        if kind != "frame":
            print(kind, {k: v for k, v in data.items() if k != "image"}, flush=True)

    server = SimulatorServer(args.folder, order=args.order, fps=args.fps, name=args.name, serial="0001",
                             on_event=on_event)
    try:
        device, _ = start_gige(server, args.ip, args.width, args.height)
    except OSError as exc:
        print(f"Cannot open UDP {GVCP_PORT}: {exc} (MVS client or another simulator running?)")
        return 1
    print(f"GigE camera {device.model} at {device.ip}, {device.width}x{device.height}. Ctrl+C to stop.", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        device.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
