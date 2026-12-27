"""Sources (folder, video, stream), camera memory (User Sets) and saved profiles."""
import cv2
import numpy as np



def _write_video(path, n=4, size=(64, 48)):
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, size)
    for i in range(n):
        w.write(np.full((size[1], size[0], 3), i * 60, np.uint8))
    w.release()


def test_source_kind_is_detected_from_the_text():
    from camera_simulator.server import detect_kind
    assert [detect_kind(t) for t in ("0", "rtsp://cam/1", "http://ip:8080/video", "clip.MP4", "D:/imgs", "")] == \
        ["webcam", "stream", "stream", "video", "folder", "folder"]


def test_video_source_steps_one_frame_per_camera_frame(tmp_path):
    from camera_simulator.server import FrameSource
    video = tmp_path / "clip.avi"
    _write_video(video)
    src = FrameSource(str(video), "loop")
    assert src.kind == "video" and src.frame_size() == (64, 48)
    levels = [int(src.next(i)[1].mean() + 0.5) for i in range(6)]
    assert levels[:4] == sorted(levels[:4]) and levels[4] == levels[0]  # plays in order, then loops
    src.set(str(video), "once")
    names = [src.next(i)[0] for i in range(8)]
    assert names[-1].endswith("(end)")  # once: holds the last frame
    src.close()


def test_unreachable_stream_does_not_block_and_serves_the_test_pattern():
    import time as _time
    from camera_simulator.server import SimulatorServer
    srv = SimulatorServer(None, port=0)
    t0 = _time.monotonic()
    srv.set_source("rtsp://127.0.0.1:1/none", "loop", "stream")
    assert _time.monotonic() - t0 < 1.0
    assert srv.source.next(1)[0] == "test pattern"
    srv.set_source(None, "loop", "folder")
    assert srv.source.feed is None


# -- profiles and camera memory (User Sets) -------------------------------------------------------
def test_user_sets_save_load_and_power_up():
    from camera_simulator.server import SimulatorServer
    srv = SimulatorServer(None, port=0)
    srv.set_feature("TriggerMode", 1)
    srv.set_feature("ExposureTime", 1234.0)
    srv.set_feature("UserSetSelector", 1)
    assert srv.command("UserSetSave")
    srv.set_feature("UserSetSelector", 0)
    assert srv.command("UserSetLoad")  # Default = factory settings
    assert srv.features["TriggerMode"] == 0 and srv.features["ExposureTime"] == 5000.0
    srv.set_feature("UserSetSelector", 3)
    assert not srv.command("UserSetLoad")  # empty set
    assert not srv.user_set_save(0)  # Default is read-only
    fresh = SimulatorServer(None, port=0)
    fresh.set_user_sets(srv.user_sets, default=1)  # power-up loads UserSet1
    assert fresh.features["TriggerMode"] == 1 and fresh.features["ExposureTime"] == 1234.0


def test_profiles_round_trip_and_last_used(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMSIM_HOME", str(tmp_path))
    from camera_simulator import profiles
    assert profiles.last() == profiles.DEFAULT_NAME
    p = profiles.load("Line A")
    p["source"] = {"kind": "video", "target": "D:/clip.mp4", "order": "once"}
    p["user_sets"] = {"UserSet1": {"ExposureTime": 800.0}}
    p["user_set_default"] = 1
    profiles.save(p)
    assert profiles.list_profiles() == ["Line A"] and profiles.last() == "Line A"
    back = profiles.load("Line A")
    assert back["source"]["kind"] == "video" and back["user_sets"]["UserSet1"]["ExposureTime"] == 800.0
    assert back["trigger"]["auto_ms"] == 1000  # missing keys come from the defaults
    profiles.delete("Line A")
    assert profiles.list_profiles() == [] and profiles.last() == profiles.DEFAULT_NAME
