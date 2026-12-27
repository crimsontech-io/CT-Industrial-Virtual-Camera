"""Saved simulator profiles: one JSON file per profile, plus which one was used last.

A profile holds everything needed to start the simulator the same way again: source (folder / video / webcam /
stream), order, frame rate, device name and port, GigE mode, auto trigger, floating trigger window, and the
camera's memory (User Sets and the power-up set), which the app or MVS client saves with ``UserSetSave``.

Stored in ``%APPDATA%\\GigECameraSimulator`` (``~/.gige_camera_simulator`` elsewhere); the
``CAMSIM_HOME`` environment variable points it somewhere else (portable copy, tests).
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_NAME = "Default"

DEFAULTS: Dict[str, Any] = {
    "name": DEFAULT_NAME,
    "source": {"kind": "folder", "target": "", "order": "loop"},
    "fps": 5.0,
    "camera_name": "Simulator",
    "port": 5599,
    "vendor": "hikrobot",     # TCP protocol dialect: error codes / enum values (see vendors/)
    "gige": {"enabled": False, "ip": "", "width": 0, "height": 0},
    "trigger": {"auto": False, "auto_ms": 1000, "floating": False, "floating_pos": None},
    "user_sets": {},          # "UserSet1".. -> {feature: value}
    "user_set_default": 0,    # 0 = Default (factory), 1..3 = UserSet1..3 loaded at start
}


def home() -> Path:
    env = os.environ.get("CAMSIM_HOME")
    if env:
        base = Path(env)
    elif os.name == "nt" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / "GigECameraSimulator"
    else:
        base = Path.home() / ".gige_camera_simulator"
    (base / "profiles").mkdir(parents=True, exist_ok=True)
    return base


def _file(name: str) -> Path:
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name.strip()) or DEFAULT_NAME
    return home() / "profiles" / f"{safe}.json"


def merged(data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """``data`` over the defaults (missing keys filled, nested dicts merged one level)."""
    out = copy.deepcopy(DEFAULTS)
    for key, value in (data or {}).items():
        if isinstance(out.get(key), dict) and isinstance(value, dict) and key != "user_sets":
            out[key].update(value)
        else:
            out[key] = value
    return out


def list_profiles() -> List[str]:
    names = []
    for path in sorted((home() / "profiles").glob("*.json")):
        try:
            names.append(str(json.loads(path.read_text(encoding="utf-8")).get("name") or path.stem))
        except (OSError, ValueError):
            continue
    return names


def load(name: str) -> Dict[str, Any]:
    """The saved profile (merged over defaults); defaults named ``name`` if it does not exist or is unreadable."""
    try:
        data = json.loads(_file(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    profile = merged(data)
    profile["name"] = name
    return profile


def exists(name: str) -> bool:
    return _file(name).is_file()


def save(profile: Dict[str, Any]) -> Path:
    profile = merged(profile)
    path = _file(profile["name"])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    set_last(profile["name"])
    return path


def delete(name: str) -> None:
    try:
        _file(name).unlink()
    except FileNotFoundError:
        pass


def _settings_file() -> Path:
    return home() / "settings.json"


def last() -> str:
    try:
        name = json.loads(_settings_file().read_text(encoding="utf-8")).get("last_profile")
    except (OSError, ValueError):
        name = None
    return name if name and exists(name) else DEFAULT_NAME


def set_last(name: str) -> None:
    _settings_file().write_text(json.dumps({"last_profile": name}), encoding="utf-8")
