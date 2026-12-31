"""GigE Vision front end: GVCP requests go straight to the handler (no SDK, no UDP 3956 needed)."""
import socket
import struct
import xml.dom.minidom

import cv2
import numpy as np

from camera_simulator.gige import genicam, gvcp
from camera_simulator.gige.gvsp import Streamer
from camera_simulator.server import SimulatorServer


# -- GigE Vision front end (no SDK, no UDP 3956: requests go straight to the handler) ------------------------
class _FakeSock:
    def __init__(self):
        self.sent = []

    def sendto(self, data, addr):
        self.sent.append((data, addr))


def _gige(tmp_path=None):
    cam = SimulatorServer(None, port=0)
    dev = gvcp.GigEDevice(cam, "127.0.0.1")
    dev.set_format(64, 48)
    dev._sock = _FakeSock()
    return cam, dev


def _cmd(dev, cmd, body=b"", addr=("127.0.0.1", 50000), req_id=7):
    dev._sock.sent.clear()
    dev._handle(struct.pack(">BBHHH", 0x42, 0x01, cmd, len(body), req_id) + body, addr)
    data, to = dev._sock.sent[-1]
    status, ack, length, ack_id = struct.unpack(">HHHH", data[:8])
    assert ack_id == req_id and length == len(data) - 8
    return status, ack, data[8:]


def _readreg(dev, *addrs, addr=("127.0.0.1", 50000)):
    status, ack, body = _cmd(dev, gvcp.READREG_CMD, b"".join(struct.pack(">I", a) for a in addrs), addr)
    assert ack == gvcp.READREG_ACK
    return status, [struct.unpack_from(">I", body, i)[0] for i in range(0, len(body), 4)]


def _writereg(dev, a, v, addr=("127.0.0.1", 50000)):
    status, ack, _ = _cmd(dev, gvcp.WRITEREG_CMD, struct.pack(">II", a, v), addr)
    assert ack == gvcp.WRITEREG_ACK
    return status


def test_gige_announces_the_current_address():
    """The PC changes its network while the simulator runs."""
    _, dev = _gige()
    now, events = ["127.0.0.1"], []
    dev.find_ip, dev.on_event = lambda: now[0], lambda kind, data: events.append(data)
    shown = lambda: socket.inet_ntoa(_cmd(dev, gvcp.DISCOVERY_CMD)[2][0x24:0x28])
    assert shown() == "127.0.0.1" and not events
    now[0] = "10.1.2.3"
    assert shown() == dev.ip == "10.1.2.3" and len(events) == 1
    dev.find_ip = None  # a fixed address (--ip) stays
    now[0] = "10.9.9.9"
    assert shown() == "10.1.2.3"


def test_gige_discovery_and_bootstrap():
    _, dev = _gige()
    status, ack, body = _cmd(dev, gvcp.DISCOVERY_CMD)
    assert (status, ack, len(body)) == (0, gvcp.DISCOVERY_ACK, 0xF8)
    assert body[0x48:0x5D] == b"Open Camera Simulator" and body[0x68:0x6F] == b"SIM-GEV"
    assert socket.inet_ntoa(body[0x24:0x28]) == "127.0.0.1"
    status, values = _readreg(dev, gvcp.B_NUM_STREAM_CHANNELS, genicam.REG["Width"], genicam.REG["PayloadSize"])
    assert status == 0 and values == [1, 64, 64 * 48 * 3]
    assert _readreg(dev, 0x7FFFFFF0)[0] == gvcp.ST_INVALID_ADDRESS


def test_gige_xml_is_served_from_the_first_url():
    _, dev = _gige()
    url = bytes(dev.boot[gvcp.B_FIRST_URL:gvcp.B_FIRST_URL + 512]).split(b"\0")[0].decode()
    name, address, length = url.split(":", 1)[1].split(";")
    address, length = int(address, 16), int(length, 16)
    xml_bytes = b""
    while len(xml_bytes) < length:
        n = min(512, length - len(xml_bytes))
        status, ack, body = _cmd(dev, gvcp.READMEM_CMD, struct.pack(">I2xH", address + len(xml_bytes), n))
        assert status == 0 and ack == gvcp.READMEM_ACK
        xml_bytes += body[4:]
    doc = xml.dom.minidom.parseString(xml_bytes)
    names = {n.getAttribute("Name") for n in doc.getElementsByTagName("*")}
    assert {"Width", "TriggerMode", "TriggerSoftware", "ExposureTime", "GevSCPSPacketSize"} <= names


