# TCP protocol

The simulator always listens on `127.0.0.1:<port>` (default 5599, `--port`). It is meant for test code and for
app-side adapters that make the simulator look like a camera SDK. `client.py` implements it in Python.

## Framing

Every message, both directions:

| Bytes | Content |
| :--- | :--- |
| 4 | header length `n`, unsigned big-endian |
| `n` | JSON header, UTF-8 |
| `header.len` | raw payload (absent when `len` is 0) |

Requests carry `cmd`. Replies carry `ok` (bool) and, on failure, `code`: the error code of the selected vendor
profile (`--vendor`, default `hikrobot`). Hikrobot: `0x80000000` handle / not owner, `0x80000001` not supported,
`0x80000007` no data, `0x80000103` unknown feature or bad value, `0x80000203` access denied. Generic GenTL
(`genicam`): `-1006`, `-1003`, `-1008`, `-1009`, `-1005`.

One connection owns the camera after `open`; others may only send `info` and `line0`. Closing the
connection releases the camera.

## Commands

| `cmd` | Fields | Reply | Notes |
| :--- | :--- | :--- | :--- |
| `info` | | `name`, `serial`, `model`, `busy`, `vendor` | no ownership needed |
| `open` | | | fails with access denied when another connection owns it |
| `close` | | | releases ownership, stops grabbing |
| `start` / `stop` | | | start / stop acquisition |
| `set` | `name`, `value` | | any feature; see below |
| `get` | `name` | `value`, `symbol` (enum features) | unknown feature: vendor's "property" code |
| `command` | `name` | | `TriggerSoftware`, `LineTriggerSoftware`, `UserSetSave`, `UserSetLoad` |
| `grab` | `timeout_ms` | `w`, `h`, `n`, `name`, `pixel` + payload | payload: RGB8, row-major, `w*h*3` bytes; timeout: vendor's "no data" code |
| `line0` | `image` (optional path) | `accepted`, `mode`, `grabbing` | hardware trigger pulse; no ownership needed |

## Features

`TriggerMode` (0 off, 1 on), `TriggerSource` (0 Line0, 7 Software), `TriggerActivation`,
`AcquisitionFrameRate`, `AcquisitionFrameRateEnable`, `ExposureTime`, `ExposureAuto`, `Gain`, `GainAuto`,
`LineSelector`, `LineMode`, `UserSetSelector` (0 Default, 1-3 UserSet1-3), `UserSetDefault`. Other names are
stored and read back as given.

Enumeration values are the vendor profile's integers (the numbers above for `hikrobot` and `genicam`). Sending
the symbol instead (`"value": "Software"`) works with every vendor; an unknown symbol or value fails with the
"property" code.

## Example

```
-> 00 00 00 1b  {"cmd": "open", "len": 0}
<- 00 00 00 19  {"ok": true, "len": 0}
-> ...          {"cmd": "grab", "timeout_ms": 1000, "len": 0}
<- ...          {"ok": true, "w": 640, "h": 480, "n": 1, "name": "a.png", "pixel": "RGB8", "len": 921600} + 921600 bytes
```
