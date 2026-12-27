"""The simulated camera over its localhost TCP front end, driven by camera_simulator.client."""
import ast
from pathlib import Path

import cv2
import numpy as np
import pytest

from camera_simulator.client import SimClient, SimError
from camera_simulator import vendors
from camera_simulator.server import SimulatorServer

HIK = vendors.get("hikrobot")
MV_E_ACCESS_DENIED, MV_E_GC_PROPERTY, MV_E_HANDLE = (HIK.error("access_denied"), HIK.error("property"),
                                                    HIK.error("handle"))


@pytest.fixture
def server(tmp_path):
    folder = tmp_path / "imgs"
    folder.mkdir()
    for i in range(3):  # red value tells images apart; sizes differ like a mixed folder
        cv2.imwrite(str(folder / f"p{i}.png"), np.full((20 + i, 30, 3), (0, 0, 50 + 60 * i), np.uint8))
    events = []
    s = SimulatorServer(str(folder), port=0, fps=200.0, on_event=lambda k, d: events.append((k, d))).start()
    s.events = events
    yield s
    s.stop()


@pytest.fixture
def cam(server):
    c = SimClient(server.port)
    c.open()
    yield c
    c.close()
    c.disconnect()


def red(frame):
    return int(frame[0, 0, 0])


def test_continuous_mode_serves_folder_in_order(cam):
    cam.set("TriggerMode", 0)
    cam.start()
    assert [red(cam.grab(500)) for _ in range(4)] == [50, 110, 170, 50]  # sorted, looping
    assert cam.grab(500).shape == (21, 30, 3)  # native size of p1


def test_software_and_hardware_trigger_modes(server, cam):
    cam.set("TriggerMode", 1)
    cam.set("TriggerSource", 7)
    cam.start()
    assert cam.grab(50) is None  # no trigger, no frame
    cam.command("TriggerSoftware")
    assert cam.grab(500) is not None
    assert cam.grab(50) is None  # one frame per trigger
    cam.set("TriggerSource", 0)  # Line0
    cam.command("TriggerSoftware")  # ignored in hardware mode, like the camera
    assert cam.grab(50) is None
    assert server.hardware_trigger()
    assert cam.grab(500) is not None
    assert server.triggers == 2


def test_features_and_line_outputs(server, cam):
    cam.set("ExposureTime", 1234.5)
    assert cam.get("ExposureTime") == 1234.5
    assert cam.get("AcquisitionFrameRateEnable") is True
    with pytest.raises(SimError) as err:
        cam.get("NoSuchFeature")
    assert err.value.code == MV_E_GC_PROPERTY
    cam.set("LineSelector", 2)
    cam.command("LineTriggerSoftware")
    assert ("line", {"line": 2, "pulses": 1}) in server.events


def test_one_owner_at_a_time(server, cam):
    second = SimClient(server.port)
    with pytest.raises(SimError) as err:
        second.open()
    assert err.value.code == MV_E_ACCESS_DENIED
    with pytest.raises(SimError) as err:
        second.start()
    assert err.value.code == MV_E_HANDLE
    cam.close()
    second.open()
    second.disconnect()


def test_empty_folder_serves_a_test_pattern(tmp_path):
    s = SimulatorServer(str(tmp_path), port=0, fps=200.0).start()
    try:
        with SimClient(s.port) as c:
            c.open()
            c.start()
            assert c.grab(500).shape == (480, 640, 3)
    finally:
        s.stop()


