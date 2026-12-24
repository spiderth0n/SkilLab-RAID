"""Merge: turn an interview into a seed profile by handing its signals to the existing modulator.

The style profile and proficiency vector are the modulator's own output. RAID adds two things next to them: the person's
own words under personal_keywords (the key the Router's Skimmer already reads) and its confidence_score.
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any

from . import answers as read
from .bridge import styletwin
from .hallucination_fix import fix_seed

MAX_KEYWORDS = 40


def keywords(pool: list[dict[str, Any]]) -> list[str]:
    """Tools and own terms in the order they came up, never whole sentences."""
    out: dict[str, str] = {}
    for s in pool:
        if s["slot"] in ("tool", "term"):
            out.setdefault(s["text"].lower(), s["text"])
    return list(out.values())[:MAX_KEYWORDS]


def assemble(iv: Any) -> dict[str, Any]:
    st = styletwin()
    rules = read.rule_table(iv.pack)
    raw = {"signals": iv.signals, "personal_keywords": keywords(iv.pool)}
    clean, findings, held = fix_seed(raw, iv.answers, rules)
    seed = {**st.modulator.modulate(clean["signals"]), "signals": clean["signals"], "personal_keywords": clean["personal_keywords"],
            "confidence_score": iv.confidence.overall}
    seed["status"] = "seed"
    seed["raid"] = {"session_id": iv.id, "answers": len(iv.answers), "by_phase": dict(iv.count), "stop_reason": iv.stop_reason,
                    "threshold": iv.threshold, "language": iv.pack.code if iv.pack else "en", "confidence_by_dimension": iv.confidence.by_dimension(),
                    "confidence_note": "RAID's stopping heuristic; the official figures are in proficiency_vector",
                    "hallucination_fix": {"findings": len(findings), "quarantined": len(held)}}
    _again, left, _ = fix_seed(seed, iv.answers, rules)
    if left:                            # should not happen: every trait comes from a checked signal
        raise RuntimeError("the seed profile holds something no answer supports: " + left[0]["content"])
    seed["next_options"] = ["Review it in the Router: skillab-router style-twin load --profile FILE", "Change a trait",
                            "Delete it and its signals: python -m styletwin revoke raid-interview"]
    return seed


def save(iv: Any, path: str | Path | None = None) -> Path:
    """Write the seed and register it, so revoking the consent deletes it. The raw answers are not written anywhere."""
    st = styletwin()
    from styletwin.capture import store

    seed = iv.seed()
    home = st.capture.ConsentStore(iv.home).home
    out = Path(path).expanduser() if path else Path(home) / "raid" / f"{iv.id}.json"
    store.store_signals(home, seed["signals"], [iv.consent_id])
    store.atomic_write_json(out, seed)
    store.register_profile(home, out, seed["style_profile"]["profile_id"], [iv.consent_id])
    return out


def deliver(seed: dict[str, Any], router_url: str) -> dict[str, Any]:
    """Load the seed into a running Router's review step. The Router's key is read from its own env var, never stored."""
    if not router_url.startswith(("http://", "https://")):
        raise ValueError("the Router address must start with http:// or https://")
    headers = {"Content-Type": "application/json"}
    if os.environ.get("SKILLAB_ROUTER_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["SKILLAB_ROUTER_KEY"]
    req = urllib.request.Request(router_url.rstrip("/") + "/v1/style-twin/profile", data=json.dumps(seed).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - scheme checked above
        return json.loads(r.read().decode("utf-8"))
