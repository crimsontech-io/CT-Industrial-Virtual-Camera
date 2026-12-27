"""GenICam XML of the simulated GigE Vision camera, and its register addresses.

The SDK downloads this XML (bootstrap "First URL" -> device memory) and drives every feature
through the registers named here. Feature names follow the GenICam SFNC.
"""
from __future__ import annotations

from camera_simulator.vendors import ENUMS

XML_ADDRESS = 0x00100000  # where the XML lives in device memory
FEATURE_BASE = 0x00010000

# feature registers (4 bytes, big-endian; floats are IEEE-754 single)
REG = {
    "Width": FEATURE_BASE + 0x00,
    "Height": FEATURE_BASE + 0x04,
    "PixelFormat": FEATURE_BASE + 0x08,
    "PayloadSize": FEATURE_BASE + 0x0C,
    "AcquisitionMode": FEATURE_BASE + 0x10,
    "AcquisitionStart": FEATURE_BASE + 0x14,
    "AcquisitionStop": FEATURE_BASE + 0x18,
    "TriggerMode": FEATURE_BASE + 0x1C,
    "TriggerSource": FEATURE_BASE + 0x20,
    "TriggerSoftware": FEATURE_BASE + 0x24,
    "ExposureTime": FEATURE_BASE + 0x28,
    "Gain": FEATURE_BASE + 0x2C,
    "AcquisitionFrameRate": FEATURE_BASE + 0x30,
    "AcquisitionFrameRateEnable": FEATURE_BASE + 0x34,
    "ExposureAuto": FEATURE_BASE + 0x38,
    "LineSelector": FEATURE_BASE + 0x3C,
    "LineMode": FEATURE_BASE + 0x40,
    "LineTriggerSoftware": FEATURE_BASE + 0x44,
    "TLParamsLocked": FEATURE_BASE + 0x48,
    "OffsetX": FEATURE_BASE + 0x4C,
    "OffsetY": FEATURE_BASE + 0x50,
    "GainAuto": FEATURE_BASE + 0x54,
    "TriggerActivation": FEATURE_BASE + 0x58,
    "TriggerSelector": FEATURE_BASE + 0x5C,
    "UserSetSelector": FEATURE_BASE + 0x60,
    "UserSetLoad": FEATURE_BASE + 0x64,
    "UserSetSave": FEATURE_BASE + 0x68,
    "UserSetDefault": FEATURE_BASE + 0x6C,
}
FLOATS = {"ExposureTime", "Gain", "AcquisitionFrameRate"}
COMMANDS = {"AcquisitionStart", "AcquisitionStop", "TriggerSoftware", "LineTriggerSoftware", "UserSetLoad",
            "UserSetSave"}

PIXEL_RGB8 = 0x02180014
PIXEL_MONO8 = 0x01080001


def _reg(name: str, address: int, access: str = "RW", sign: str = "Unsigned") -> str:
    return (f'  <IntReg Name="{name}Reg">\n'
            f'    <Address>0x{address:08X}</Address>\n    <Length>4</Length>\n'
            f'    <AccessMode>{access}</AccessMode>\n    <pPort>Device</pPort>\n'
            f'    <Cachable>NoCache</Cachable>\n'
            f'    <Sign>{sign}</Sign>\n    <Endianess>BigEndian</Endianess>\n  </IntReg>\n')


def _freg(name: str, address: int) -> str:
    return (f'  <FloatReg Name="{name}Reg">\n'
            f'    <Address>0x{address:08X}</Address>\n    <Length>4</Length>\n'
            f'    <AccessMode>RW</AccessMode>\n    <pPort>Device</pPort>\n'
            f'    <Cachable>NoCache</Cachable>\n'
            f'    <Endianess>BigEndian</Endianess>\n  </FloatReg>\n')


def _int(name: str, access: str = "RW", lo: int = 0, hi: int = 0x7FFFFFFF, inc: int = 1) -> str:
    imposed = "\n    <ImposedAccessMode>RO</ImposedAccessMode>" if access == "RO" else ""
    return (f'  <Integer Name="{name}" NameSpace="Standard">{imposed}\n'
            f'    <pValue>{name}Reg</pValue>\n    <Min>{lo}</Min>\n    <Max>{hi}</Max>\n    <Inc>{inc}</Inc>\n'
            f'  </Integer>\n' + _reg(name, REG[name], access))