def test_external_line0_trigger_sends_the_named_image(server, cam):
    from camera_simulator.trigger import main as trigger_main
    from camera_simulator.trigger import pulse

    cam.set("TriggerMode", 1)
    cam.set("TriggerSource", 0)
    cam.start()
    assert cam.grab(50) is None
    p2 = str(server.source.folder / "p2.png")
    assert pulse(server.port, image=p2)["accepted"] is True
    assert red(cam.grab(500)) == 170  # p2, not the folder's first image
    assert pulse(server.port)["accepted"] and red(cam.grab(500)) == 50  # then folder order
    assert trigger_main(["--port", str(server.port), "--count", "2", "--interval-ms", "10"]) == 0
    assert cam.grab(500) is not None and cam.grab(500) is not None and cam.grab(50) is None
    cam.set("TriggerSource", 7)  # software mode: a Line0 pulse is ignored
    assert pulse(server.port, image=p2)["accepted"] is False
    assert trigger_main(["--port", str(server.port)]) == 1
    assert not server.source.queued
    assert trigger_main(["--port", "1"]) == 2  # no simulator


def test_use_for_next_frame_in_continuous_mode(server, cam):
    cam.start()
    assert server.queue_image(str(server.source.folder / "p1.png"))
    assert red(cam.grab(500)) == 110
    assert not server.queue_image(str(server.source.folder / "missing.png"))


def test_only_light_dependencies():
    """Runs anywhere: standard library, numpy, OpenCV and PyQt5 only; no vendor SDK."""
    root = Path(__file__).resolve().parents[1]
    allowed = {"camera_simulator", "__future__", "argparse", "ast", "copy", "functools", "importlib", "inspect", "tempfile", "json", "dataclasses", "ctypes",
               "logging", "os", "pathlib", "random", "re", "socket", "struct", "sys", "threading", "time",
               "typing", "xml", "cv2", "numpy", "pytest", "PyQt5"}
    for path in list(root.glob("*.py")) + list(root.glob("gige/*.py")) + list(root.glob("vendors/*.py")) + list(root.glob("tests/*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert names <= allowed, (path.name, names - allowed)


def test_line0_pulse_is_ignored_until_the_app_grabs(server, cam):
    cam.set("TriggerMode", 1)
    cam.set("TriggerSource", 0)
    assert not server.hardware_trigger()  # camera not acquiring: a real camera drops the pulse
    cam.start()
    assert cam.grab(50) is None  # nothing was kept for later
    assert server.hardware_trigger() and cam.grab(500) is not None


def test_hikrobot_is_the_default_vendor(server, cam):
    assert server.vendor.key == "hikrobot" and cam.info()["vendor"] == "hikrobot"
    assert HIK.error("access_denied") == 0x80000203  # MV_E_ACCESS_DENIED


def test_enum_symbols_work_for_every_vendor(server, cam):
    cam.set("TriggerSource", "Software")
    assert cam.get("TriggerSource") == 7
    assert cam.request("get", name="TriggerSource")[0]["symbol"] == "Software"
    with pytest.raises(SimError) as err:
        cam.set("TriggerSource", "NoSuchLine")
    assert err.value.code == MV_E_GC_PROPERTY


def test_vendor_switch_changes_codes_and_enum_values(server, cam):
    custom = vendors.Vendor("test", "Test", "Test SDK", errors={k: -100 - i for i, k in enumerate(vendors.ERRORS)},
                            enums={"TriggerSource": {"Line0": 10, "Line1": 11, "Line2": 12, "Software": 14}})
    vendors.all_vendors()["test"] = custom
    try:
        server.set_vendor("test")
        cam.set("TriggerSource", 14)                       # the SDK's integer for Software
        assert server.features["TriggerSource"] == 7       # canonical inside
        assert cam.get("TriggerSource") == 14
        with pytest.raises(SimError) as err:
            cam.get("NoSuchFeature")
        assert err.value.code == custom.error("property")
        server.set_vendor("genicam")
        with pytest.raises(SimError) as err:
            cam.get("NoSuchFeature")
        assert err.value.code == -1009                     # GC_ERR_INVALID_PARAMETER
    finally:
        vendors.all_vendors().pop("test")


def test_every_vendor_maps_every_error():
    for vendor in vendors.all_vendors().values():
        assert set(vendors.ERRORS) <= set(vendor.errors), vendor.key
