# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

## [Unreleased]

- pip package `ct-virtual-camera`; commands `camsim`, `camsim-headless`, `camsim-trigger`; PyPI publish workflow.
- Name: Crimson Cam Simulator, with an app icon (window, taskbar, trigger bar).
- Vendor profiles (`vendors/`): TCP error codes and enum values per SDK; `hikrobot` (default, unchanged
  behaviour) and `genicam`; `--vendor`, Advanced → SDK style, profile key `vendor`. Enum features accept symbols.

## [1.0.0] - 2026-12-26

First public release.

- GigE Vision camera: GVCP discovery and control, GenICam XML, GVSP streaming (RGB8, Mono8), control privilege,
  heartbeat, packet-size negotiation with test packet.
- Sources: image folder (loop / random / once), video file, webcam, RTSP / HTTP stream; test pattern fallback.
- Continuous, software trigger and Line0 hardware trigger; line outputs; User Sets with power-up set.
- PyQt5 window with profiles, trigger bar (always on top), per-image send, auto trigger; headless GigE runner.
- `camsim-trigger` command and `pulse()` for external triggers; localhost TCP protocol and `SimClient`.
- Windows launchers, including the same-PC GigE filter-driver helper.