def _float(name: str, lo: float, hi: float, unit: str) -> str:
    return (f'  <Float Name="{name}" NameSpace="Standard">\n'
            f'    <pValue>{name}Reg</pValue>\n    <Min>{lo}</Min>\n    <Max>{hi}</Max>\n'
            f'    <Unit>{unit}</Unit>\n  </Float>\n' + _freg(name, REG[name]))


def _enum(name: str, entries, access: str = "RW") -> str:
    body = "".join(f'    <EnumEntry Name="{n}" NameSpace="Standard">\n      <Value>{v}</Value>\n    </EnumEntry>\n'
                   for n, v in entries)
    imposed = "\n    <ImposedAccessMode>RO</ImposedAccessMode>" if access == "RO" else ""
    return (f'  <Enumeration Name="{name}" NameSpace="Standard">{imposed}\n{body}'
            f'    <pValue>{name}Reg</pValue>\n  </Enumeration>\n' + _reg(name, REG[name], access))


def _command(name: str) -> str:
    return (f'  <Command Name="{name}" NameSpace="Standard">\n'
            f'    <pValue>{name}Reg</pValue>\n    <CommandValue>1</CommandValue>\n  </Command>\n'
            + _reg(name, REG[name], "WO"))


def _bool(name: str) -> str:
    return (f'  <Boolean Name="{name}" NameSpace="Standard">\n'
            f'    <pValue>{name}Reg</pValue>\n    <OnValue>1</OnValue>\n    <OffValue>0</OffValue>\n'
            f'  </Boolean>\n' + _reg(name, REG[name]))


def _masked(name: str, address: int, lsb: int, msb: int, access: str = "RW", lo: int = 0, hi: int = 0xFFFF,
            inc: int = 1) -> str:
    """Bits of a 32-bit big-endian register. GenApi numbers big-endian bits from the MSB: bit 31 = least significant."""
    return (f'  <Integer Name="{name}" NameSpace="Standard">\n    <pValue>{name}Reg</pValue>\n'
            f'    <Min>{lo}</Min>\n    <Max>{hi}</Max>\n    <Inc>{inc}</Inc>\n  </Integer>\n'
            f'  <MaskedIntReg Name="{name}Reg">\n    <Address>0x{address:08X}</Address>\n    <Length>4</Length>\n'
            f'    <AccessMode>{access}</AccessMode>\n    <pPort>Device</pPort>\n    <Cachable>NoCache</Cachable>\n'
            f'    <LSB>{lsb}</LSB>\n    <MSB>{msb}</MSB>\n    <Sign>Unsigned</Sign>\n'
            f'    <Endianess>BigEndian</Endianess>\n  </MaskedIntReg>\n')


