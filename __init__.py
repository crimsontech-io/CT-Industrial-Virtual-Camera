"""Crimson Cam Simulator: a software GigE Vision area-scan camera for testing machine-vision apps without hardware.

Serves an image folder, a video file, a webcam or a stream as a camera:

* GigE Vision (GVCP / GVSP / GenICam) on the network, so GigE Vision clients and SDKs such as the Hikrobot MVS
  SDK find, configure and stream from it with no change to the app (:mod:`.gige`);
* a small localhost TCP protocol for app-side adapters and test code (:mod:`.protocol`, :mod:`.client`).

* :mod:`.server`   - the simulated camera (no Qt): sources, trigger modes, features, line outputs, User Sets.
* :mod:`.vendors`  - SDK styles of the TCP protocol (error codes, enum values).
* :mod:`.window`   - the PyQt5 window.  * :mod:`.profiles` - saved settings.

Run ``python -m camera_simulator`` (window) or ``python -m camera_simulator.gige`` (headless GigE camera).
"""
__version__ = "1.0.0"
