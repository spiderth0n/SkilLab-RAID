"""Find the existing style-twin code (root SkilLab, styletwin/) and use it. RAID has no schema or modulator of its own.

Looked up in this order: an importable styletwin, $SKILLAB_ROOT, the parent folder (RAID as the root's raid/ submodule),
then a SkilLab checkout next to this one.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from types import ModuleType

HINT = ("RAID needs the style-twin modulator from the root SkilLab repo. Set SKILLAB_ROOT to a checkout of "
        "https://github.com/spiderth0n/SkilLab (branch SkilLabV1).")


class StyleTwinMissing(RuntimeError):
    pass


def _places() -> list[Path]:
    repo = Path(__file__).resolve().parents[2]
    env = os.environ.get("SKILLAB_ROOT")
    return [*([Path(env).expanduser()] if env else []), repo.parent, repo.parent / "SkilLab", repo.parent / "root"]


def styletwin() -> ModuleType:
    try:
        mod = importlib.import_module("styletwin")
    except ImportError:
        for p in _places():
            if (p / "styletwin" / "modulator" / "modulate.py").is_file():
                sys.path.append(str(p))
                importlib.invalidate_caches()
                break
        else:
            raise StyleTwinMissing(HINT) from None
        mod = importlib.import_module("styletwin")
    importlib.import_module("styletwin.capture")
    importlib.import_module("styletwin.modulator")
    return mod


def dimensions() -> tuple[str, ...]:
    return styletwin().modulator.DIMENSIONS