def build_xml(model: str = "SIM-GEV", vendor: str = "Open Camera Simulator") -> str:
    v = vendor.replace(" ", "_")
    m = model.replace(" ", "_").replace("-", "_")
    categories = {
        "DeviceControl": ["DeviceUserID"],
        "ImageFormatControl": ["Width", "Height", "OffsetX", "OffsetY", "PixelFormat"],
        "AcquisitionControl": ["AcquisitionMode", "AcquisitionStart", "AcquisitionStop", "AcquisitionFrameRate",
                               "AcquisitionFrameRateEnable", "TriggerSelector", "TriggerMode", "TriggerSoftware",
                               "TriggerSource", "TriggerActivation", "ExposureTime", "ExposureAuto"],
        "AnalogControl": ["Gain", "GainAuto"],
        "DigitalIOControl": ["LineSelector", "LineMode", "LineTriggerSoftware"],
        "UserSetControl": ["UserSetSelector", "UserSetLoad", "UserSetSave", "UserSetDefault"],
        "TransportLayerControl": ["PayloadSize", "GevSCPSPacketSize", "GevSCPD", "GevTimestampTickFrequency",
                                  "TLParamsLocked"],
    }
    out = ['<?xml version="1.0" encoding="utf-8"?>\n',
           f'<RegisterDescription ModelName="{m}" VendorName="{v}" ToolTip="Crimson Cam Simulator" '
           'StandardNameSpace="GEV" SchemaMajorVersion="1" SchemaMinorVersion="1" SchemaSubMinorVersion="0" '
           'MajorVersion="1" MinorVersion="0" SubMinorVersion="0" '
           'ProductGuid="0F295025-F2D6-4071-80D9-EE6302A03C30" VersionGuid="0F295025-F2D6-4071-80D9-000000000001" '
           'xmlns="http://www.genicam.org/GenApi/Version_1_1" '
           'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
           'xsi:schemaLocation="http://www.genicam.org/GenApi/Version_1_1 '
           'http://www.genicam.org/GenApi/GenApiSchema_Version_1_1.xsd">\n']
    out.append('  <Category Name="Root" NameSpace="Standard">\n'
               + "".join(f"    <pFeature>{c}</pFeature>\n" for c in categories) + "  </Category>\n")
    for cat, feats in categories.items():
        out.append(f'  <Category Name="{cat}" NameSpace="Standard">\n'
                   + "".join(f"    <pFeature>{f}</pFeature>\n" for f in feats) + "  </Category>\n")
    out.append(_int("Width", "RO", 1, 16384))
    out.append(_int("Height", "RO", 1, 16384))
    out.append(_int("OffsetX", "RO", 0, 16384))
    out.append(_int("OffsetY", "RO", 0, 16384))
    out.append(_enum("PixelFormat", [("RGB8Packed", PIXEL_RGB8), ("Mono8", PIXEL_MONO8)]))
    out.append(_int("PayloadSize", "RO", 0, 0x7FFFFFFF))
    out.append(_enum("AcquisitionMode", [("SingleFrame", 0), ("MultiFrame", 1), ("Continuous", 2)]))
    out.append(_command("AcquisitionStart"))
    out.append(_command("AcquisitionStop"))
    out.append(_float("AcquisitionFrameRate", 0.1, 1000.0, "Hz"))
    out.append(_bool("AcquisitionFrameRateEnable"))
    out.append(_enum("TriggerSelector", [("FrameBurstStart", 6)]))
    out.append(_enum("TriggerMode", list(ENUMS["TriggerMode"].items())))
    out.append(_command("TriggerSoftware"))
    out.append(_enum("TriggerSource", list(ENUMS["TriggerSource"].items())))
    out.append(_enum("TriggerActivation", list(ENUMS["TriggerActivation"].items())))
    out.append(_float("ExposureTime", 15.0, 10000000.0, "us"))
    out.append(_enum("ExposureAuto", list(ENUMS["ExposureAuto"].items())))
    out.append(_float("Gain", 0.0, 24.0, "dB"))
    out.append(_enum("GainAuto", list(ENUMS["GainAuto"].items())))
    out.append(_enum("LineSelector", list(ENUMS["LineSelector"].items())))
    out.append(_enum("LineMode", list(ENUMS["LineMode"].items())))
    out.append(_command("LineTriggerSoftware"))
    out.append(_int("TLParamsLocked", "RW", 0, 1))
    user_sets = [("Default", 0), ("UserSet1", 1), ("UserSet2", 2), ("UserSet3", 3)]
    out.append(_enum("UserSetSelector", user_sets))
    out.append(_command("UserSetLoad"))
    out.append(_command("UserSetSave"))
    out.append(_enum("UserSetDefault", user_sets))
    # GigE Vision bootstrap registers
    out.append(_masked("GevSCPSPacketSize", 0x0D04, 31, 16, lo=576, hi=9000, inc=4))
    out.append('  <Integer Name="GevSCPD" NameSpace="Standard">\n    <pValue>GevSCPDReg</pValue>\n  </Integer>\n'
               '  <IntReg Name="GevSCPDReg">\n    <Address>0x00000D08</Address>\n    <Length>4</Length>\n'
               '    <AccessMode>RW</AccessMode>\n    <pPort>Device</pPort>\n    <Cachable>NoCache</Cachable>\n'
               '    <Sign>Unsigned</Sign>\n    <Endianess>BigEndian</Endianess>\n  </IntReg>\n')
    out.append('  <Integer Name="GevTimestampTickFrequency" NameSpace="Standard">\n'
               '    <pValue>GevTimestampTickFrequencyReg</pValue>\n  </Integer>\n'
               '  <IntReg Name="GevTimestampTickFrequencyReg">\n    <Address>0x0000093C</Address>\n'
               '    <Length>8</Length>\n    <AccessMode>RO</AccessMode>\n    <pPort>Device</pPort>\n'
               '    <Sign>Unsigned</Sign>\n    <Endianess>BigEndian</Endianess>\n  </IntReg>\n')
    out.append('  <StringReg Name="DeviceUserID" NameSpace="Standard">\n    <Address>0x000000E8</Address>\n'
               '    <Length>16</Length>\n    <AccessMode>RW</AccessMode>\n    <pPort>Device</pPort>\n'
               '  </StringReg>\n')
    out.append('  <Port Name="Device" NameSpace="Standard"/>\n')
    out.append("</RegisterDescription>\n")
    return "".join(out)
