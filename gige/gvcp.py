"""GigE Vision control channel (GVCP, UDP 3956) of the simulated camera.

Answers discovery, register and memory reads / writes exactly as the GigE Vision 2.0 spec lays them out, so the
GigE Vision clients (Hikrobot MVS, Aravis, other vendors' GigE Vision SDKs) find and control the simulator
like a real camera:

* bootstrap registers (0x0000-0x0FFF): identity, network, CCP privilege, heartbeat, stream channel 0
* feature registers (``genicam.REG``) mapped onto the simulated camera (``camera_simulator.server``)
* the GenICam XML at ``genicam.XML_ADDRESS``, named by the bootstrap "First URL"

Streaming (GVSP) is :mod:`camera_simulator.gige.gvsp`; it starts on ``AcquisitionStart``.
"""
from __future__ import annotations

import logging
import socket
import struct
import threading
import time
from typing import Callable, Dict, Optional

from camera_simulator.gige import genicam
from camera_simulator.gige.genicam import COMMANDS, FLOATS, REG

log = logging.getLogger(__name__)

GVCP_PORT = 3956
KEY = 0x42
DISCOVERY_CMD, DISCOVERY_ACK = 0x0002, 0x0003
FORCEIP_CMD, FORCEIP_ACK = 0x0004, 0x0005
PACKETRESEND_CMD = 0x0040
READREG_CMD, READREG_ACK = 0x0080, 0x0081
WRITEREG_CMD, WRITEREG_ACK = 0x0082, 0x0083
READMEM_CMD, READMEM_ACK = 0x0084, 0x0085
WRITEMEM_CMD, WRITEMEM_ACK = 0x0086, 0x0087

ST_SUCCESS = 0x0000
ST_NOT_IMPLEMENTED = 0x8001
ST_INVALID_ADDRESS = 0x8003
ST_WRITE_PROTECT = 0x8004
ST_ACCESS_DENIED = 0x8006

# bootstrap register addresses (GigE Vision 2.0)
B_VERSION, B_DEVICE_MODE, B_MAC_HIGH, B_MAC_LOW = 0x0000, 0x0004, 0x0008, 0x000C
B_IP_CFG_SUPPORTED, B_IP_CFG_CURRENT = 0x0010, 0x0014
B_IP, B_SUBNET, B_GATEWAY = 0x0024, 0x0034, 0x0044
B_MANUFACTURER, B_MODEL, B_DEVICE_VERSION, B_MANUFACTURER_INFO = 0x0048, 0x0068, 0x0088, 0x00A8
B_SERIAL, B_USER_NAME = 0x00D8, 0x00E8
B_FIRST_URL, B_SECOND_URL = 0x0200, 0x0400
B_NUM_INTERFACES = 0x0600
B_PERSISTENT_IP, B_PERSISTENT_SUBNET, B_PERSISTENT_GATEWAY = 0x064C, 0x065C, 0x066C
B_NUM_MESSAGE_CHANNELS, B_NUM_STREAM_CHANNELS, B_NUM_ACTIONS = 0x0900, 0x0904, 0x0908
B_GVCP_CAPABILITY, B_HEARTBEAT_TIMEOUT = 0x0934, 0x0938
B_TICK_FREQ_HIGH, B_TICK_FREQ_LOW, B_TIMESTAMP_CONTROL = 0x093C, 0x0940, 0x0944
B_TIMESTAMP_HIGH, B_TIMESTAMP_LOW = 0x0948, 0x094C
B_DISCOVERY_ACK_DELAY, B_GVCP_CONFIG = 0x0950, 0x0954
B_CCP = 0x0A00
B_MCP, B_MCDA, B_MCTT, B_MCRC = 0x0B00, 0x0B10, 0x0B14, 0x0B18
B_SCP0, B_SCPS0, B_SCPD0, B_SCDA0, B_SCSP0, B_SCC0, B_SCCFG0 = 0x0D00, 0x0D04, 0x0D08, 0x0D18, 0x0D1C, 0x0D20, 0x0D24

TICK_FREQ = 1_000_000_000  # timestamps in ns
CCP_EXCLUSIVE, CCP_CONTROL = 0x1, 0x2


def _text(value: str, size: int) -> bytes:
    raw = value.encode("utf-8")[: size - 1]
    return raw + b"\0" * (size - len(raw))


