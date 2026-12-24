"""hallucination_fix.py lives in three repos. When a sibling is there, the copies must be the same file."""

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OURS = ROOT / "src" / "skillab_raid" / "hallucination_fix.py"
SKILL = "skills/sentinel/meta/hallucination-fix/scripts/hallucination_fix.py"
ROUTER = "src/skillab_router/hallucination_fix.py"


@pytest.mark.parametrize("env, folders, inside", [
    ("SKILLAB_SKILLS_PATH", ("skills", "SKILLS", "SkilLab-SKILLS"), SKILL),
    ("SKILLAB_ROUTER_PATH", ("router", "Router", "SkilLab-Router"), ROUTER),
])
def test_same_script(env, folders, inside):
    places = [Path(os.environ[env])] if os.environ.get(env) else [ROOT.parent / f for f in folders]
    found = [p / inside for p in places if (p / inside).is_file()]
    if not found:
        if os.environ.get("SKILLAB_RAID_REQUIRE_CHAIN"):
            pytest.fail(f"no checkout for {env}")
        pytest.skip(f"no checkout (set {env})")
    assert found[0].read_text(encoding="utf-8") == OURS.read_text(encoding="utf-8")
