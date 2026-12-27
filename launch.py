"""Run the simulator from a source checkout, whatever the folder is called (used by the .bat launchers).

    python launch.py [window options]        python launch.py gige [headless options]
    python launch.py trigger [options]

Registers this folder as the ``camera_simulator`` package, then starts the chosen entry point. After
``pip install .`` use the ``camsim`` / ``camsim-headless`` commands instead.
"""
import importlib.util
import sys
from pathlib import Path

ENTRY = {"window": "camera_simulator.window", "gige": "camera_simulator.gige.__main__",
         "trigger": "camera_simulator.trigger"}


def _register() -> None:
    here = Path(__file__).resolve().parent
    sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != here]  # no top-level imports of our modules
    if "camera_simulator" in sys.modules:
        return
    spec = importlib.util.spec_from_file_location("camera_simulator", here / "__init__.py",
                                                  submodule_search_locations=[str(here)])
    module = importlib.util.module_from_spec(spec)
    sys.modules["camera_simulator"] = module
    spec.loader.exec_module(module)


def main() -> int:
    _register()
    args = sys.argv[1:]
    target = args.pop(0) if args and args[0] in ENTRY else "window"
    sys.argv = [f"camera_simulator {target}"] + args
    module = importlib.import_module(ENTRY[target])
    return module.main()


if __name__ == "__main__":
    sys.exit(main())