class GigEDevice:
    """One simulated GigE Vision camera: bootstrap + feature registers + XML, over GVCP."""

    def __init__(self, camera, ip: str, *, mac: bytes = bytes([0x02, 0x53, 0x49, 0x4D, 0x00, 0x01]),
                 model: str = "SIM-GEV", vendor: str = "Open Camera Simulator", serial: str = "SIMGEV0001",
                 user_name: str = "Simulator", subnet: str = "255.255.255.0", gateway: str = "0.0.0.0",
                 find_ip: Optional[Callable[[], str]] = None,
                 on_event: Optional[Callable[[str, Dict], None]] = None,
                 on_acquisition: Optional[Callable[[bool], None]] = None):
        self.camera = camera
        self.ip, self.mac = ip, mac
        self.find_ip = find_ip  # asked at every discovery: the PC can change its network while this runs
        self.model, self.vendor, self.serial = model, vendor, serial
        self.on_event = on_event or (lambda kind, data: None)
        self.on_acquisition = on_acquisition or (lambda on: None)
        self.on_test_packet: Optional[Callable[[], None]] = None  # SCPS bit 31: send one GVSP test packet
        self.xml = genicam.build_xml(model, vendor).encode("utf-8")
        self.boot = bytearray(0x1000)
        self.width, self.height, self.pixel_format = 640, 480, genicam.PIXEL_RGB8
        self.acquiring = False
        self.controller: Optional[tuple] = None  # (ip, port) holding CCP privilege
        self._heartbeat_at = 0.0
        self._lock = threading.RLock()
        self._sock: Optional[socket.socket] = None
        self._running = False
        self._t0 = time.monotonic()
        self._init_bootstrap(user_name, subnet, gateway)

    # -- bootstrap ----------------------------------------------------------
    def _put32(self, addr: int, value: int) -> None:
        struct.pack_into(">I", self.boot, addr, value & 0xFFFFFFFF)

    def _get32(self, addr: int) -> int:
        return struct.unpack_from(">I", self.boot, addr)[0]

    def _init_bootstrap(self, user_name: str, subnet: str, gateway: str) -> None:
        ip, sn, gw = (struct.unpack(">I", socket.inet_aton(a))[0] for a in (self.ip, subnet, gateway))
        self._put32(B_VERSION, (2 << 16) | 0)
        self._put32(B_DEVICE_MODE, 0x80000001)  # big-endian registers, transmitter, UTF-8
        self._put32(B_MAC_HIGH, int.from_bytes(self.mac[:2], "big"))
        self._put32(B_MAC_LOW, int.from_bytes(self.mac[2:], "big"))
        self._put32(B_IP_CFG_SUPPORTED, 0x80000007)
        self._put32(B_IP_CFG_CURRENT, 0x80000005)
        self._put32(B_IP, ip)
        self._put32(B_SUBNET, sn)
        self._put32(B_GATEWAY, gw)
        for addr, value, size in ((B_MANUFACTURER, self.vendor, 32), (B_MODEL, self.model, 32),
                                  (B_DEVICE_VERSION, "1.0", 32), (B_MANUFACTURER_INFO, "Crimson Cam Simulator", 48),
                                  (B_SERIAL, self.serial, 16), (B_USER_NAME, user_name, 16)):
            self.boot[addr:addr + size] = _text(value, size)
        url = f"Local:SIM_GEV.xml;{genicam.XML_ADDRESS:X};{len(self.xml):X}"
        self.boot[B_FIRST_URL:B_FIRST_URL + 512] = _text(url, 512)
        self.boot[B_SECOND_URL:B_SECOND_URL + 512] = _text(url, 512)
        self._put32(B_NUM_INTERFACES, 1)
        self._put32(B_PERSISTENT_IP, ip)
        self._put32(B_PERSISTENT_SUBNET, sn)
        self._put32(B_PERSISTENT_GATEWAY, gw)
        self._put32(B_NUM_MESSAGE_CHANNELS, 0)
        self._put32(B_NUM_STREAM_CHANNELS, 1)
        self._put32(B_NUM_ACTIONS, 0)
        # capability: user name, serial, heartbeat disable, link speed, CCP application port/IP, manifest,
        # test data, discovery ack delay, extended status codes, pending ack, writemem (bit 30), concatenation (bit 31)
        self._put32(B_GVCP_CAPABILITY, 0xC0000000 | (1 << 29) | (1 << 28) | (1 << 2) | (1 << 1))
        self._put32(B_HEARTBEAT_TIMEOUT, 3000)
        self._put32(B_TICK_FREQ_HIGH, TICK_FREQ >> 32)
        self._put32(B_TICK_FREQ_LOW, TICK_FREQ & 0xFFFFFFFF)
        self._put32(B_SCPS0, 1500)
        self._put32(B_SCC0, 0)

    def _refresh_ip(self) -> None:
        """Announce the address the PC has now. Clients connect to the announced one."""
        ip = self.find_ip() if self.find_ip else self.ip
        if ip == self.ip:
            return
        self.ip = ip
        value = struct.unpack(">I", socket.inet_aton(ip))[0]
        self._put32(B_IP, value)
        self._put32(B_PERSISTENT_IP, value)
        self.on_event("server", {"gige": f"{ip} (UDP {GVCP_PORT})"})

    def discovery_payload(self) -> bytes:
        self._refresh_ip()
        return bytes(self.boot[0:0xF8])

    def set_format(self, width: int, height: int, pixel_format: int = genicam.PIXEL_RGB8) -> None:
        with self._lock:
            self.width, self.height, self.pixel_format = int(width), int(height), pixel_format

    @property
    def payload_size(self) -> int:
        return self.width * self.height * (3 if self.pixel_format == genicam.PIXEL_RGB8 else 1)

    @property
    def stream_dest(self):
        """(host ip, port, packet size, packet delay) of stream channel 0, as the client set it."""
        ip = socket.inet_ntoa(struct.pack(">I", self._get32(B_SCDA0)))
        return ip, self._get32(B_SCP0) & 0xFFFF, self._get32(B_SCPS0) & 0xFFFF, self._get32(B_SCPD0)

    def set_source_port(self, port: int) -> None:
        """SCSP0: the UDP port stream packets come from (clients may filter on it)."""
        self._put32(B_SCSP0, port & 0xFFFF)

    # -- register access ------------------------------------------------------
    def read32(self, addr: int) -> Optional[int]:
        if addr in (B_TIMESTAMP_HIGH, B_TIMESTAMP_LOW):
            ns = int((time.monotonic() - self._t0) * TICK_FREQ)
            return ns >> 32 if addr == B_TIMESTAMP_HIGH else ns & 0xFFFFFFFF
        if addr < len(self.boot) - 3:
            return self._get32(addr)
        for name, reg in REG.items():
            if reg == addr:
                return self._feature_value(name)
        return None

    def _feature_value(self, name: str) -> int:
        f = self.camera.features
        if name == "Width":
            return self.width
        if name == "Height":
            return self.height
        if name == "PixelFormat":
            return self.pixel_format
        if name == "PayloadSize":
            return self.payload_size
        if name in ("OffsetX", "OffsetY", "TriggerActivation", "GainAuto"):
            return int(f.get(name, 0))
        if name == "AcquisitionMode":
            return 2
        if name == "TriggerSelector":
            return 6
        if name in COMMANDS:
            return 0
        if name in FLOATS:
            return struct.unpack(">I", struct.pack(">f", float(f.get(name, 0.0))))[0]
        return int(bool(f.get(name))) if isinstance(f.get(name), bool) else int(f.get(name, 0) or 0)

    def write32(self, addr: int, value: int, client) -> int:
        """Returns a GVCP status code."""
        if addr == B_CCP:
            return self._write_ccp(value, client)
        if self.controller is not None and client[0] != self.controller[0]:
            return ST_ACCESS_DENIED
        if addr < len(self.boot) - 3:
            if addr in (B_HEARTBEAT_TIMEOUT, B_SCP0, B_SCPS0, B_SCPD0, B_SCDA0, B_TIMESTAMP_CONTROL,
                        B_GVCP_CONFIG, B_DISCOVERY_ACK_DELAY, B_MCP, B_MCDA, B_MCTT, B_MCRC, B_SCCFG0,
                        B_PERSISTENT_IP, B_PERSISTENT_SUBNET, B_PERSISTENT_GATEWAY, B_IP_CFG_CURRENT):
                fire_test = addr == B_SCPS0 and bool(value & 0x80000000)
                if addr == B_SCPS0:
                    value &= 0x4000FFFF  # bit 31 (fire test packet) is a request, not a setting
                self._put32(addr, value)
                if fire_test and self.on_test_packet:
                    self.on_test_packet()
                if addr in (B_SCP0, B_SCDA0):
                    self.on_event("stream", {"dest": self.stream_dest})
                return ST_SUCCESS
            if B_USER_NAME <= addr < B_USER_NAME + 16:
                self._put32(addr, value)
                return ST_SUCCESS
            return ST_WRITE_PROTECT
        for name, reg in REG.items():
            if reg == addr:
                return self._write_feature(name, value)
        return ST_INVALID_ADDRESS

    def _write_ccp(self, value: int, client) -> int:
        with self._lock:
            want = value & (CCP_EXCLUSIVE | CCP_CONTROL)
            if self.controller is not None and client[0] != self.controller[0] and want:
                return ST_ACCESS_DENIED
            self._put32(B_CCP, value)
            had = self.controller
            self.controller = client if want else None
            self._heartbeat_at = time.monotonic()
        if want and had is None:
            self.on_event("client", {"connected": True, "addr": f"{client[0]}:{client[1]}"})
        elif not want and had is not None:
            self._release("released control")
        return ST_SUCCESS

    def _write_feature(self, name: str, value: int) -> int:
        if name in ("Width", "Height", "PixelFormat", "PayloadSize", "OffsetX", "OffsetY"):
            if name == "PixelFormat" and value in (genicam.PIXEL_RGB8, genicam.PIXEL_MONO8):
                self.pixel_format = value
                return ST_SUCCESS
            return ST_WRITE_PROTECT if name != "PixelFormat" else ST_INVALID_ADDRESS
        if name == "AcquisitionStart":
            self._set_acquisition(True)
        elif name == "AcquisitionStop":
            self._set_acquisition(False)
        elif name in ("TriggerSoftware", "LineTriggerSoftware", "UserSetLoad", "UserSetSave"):
            self.camera.command(name)
        elif name in FLOATS:
            self.camera.set_feature(name, struct.unpack(">f", struct.pack(">I", value & 0xFFFFFFFF))[0], by="app")
        elif name == "AcquisitionFrameRateEnable":
            self.camera.set_feature(name, bool(value), by="app")
        else:
            self.camera.set_feature(name, int(value), by="app")
        return ST_SUCCESS

    def _set_acquisition(self, on: bool) -> None:
        if on == self.acquiring:
            return
        self.acquiring = on
        self.camera.set_grabbing(on)
        self.on_acquisition(on)

    def read_mem(self, addr: int, count: int) -> Optional[bytes]:
        if genicam.XML_ADDRESS <= addr < genicam.XML_ADDRESS + len(self.xml) + 4096:
            off = addr - genicam.XML_ADDRESS
            chunk = self.xml[off:off + count]
            return chunk + b"\0" * (count - len(chunk))
        if addr + count <= len(self.boot):
            return bytes(self.boot[addr:addr + count])
        out = bytearray()
        for a in range(addr, addr + count, 4):
            v = self.read32(a)
            if v is None:
                return None
            out += struct.pack(">I", v)
        return bytes(out[:count])

    def write_mem(self, addr: int, data: bytes, client) -> int:
        if self.controller is not None and client[0] != self.controller[0]:
            return ST_ACCESS_DENIED
        if B_USER_NAME <= addr and addr + len(data) <= B_USER_NAME + 16:
            self.boot[addr:addr + len(data)] = data
            return ST_SUCCESS
        for i in range(0, len(data) - 3, 4):
            st = self.write32(addr + i, struct.unpack_from(">I", data, i)[0], client)
            if st != ST_SUCCESS:
                return st
        return ST_SUCCESS

    # -- server -----------------------------------------------------------
    def start(self) -> "GigEDevice":
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("0.0.0.0", GVCP_PORT))
        sock.settimeout(0.5)
        self._sock, self._running = sock, True
        threading.Thread(target=self._serve, name="gvcp", daemon=True).start()
        threading.Thread(target=self._watch_heartbeat, name="gvcp-heartbeat", daemon=True).start()
        self.on_event("server", {"gige": f"{self.ip} (UDP {GVCP_PORT})"})
        return self

    def stop(self) -> None:
        self._running = False
        self._set_acquisition(False)
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass

    def _release(self, why: str) -> None:
        with self._lock:
            had, self.controller = self.controller, None
            self._put32(B_CCP, 0)
        self._set_acquisition(False)
        if had:
            self.on_event("client", {"connected": False, "addr": f"{had[0]}:{had[1]} ({why})"})

    def _watch_heartbeat(self) -> None:
        while self._running:
            time.sleep(0.25)
            if self.controller is None:
                continue
            timeout = max(500, self._get32(B_HEARTBEAT_TIMEOUT)) / 1000.0
            if time.monotonic() - self._heartbeat_at > timeout:
                self._release("heartbeat timeout")

    def _serve(self) -> None:
        while self._running:
            try:
                data, addr = self._sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                self._handle(data, addr)
            except Exception:
                log.exception("GVCP request failed")

    def _ack(self, addr, status: int, ack: int, req_id: int, payload: bytes = b"") -> None:
        self._sock.sendto(struct.pack(">HHHH", status, ack, len(payload), req_id) + payload, addr)

    def _handle(self, data: bytes, addr) -> None:
        if len(data) < 8 or data[0] != KEY:
            return
        flags = data[1]
        cmd, length, req_id = struct.unpack(">HHH", data[2:8])
        body = data[8:8 + length]
        need_ack = bool(flags & 0x01)
        if log.isEnabledFor(logging.DEBUG):
            log.debug("GVCP %s cmd=0x%04X id=%d %s", addr[0], cmd, req_id, body[:24].hex())
        if self.controller is not None and addr[0] == self.controller[0]:
            self._heartbeat_at = time.monotonic()  # any command from the controller counts as heartbeat
        if cmd == DISCOVERY_CMD:
            payload = self.discovery_payload()
            self._ack(addr, ST_SUCCESS, DISCOVERY_ACK, req_id, payload)
            if flags & 0x10:
                self._ack(("255.255.255.255", addr[1]), ST_SUCCESS, DISCOVERY_ACK, req_id, payload)
            return
        if cmd == READREG_CMD:
            values = []
            status = ST_SUCCESS
            for i in range(0, len(body) - 3, 4):
                v = self.read32(struct.unpack_from(">I", body, i)[0])
                if v is None:
                    status = ST_INVALID_ADDRESS
                    break
                values.append(v)
            self._ack(addr, status, READREG_ACK, req_id, b"".join(struct.pack(">I", v) for v in values))
            return
        if cmd == WRITEREG_CMD:
            done, status = 0, ST_SUCCESS
            for i in range(0, len(body) - 7, 8):
                a, v = struct.unpack_from(">II", body, i)
                status = self.write32(a, v, addr)
                if status != ST_SUCCESS:
                    log.debug("WRITEREG 0x%08X <- 0x%08X refused (0x%04X)", a, v, status)
                    break
                done += 1
            if need_ack:
                self._ack(addr, status, WRITEREG_ACK, req_id, struct.pack(">HH", 0, done))
            return
        if cmd == READMEM_CMD:
            a, count = struct.unpack_from(">I2xH", body, 0)
            chunk = self.read_mem(a, count)
            if chunk is None:
                self._ack(addr, ST_INVALID_ADDRESS, READMEM_ACK, req_id, struct.pack(">I", a))
            else:
                self._ack(addr, ST_SUCCESS, READMEM_ACK, req_id, struct.pack(">I", a) + chunk)
            return
        if cmd == WRITEMEM_CMD:
            a = struct.unpack_from(">I", body, 0)[0]
            status = self.write_mem(a, body[4:], addr)
            if need_ack:
                self._ack(addr, status, WRITEMEM_ACK, req_id, struct.pack(">HH", 0, len(body) - 4))
            return
        if cmd == PACKETRESEND_CMD:
            return  # frames are not kept for resend
        if cmd == FORCEIP_CMD:
            if need_ack:
                self._ack(addr, ST_SUCCESS, FORCEIP_ACK, req_id)
            return
        log.debug("GVCP command 0x%04X not implemented", cmd)
        if need_ack:
            self._ack(addr, ST_NOT_IMPLEMENTED, cmd + 1, req_id)