def test_gige_control_privilege_features_and_commands():
    cam, dev = _gige()
    me, other = ("127.0.0.1", 50000), ("10.0.0.9", 50000)
    assert _writereg(dev, gvcp.B_CCP, gvcp.CCP_CONTROL, me) == 0
    assert _writereg(dev, gvcp.B_CCP, gvcp.CCP_CONTROL, other) == gvcp.ST_ACCESS_DENIED
    assert _writereg(dev, genicam.REG["TriggerMode"], 1, other) == gvcp.ST_ACCESS_DENIED
    assert _writereg(dev, genicam.REG["TriggerMode"], 1, me) == 0
    assert _writereg(dev, genicam.REG["TriggerSource"], 7, me) == 0
    exposure = struct.unpack(">I", struct.pack(">f", 7000.0))[0]
    assert _writereg(dev, genicam.REG["ExposureTime"], exposure, me) == 0
    assert cam.features["TriggerMode"] == 1 and cam.features["ExposureTime"] == 7000.0
    assert _readreg(dev, genicam.REG["ExposureTime"])[1] == [exposure]
    assert _writereg(dev, genicam.REG["Width"], 100, me) == gvcp.ST_WRITE_PROTECT
    assert _writereg(dev, genicam.REG["AcquisitionStart"], 1, me) == 0 and cam.grabbing
    assert _writereg(dev, genicam.REG["TriggerSoftware"], 1, me) == 0 and cam.triggers == 1
    assert _writereg(dev, gvcp.B_CCP, 0, me) == 0
    assert dev.controller is None and not cam.grabbing  # releasing control stops acquisition


def test_gige_packet_size_fires_a_test_packet():
    _, dev = _gige()
    fired = []
    dev.on_test_packet = lambda: fired.append(dev.stream_dest[2])
    assert _writereg(dev, gvcp.B_SCPS0, 0x80000000 | 1500) == 0
    assert fired == [1500] and dev.stream_dest[2] == 1500


def test_gige_stream_sends_a_complete_frame():
    cam, dev = _gige()
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(2)
    try:
        streamer = Streamer(dev, cam)
        dev._put32(gvcp.B_SCDA0, struct.unpack(">I", socket.inet_aton("127.0.0.1"))[0])
        dev._put32(gvcp.B_SCP0, rx.getsockname()[1])
        dev._put32(gvcp.B_SCPS0, 576)
        rgb = np.random.default_rng(1).integers(0, 255, (96, 128, 3), np.uint8)  # 2x the camera size
        streamer.send(rgb)
        packets = []
        while True:
            data = rx.recv(65536)
            packets.append(data)
            if data[4] == 2:  # trailer
                break
    finally:
        rx.close()
    leader, payload = packets[0], packets[1:-1]
    assert leader[4] == 1
    pix, w, h = struct.unpack_from(">III", leader, 8 + 12)
    assert (pix, w, h) == (genicam.PIXEL_RGB8, 64, 48)
    assert all(len(p) <= 576 - 28 for p in packets)
    ids = [int.from_bytes(p[5:8], "big") for p in packets]
    assert ids == list(range(len(packets)))
    image = np.frombuffer(b"".join(p[8:] for p in payload), np.uint8).reshape(48, 64, 3)
    assert np.abs(image.astype(int) - cv2.resize(rgb, (64, 48), interpolation=cv2.INTER_AREA)).max() <= 1


def test_user_set_save_over_gvcp():
    from camera_simulator.server import SimulatorServer
    srv = SimulatorServer(None, port=0)
    dev = gvcp.GigEDevice(srv, "127.0.0.1")
    client = ("127.0.0.1", 50000)
    srv.set_feature("Gain", 6.0)
    assert dev.write32(genicam.REG["UserSetSelector"], 2, client) == gvcp.ST_SUCCESS
    assert dev.write32(genicam.REG["UserSetSave"], 1, client) == gvcp.ST_SUCCESS
    assert srv.user_sets["UserSet2"]["Gain"] == 6.0
    assert "UserSetSave" in genicam.build_xml()
