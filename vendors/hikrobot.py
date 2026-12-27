"""Hikrobot MVS SDK (``MvCameraControl``): ``MV_E_*`` error codes; enumeration values match the canonical ones."""
from camera_simulator.vendors import Vendor

VENDOR = Vendor(
    key="hikrobot",
    label="Hikrobot MVS",
    sdk="Hikrobot MVS SDK (MvCameraControl)",
    errors={"handle": 0x80000000, "support": 0x80000001, "no_data": 0x80000007,
            "property": 0x80000103, "access_denied": 0x80000203},
)
