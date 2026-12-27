"""Makes ``camera_simulator`` importable from a source checkout under any folder name (no install needed)."""
import importlib.util
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_launch = Path(__file__).resolve().parents[1] / "launch.py"
_spec = importlib.util.spec_from_file_location("_camsim_launch", _launch)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
_mod._register()
