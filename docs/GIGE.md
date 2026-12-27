# GigE Vision implementation

What the GigE front end (`gige/`) implements, for client authors and contributors. References: GigE Vision 2.0
(AIA), GenICam GenApi 1.1 and SFNC.

## Device identity

| Item | Value |
| :--- | :--- |
| Manufacturer | `Open Camera Simulator` |
| Model | `SIM-GEV` |
| User name | the simulator's `--name` |
| Serial | `GEV` + simulator serial |
| MAC | locally administered `02:53:49:4D:00:01` |
| IP | the PC's main IPv4 (`--ip` to choose); LLA / DHCP / persistent flags reported, not acted on |

## GVCP (UDP 3956)

| Command | Support |
| :--- | :--- |
| DISCOVERY (unicast and broadcast ack) | yes |
| READREG, WRITEREG (multiple addresses per packet) | yes |
| READMEM, WRITEMEM | yes |
| FORCEIP | acknowledged, IP unchanged |
| PACKETRESEND | ignored (frames are not kept) |
| EVENT, ACTION, PENDING_ACK | no |

Control privilege (CCP 0x0A00) is exclusive per host; while a host holds it, other hosts get ACCESS_DENIED on
writes. Any packet from the controlling host counts as heartbeat; on timeout (register 0x0938, at least 500 ms)
control is released and acquisition stops.

## Bootstrap registers

Standard layout: version 2.0, device mode, MAC, IP configuration, current IP / subnet / gateway, manufacturer,
model, version, manufacturer info, serial, user name (writable), first and second URL, number of interfaces (1),
persistent IP, number of message channels (0) and stream channels (1), GVCP capability, heartbeat timeout,
timestamp tick frequency (1 GHz) and latch, CCP, and stream channel 0: SCP 0x0D00 (host port), SCPS 0x0D04
(packet size; bit 31 fires a test packet), SCPD 0x0D08 (packet delay, ns), SCDA 0x0D18 (host IP), SCSP 0x0D1C
(source port).

## GenICam XML

Served from device memory: the first URL is `Local:SIM_GEV.xml;100000;<length>` (hex), so clients read it with
READMEM from `0x00100000`. Features (all on 4-byte big-endian registers from `0x00010000`, see `genicam.REG`):

| Category | Features |
| :--- | :--- |
| DeviceControl | DeviceUserID |
| ImageFormatControl | Width, Height, OffsetX, OffsetY (read-only); PixelFormat (RGB8Packed, Mono8) |
| AcquisitionControl | AcquisitionMode, AcquisitionStart / Stop, AcquisitionFrameRate (+Enable), TriggerSelector, TriggerMode, TriggerSoftware, TriggerSource (Line0-2, Software), TriggerActivation, ExposureTime, ExposureAuto |
| AnalogControl | Gain, GainAuto |
| DigitalIOControl | LineSelector, LineMode, LineTriggerSoftware |
| UserSetControl | UserSetSelector, UserSetLoad, UserSetSave, UserSetDefault |
| TransportLayerControl | PayloadSize, GevSCPSPacketSize, GevSCPD, GevTimestampTickFrequency, TLParamsLocked |

Floats are IEEE 754 single precision, big-endian.

## GVSP

Per frame, to SCDA:SCP from the stream socket: a leader (image payload type, timestamp, pixel format, size), payload
packets of `SCPS - 36` bytes, and a trailer. Block IDs count 1..65535. Packet delay follows SCPD. No resend.

## Same-PC streaming on Windows

Vendor SDKs often read images through a network filter driver at the adapter. Packets sent from the same PC are
looped back inside the IP stack and never reach that driver, so no frames arrive while control works. Disable
the driver for that adapter, use the SDK's socket transport, or run the simulator on another PC.

## Adding a feature

1. Add its register to `genicam.REG` (next free offset) and its node in `build_xml()`.
2. Give it a default in `server.DEFAULT_FEATURES` (floats also go in `genicam.FLOATS`, commands in
   `genicam.COMMANDS` and `SimulatorServer._command`).
3. Add a test in `tests/test_gige.py`; check the XML still parses (`test_gige_xml_is_served_from_the_first_url`).
