"""Vendor profiles: how the TCP front end speaks to an app-side adapter written for one camera SDK.

The simulated camera itself is vendor-neutral: features use GenICam SFNC names, the GigE Vision front end
(:mod:`camera_simulator.gige`) follows the standard, and any GigE Vision client can use it. What differs between
SDKs is what an adapter expects over the TCP protocol:

* **error codes** in ``ok: false`` replies (Hikrobot ``MV_E_*``, GenTL ``GC_ERR_*``, ...);
* **integer values of enumeration features** (``TriggerSource`` "Software" is 7 in one SDK, something else in
  another). Requests may also send the symbol (``"Software"``), which works with every vendor.

Add a vendor: copy ``_template.py`` to ``<key>.py``, fill in ``VENDOR``. Files starting with ``_`` never load.
Pick it with ``--vendor <key>``, the window's Advanced card, or the profile key ``vendor``.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

DEFAULT = "hikrobot"

# Neutral error names the server uses; every vendor maps each one to its SDK's code.
ERRORS = ("handle", "support", "no_data", "property", "access_denied")

# Canonical enumeration values used inside the simulator (and in the GenICam XML of the GigE front end).
ENUMS: Dict[str, Dict[str, int]] = {
    "TriggerMode": {"Off": 0, "On": 1},
    "TriggerSource": {"Line0": 0, "Line1": 1, "Line2": 2, "Software": 7},
    "TriggerActivation": {"RisingEdge": 0, "FallingEdge": 1},
    "ExposureAuto": {"Off": 0, "Once": 1, "Continuous": 2},
    "GainAuto": {"Off": 0, "Once": 1, "Continuous": 2},
    "LineSelector": {"Line0": 0, "Line1": 1, "Line2": 2},
    "LineMode": {"Input": 0, "Output": 1, "Strobe": 8},
    "UserSetSelector": {"Default": 0, "UserSet1": 1, "UserSet2": 2, "UserSet3": 3},
    "UserSetDefault": {"Default": 0, "UserSet1": 1, "UserSet2": 2, "UserSet3": 3},
}


@dataclass(frozen=True)
class Vendor:
    key: str                     # file name and --vendor value
    label: str                   # shown in the window
    sdk: str                     # SDK the adapter wraps (documentation only)
    errors: Dict[str, int]       # every name in ERRORS -> that SDK's error code
    enums: Dict[str, Dict[str, int]] = field(default_factory=dict)  # feature -> symbol -> SDK value; missing = ENUMS

    def error(self, name: str) -> int:
        return int(self.errors[name])

    def _table(self, feature: str) -> Dict[str, int]:
        return self.enums.get(feature) or ENUMS.get(feature, {})

    def to_canonical(self, feature: str, value: Any) -> Any:
        """A value from the adapter (SDK integer or symbol) -> the simulator's canonical value."""
        canon = ENUMS.get(feature)
        if canon is None:
            return value
        if isinstance(value, str) and not value.lstrip("-").isdigit():
            if value not in canon:
                raise KeyError(f"{feature}: no entry '{value}'")
            return canon[value]
        by_value = {v: s for s, v in self._table(feature).items()}
        symbol = by_value.get(int(value))
        if symbol is None or symbol not in canon:
            raise KeyError(f"{feature}: no entry with value {value}")
        return canon[symbol]

    def from_canonical(self, feature: str, value: Any) -> Any:
        """The simulator's canonical value -> what this SDK's adapter expects."""
        canon = ENUMS.get(feature)
        if canon is None:
            return value
        symbol = self.symbol(feature, value)
        return self._table(feature).get(symbol, value) if symbol else value

    @staticmethod
    def symbol(feature: str, value: Any) -> str:
        """Symbol of a canonical enumeration value ('' for non-enumeration features)."""
        for s, v in ENUMS.get(feature, {}).items():
            if v == value:
                return s
        return ""


def _load() -> Dict[str, Vendor]:
    out: Dict[str, Vendor] = {}
    for path in sorted(Path(__file__).parent.glob("*.py")):
        if path.stem.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{path.stem}")
        vendor = getattr(module, "VENDOR", None)
        if isinstance(vendor, Vendor):
            missing = set(ERRORS) - set(vendor.errors)
            if missing:
                raise ValueError(f"vendor {vendor.key}: no error code for {sorted(missing)}")
            out[vendor.key] = vendor
    return out


_REGISTRY: Dict[str, Vendor] = {}


def all_vendors() -> Dict[str, Vendor]:
    if not _REGISTRY:
        _REGISTRY.update(_load())
    return _REGISTRY


def keys() -> List[str]:
    return list(all_vendors())


def get(key: str = DEFAULT) -> Vendor:
    vendors = all_vendors()
    if key not in vendors:
        raise KeyError(f"unknown vendor '{key}' (have: {', '.join(vendors)})")
    return vendors[key]
