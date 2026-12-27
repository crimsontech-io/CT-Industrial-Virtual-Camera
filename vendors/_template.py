"""Template for a vendor profile. Copy to ``<key>.py`` (no leading underscore) and fill in ``VENDOR``.

Contract:
* ``errors`` maps every name in ``camera_simulator.vendors.ERRORS`` to the SDK's error code
  (a missing name stops the simulator at start, so an adapter never gets a wrong code).
* ``enums`` lists only the enumeration features whose integer values differ from
  ``camera_simulator.vendors.ENUMS``; give every entry of such a feature, keyed by its GenICam symbol.
* Nothing else: the camera's behaviour and the GigE Vision front end are the same for every vendor.
"""
from camera_simulator.vendors import Vendor

VENDOR = Vendor(
    key="myvendor",
    label="My Vendor",
    sdk="My Vendor SDK",
    errors={"handle": -1, "support": -2, "no_data": -3, "property": -4, "access_denied": -5},
    enums={},  # e.g. {"TriggerSource": {"Line0": 0, "Line1": 1, "Line2": 2, "Software": 4}}
)
