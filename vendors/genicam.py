"""Generic GenICam GenTL: ``GC_ERR_*`` codes from the GenTL standard; for adapters built on any GenTL producer."""
from camera_simulator.vendors import Vendor

VENDOR = Vendor(
    key="genicam",
    label="GenICam GenTL (generic)",
    sdk="Any GenTL producer (GC_ERR_* codes)",
    errors={"handle": -1006, "support": -1003, "no_data": -1008, "property": -1009, "access_denied": -1005},
)
