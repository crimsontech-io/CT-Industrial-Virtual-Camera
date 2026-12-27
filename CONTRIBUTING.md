# Contributing

Thanks for helping. Bug reports, compatibility reports ("works / fails with client X"), new vendor profiles and
pull requests are all welcome. This guide covers setup, how the code is laid out, the common kinds of change,
and what a pull request needs.

## Ways to help

| You have | Do this |
| :--- | :--- |
| A client or SDK it fails with | Open an issue with the **compatibility report** template and a `--debug` log |
| A client it works with | Open a compatibility report too; it moves the client to "tested" in the README |
| An SDK whose adapter needs other error codes or enum values | Add a vendor profile (one file, see below) |
| A missing camera feature or source type | Open an issue first if it is large, then a pull request |
| A typo or unclear doc | Send a pull request straight away |

## Setup

```bash
git clone https://github.com/crimsontech-io/CT-Industrial-Virtual-Camera.git
cd CT-Industrial-Virtual-Camera
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -e .[test] ruff
pytest                               # headless; no camera, SDK or network setup needed
ruff check .
```

Run the window from the checkout with `python launch.py` (or `run_simulator.bat` on Windows). Add `--debug` to
the headless GigE runner (`python launch.py gige --debug`) to log every GVCP request.

Tests run Qt offscreen (`tests/conftest.py` sets `QT_QPA_PLATFORM=offscreen`).

## How the code is laid out

```
server.py        the camera: sources, trigger logic, features, User Sets, TCP front end. No Qt.
vendors/         SDK styles of the TCP protocol: error codes and enum values. One file per vendor.
gige/            GigE Vision front end: gvcp.py (control), gvsp.py (stream), genicam.py (XML + registers).
protocol.py      TCP wire format.            client.py   Python client (SimClient).
profiles.py      saved settings (JSON).      trigger.py  external Line0 pulses.
window.py        PyQt5 window; widgets.py, theme.py, icons.py are its parts.
launch.py        runs from a checkout under any folder name (used by the .bat files).
```

Rules that keep it that way:

- `server.py`, `vendors/` and `gige/` never import Qt, so headless mode and the tests run anywhere.
- Inside the simulator every value is **canonical** (`vendors.ENUMS`, SFNC feature names). Vendor-specific
  numbers exist only at the TCP edge, in `SimulatorServer._handle`, through the vendor profile.
- The GenICam XML takes its enum values from `vendors.ENUMS`, so GigE and TCP never disagree.
- The window talks to the camera only through `SimulatorServer` methods and its `on_event` callback.

## Common changes

### Add a vendor profile

1. Copy `vendors/_template.py` to `vendors/<key>.py` (lowercase, no leading underscore).
2. Fill in `key`, `label`, `sdk`, and an error code for every name in `vendors.ERRORS`.
3. In `enums`, list only the features whose integer values differ from `vendors.ENUMS`, with every entry of
   such a feature.
4. Add a test in `tests/test_server.py` that sets a value with your SDK's integer and reads it back
   (see `test_vendor_switch_changes_codes_and_enum_values`).
5. Add a row to the Vendors table in `README.md`.

Use only public, documented values (SDK manuals, public headers' constant values). Do not copy SDK headers,
libraries or other vendor files into the repository.

### Add a camera feature

1. Default value in `DEFAULT_FEATURES` (`server.py`); if it is an enumeration, its entries in `vendors.ENUMS`.
2. If apps save it with User Sets, add it to `USER_SET_FEATURES`.
3. For GigE: a register in `genicam.REG` and its node in `genicam.build_xml()`, in the right category.
4. If it changes behaviour (like `TriggerMode`), handle it in `SimulatorServer` and test both front ends.
5. List it in `docs/PROTOCOL.md` and `docs/GIGE.md`.

### Add a source type

Sources live in `server.py`: `detect_kind`, `KINDS`, `FrameSource` and, for anything `cv2.VideoCapture` opens,
`CaptureFeed`. Anything that can block (devices, network) opens on a worker thread, never on the caller's
thread. Then add it to `SOURCE_TYPES` and `PLACEHOLDERS` in `window.py`.

### Change the window

- Every clickable control is at least 44 px high (`theme.TOUCH`).
- Colours, fonts and radii come from `theme.py`; icons are drawn in `icons.py`. No emoji, no image files.
- State is never shown by colour alone: add an icon or a word.
- Attach a screenshot of the changed part to the pull request.

## Code style

- Python 3.8 compatible: `from __future__ import annotations`, `typing.Dict` / `List` in runtime code.
- Line length 120; `ruff check .` must pass.
- Dependencies: standard library, NumPy, OpenCV and PyQt5 only (`test_only_light_dependencies` checks it).
- Short docstrings that say what something is for; comments only where the reason is not obvious.
- No disk or network I/O on the GUI thread.

## Tests

- New behaviour comes with a test. Prefer the public API: `SimClient` for TCP, the GVCP handler for GigE
  (as `tests/test_gige.py` does), `SimulatorServer` methods for the rest.
- Tests must not need a camera, an SDK, a network adapter or a fixed port: use free ports and `tmp_path`.
- `CAMSIM_HOME` points profiles at a temporary folder; never write to the real user profile folder.

## Reporting a client problem

Include the client and its version, the OS, how the simulator was started (command line or profile), what you
expected, what happened, and the log of `python launch.py gige --debug` covering the attempt. On Windows with
Hikrobot MVS on the same PC, first check the filter-driver note in the README.

## Pull requests

Before you open one:

- [ ] `pytest` and `ruff check .` pass
- [ ] new behaviour has a test
- [ ] `CHANGELOG.md` has a line under "Unreleased"
- [ ] user-facing changes are in `README.md` or `docs/`
- [ ] no local paths, credentials, vendor SDK files or private images (screenshots use synthetic images)

Keep one topic per pull request, and describe what changed and how you tested it. CI runs the tests on Windows
and Ubuntu with Python 3.8, 3.10 and 3.12.

By contributing you agree that your work is licensed under the Apache License 2.0 (see `LICENSE`).

## Releases (maintainers)

1. Move the "Unreleased" entries in `CHANGELOG.md` under the new version and date.
2. Set `__version__` in `__init__.py` (SemVer).
3. Tag `vX.Y.Z`, build with `python -m build`, check the wheel installs in a clean venv, publish.
