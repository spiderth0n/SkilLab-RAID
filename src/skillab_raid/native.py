"""The hook for the Language Engine (SkilLab-Lingo): RAID's interview in the person's own language.

The lines, the word lists and the check for "that is not about you" are SkilLab-Lingo's. RAID keeps the checklist, the
confidence and the stopping rule. It is opt-in: a language given by the caller, or SKILLAB_LANGUAGE_ENGINE=on.
"""

from __future__ import annotations

import importlib
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import hallucination_fix
from .checklist import Topic


def engine() -> Any | None:
    """SkilLab-Lingo, installed or checked out next to RAID (as root's lingo/ submodule), or None."""
    try:
        return importlib.import_module("skillab_lingo.interview")
    except ImportError:
        pass
    near = Path(__file__).resolve().parents[3]
    for p in ([Path(os.environ["SKILLAB_LINGO_PATH"]).expanduser()] if os.environ.get("SKILLAB_LINGO_PATH") else []) + [near / n for n in ("lingo", "Lingo", "SkilLab-Lingo")]:
        if (p / "src/skillab_lingo/interview.py").is_file():
            sys.path.append(str(p / "src"))
            importlib.invalidate_caches()
            for name in [m for m in sys.modules if m.split(".")[0] == "skillab_lingo"]:
                del sys.modules[name]
            try:
                return importlib.import_module("skillab_lingo.interview")
            except ImportError:
                return None
    return None


def switched_on(language: str | None) -> bool:
    if language:
        return True
    lingo = engine()
    return bool(lingo and lingo.le.load_config()["enabled"])


def named(language: str | None) -> Any | None:
    """The pack for a language the caller named. None for English and "auto"."""
    if not language or language.strip().lower() in ("auto", "en", "english"):
        return None
    lingo = engine()
    if lingo is None:
        raise ValueError("an interview in another language needs SkilLab-Lingo: https://github.com/spiderth0n/SkilLab-Lingo")
    return _use(lingo, lingo.le.language_code(language))


def heard(text: str) -> Any | None:
    """The pack for the language of this answer, or None when it is English, unclear or has no interview yet."""
    lingo = engine()
    code = lingo.le.detect(text)["code"] if lingo else None
    if code in getattr(lingo.le, "UNSUPPORTED", ()) if lingo else False:
        return None     # Bengali and Hinglish are recognized but not supported yet: the interview stays as it is
    return _use(lingo, code) if code in (lingo.languages() if lingo else ()) else None


def _use(lingo: Any, code: str) -> Any:
    hallucination_fix.NATIVE = lingo.denies
    return lingo.pack(code)


def topic(pack: Any, base: Topic) -> Topic:
    """The same topic with its wordings in the person's language."""
    plain, anchored = pack.wordings(base.id, base.anchored)
    return replace(base, plain=plain, anchored=anchored)
