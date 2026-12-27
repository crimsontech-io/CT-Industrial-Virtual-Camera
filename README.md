<img src="https://raw.githubusercontent.com/crimsontech-io/CT-Industrial-Virtual-Camera/master/docs/icon.png" alt="" width="72" align="left">

# Crimson Cam Simulator

<br clear="left">

A software machine-vision camera. It serves an **image folder, a video file, a webcam or a network stream** as a
**GigE Vision** camera, so you can develop and test vision applications without camera hardware, and without
changing the application.

- **Real GigE Vision device**: GVCP discovery and control (UDP 3956), a GenICam XML description and a GVSP
  image stream. Applications built on a GigE Vision SDK list it next to real cameras. Tested with the Hikrobot
  MVS SDK on Windows (see [Compatibility](#compatibility)).
- **Vendor-neutral camera, pluggable SDK style**: features use GenICam SFNC names and GigE mode follows the
  standard. For TCP adapters, a vendor profile sets the error codes and enum values (Hikrobot MVS and generic
  GenTL included; add one in a single file, see [Vendors](#vendors)).
- **Behaves like an area-scan camera**: continuous acquisition, software trigger, hardware trigger on Line0,
  exposure, gain, frame rate, line outputs (reject pulses) and User Sets (camera memory).
- **Trigger at will**: a button, F8, an always-on-top trigger bar, an auto-trigger timer, or a
  command line / Python call from a test script or PLC simulator. A trigger can name the exact image to send.
- **Profiles**: sources, rates, trigger setup and camera memory are saved and come back at the next start.
- **Status at a glance**: a header says LIVE / CONNECTED / WAITING FOR APP, who is connected (TCP or GigE
  client IP) and whether a trigger will count. Touch-friendly controls (44 px minimum).
- **Headless mode** for CI and servers; a small **localhost TCP protocol** and Python client for test code.

Pure Python: PyQt5, NumPy and OpenCV. Windows and Linux.

![window](https://raw.githubusercontent.com/crimsontech-io/CT-Industrial-Virtual-Camera/master/docs/window.png)

## Install

```bash
pip install ct-virtual-camera                # or from source:
git clone https://github.com/crimsontech-io/CT-Industrial-Virtual-Camera.git
cd CT-Industrial-Virtual-Camera
pip install .                                # or just: pip install -r requirements.txt
```

## Quick start

```bash
camsim --gige --folder ./images                 # window, GigE camera serving ./images
camsim-headless --source ./clip.mp4             # no window (also: --source 0 for webcam 0)
camsim-trigger --image ./images/ng_01.png       # one hardware trigger pulse with that image
```

From a source checkout without installing, use `python launch.py ...` (`python launch.py gige ...`,
`python launch.py trigger ...`). On Windows, double-click `run_simulator.bat`, or `run_gige_simulator.bat` for
GigE mode (it also offers the filter-driver fix below).

Then in your vision application: **find cameras** → `GigE: Simulator SIM-GEV (<this PC's IP>)` → open → start.

> **Windows + Hikrobot MVS on the same PC:** the MVS install binds its *GigE Vision filter driver* to your
> network adapters. Packets the simulator sends to its own PC never pass through the adapter, so the app finds
> and configures the camera but receives **no frames**. Turn the driver off for that adapter (admin), or run
> the simulator on another PC on the same network:
>
> ```powershell
> Disable-NetAdapterBinding -Name "Wi-Fi" -ComponentID HKR_neuGEVFilter   # undo: Enable-NetAdapterBinding ...
> ```
>
> `run_gige_simulator.bat` detects this and offers to do it; `restore_gige_driver.bat` turns it back on.

## Sources

| Type | Option | Behaviour |
| :--- | :--- | :--- |
| Image folder | `--folder DIR` | sorted loop, random, or once (holds the last image); pick any image to send next |
| Video file | `--video FILE` | one video frame per camera frame; loop, random frame, or once |
| Webcam | `--webcam 0` | live, newest frame (the window's **Scan…** lists webcams) |
| Stream | `--stream URL` | `rtsp://…`, `http://…/video` (IP or phone camera); newest frame; reconnects every 2 s |

With no source, a test pattern is served. A GigE camera has one image size: it is taken from the source at start
(or `--width/--height`), and frames of another size are letterboxed. A video plays at the camera's frame rate,
not the file's.

## Triggering

The application chooses the mode, as with a real camera:

| Application sets | Simulator sends |
| :--- | :--- |
| `TriggerMode` Off | a frame every 1 / `AcquisitionFrameRate` s |
| `TriggerMode` On, `TriggerSource` Software + `TriggerSoftware` | one frame per command |
| `TriggerMode` On, `TriggerSource` Line0 | one frame per Line0 pulse; software triggers are ignored |

Line0 pulses come from the **TRIGGER** button, **F8**, the **Trigger bar**, **Auto trigger every N
ms**, double-clicking an image in the list, or another program:

```bash
camsim-trigger                                   # one pulse, next image
camsim-trigger --image ng_missing.png            # one pulse with that image
camsim-trigger --count 20 --interval-ms 300      # 20 pulses, 300 ms apart
```

Exit code: 0 sent, 1 ignored (not in Line0 trigger mode or not grabbing), 2 no simulator running. In Python:
`from camera_simulator.trigger import pulse; pulse(5599, image="a.png")`.

**Trigger bar** (button next to the profile): a slim bar at the top of the screen, always on top. Its TRIGGER
button (or F8) pulses Line0; drag the bar to move it; right-click for more. Green = armed. In trigger mode it grows for a moment on each
frame with a thumbnail of the image sent, and on an ignored pulse or a reject output.

`LineSelector` + `LineTriggerSoftware` (an application's reject output) is logged in the window.

## Profiles and camera memory

The **Profile** row saves everything: source, order, frame rate, auto trigger, trigger bar, device name, port,
GigE on/off and camera memory. The simulator starts with the last profile used (`--profile NAME` to choose;
other options override it for that run) and saves it on exit. Files are in `%APPDATA%\GigECameraSimulator`
(`~/.gige_camera_simulator` on Linux; `CAMSIM_HOME` moves them).

**User Sets** work as on a GenICam camera: select `UserSetSelector` = UserSet1-3 and execute `UserSetSave` from
your application or vendor viewer; trigger, exposure, gain, frame rate and line settings are stored (and written
into the profile). `UserSetLoad` restores them (`Default` = factory settings), and `UserSetDefault` (window:
**Start with**) is loaded at every start.

## Command line

```
camsim [--folder DIR | --video FILE | --webcam N | --stream URL] [--profile NAME]
       [--order loop|random|once] [--fps 5] [--port 5599] [--name Simulator]
       [--gige [--ip IP] [--width W --height H]]
camsim-headless [--source TEXT] [--order ...] [--fps 5] [--name SimGigE]
                [--ip IP] [--width W --height H] [--debug]
camsim-trigger [--image FILE] [--count N] [--interval-ms MS] [--port 5599]
```

`--debug` logs every GVCP request, which is the quickest way to see what a client expects.

## Compatibility

| Client | Status |
| :--- | :--- |
| Hikrobot MVS SDK (Windows): enumerate, open, features, packet size, User Sets, continuous and triggered frames | tested |
| Other GigE Vision clients (Aravis, Harvesters + GenTL producers, vendor viewers) | untested; reports welcome |

Supported: GVCP discovery, READREG / WRITEREG / READMEM / WRITEMEM, control privilege and heartbeat, stream
channel 0 with test packet, RGB8 and Mono8, the features listed in [docs/GIGE.md](https://github.com/crimsontech-io/CT-Industrial-Virtual-Camera/blob/master/docs/GIGE.md).
Not supported: packet resend, events / message channel, chunk data, action commands, multiple stream channels,
changing Width / Height from the client. One GigE simulator per PC (it needs UDP port 3956).

## Without GigE: the TCP protocol

Without `--gige` the simulator is reachable only on localhost TCP (port 5599), with a small
length-prefixed JSON protocol ([docs/PROTOCOL.md](https://github.com/crimsontech-io/CT-Industrial-Virtual-Camera/blob/master/docs/PROTOCOL.md)). Use it from test code with the bundled
client, or write an adapter that makes it look like your camera SDK:

```python
from camera_simulator.client import SimClient
with SimClient(5599) as cam:
    cam.open(); cam.set("TriggerMode", 1); cam.set("TriggerSource", 7); cam.start()
    cam.command("TriggerSoftware")
    frame = cam.grab(1000)   # numpy (h, w, 3) RGB
```

## Vendors

The camera has no vendor inside: SFNC feature names, canonical enum values, standard GigE Vision. Only what a
TCP adapter sees depends on the SDK it was written for, and that is a **vendor profile** in `vendors/`:

| Key | SDK style | Error codes |
| :--- | :--- | :--- |
| `hikrobot` (default) | Hikrobot MVS (`MvCameraControl`) | `MV_E_*` |
| `genicam` | any GenTL producer | `GC_ERR_*` |

Pick one with `--vendor <key>`, **Advanced → SDK style**, or the profile key `vendor`. Enum features also
accept their symbol (`cam.set("TriggerSource", "Software")`), which works with every vendor; `get` replies carry
`symbol` next to `value`.

Add a vendor: copy `vendors/_template.py` to `vendors/<key>.py` and fill in its error codes, plus the enum
values that differ from the canonical table (`vendors.ENUMS`). It loads by itself; files starting with `_` never
load. GigE mode needs no profile: clients read the GenICam XML.

## Security

The GigE control port accepts commands from any host on the network, without authentication, as GigE Vision
cameras do. Run GigE mode only on networks you trust. Profiles store stream URLs, including any password in
them, in plain text. See [SECURITY.md](https://github.com/crimsontech-io/CT-Industrial-Virtual-Camera/blob/master/SECURITY.md).

## Project layout

| Path | What |
| :--- | :--- |
| `server.py` | the simulated camera, no Qt: sources, trigger logic, features, User Sets |
| `vendors/` | SDK styles of the TCP protocol (error codes, enum values); `_template.py` to add one |
| `gige/` | GigE Vision front end: `gvcp.py` control, `gvsp.py` stream, `genicam.py` XML and register map |
| `window.py`, `widgets.py`, `theme.py`, `icons.py` | PyQt5 window: status header, cards, theme (44 px touch targets), drawn icons and app icon |
| `profiles.py` | saved profiles |
| `protocol.py`, `client.py` | TCP front end wire format and Python client |
| `trigger.py` | external Line0 pulses |
| `launch.py`, `*.bat` | run from a checkout; Windows launchers |
| `tests/` | `pytest`; headless, no SDK or network setup needed |

## Contributing

See [CONTRIBUTING.md](https://github.com/crimsontech-io/CT-Industrial-Virtual-Camera/blob/master/CONTRIBUTING.md). Run the tests with `pip install .[test]` then `pytest`.

## License

Apache License 2.0, see [LICENSE](https://github.com/crimsontech-io/CT-Industrial-Virtual-Camera/blob/master/LICENSE).

Hikrobot and MVS are trademarks of their respective owners. This project is not affiliated with or endorsed by
them; they are named only to describe compatibility.
