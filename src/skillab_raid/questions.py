"""Write the next question from the checklist and the answers so far. There is no fixed list and no question from nowhere.

Every question carries its source: the checklist topic, the wording it used and, for each quoted word, the answer and the
position it came from. The same check as the Hallucination Fix skill runs on each one before anybody hears it.
"""

from __future__ import annotations

import random
from typing import Any

from .checklist import CONFLICT, FOLLOW_UPS, Topic
from .hallucination_fix import (
    find_claimable,
    fix_question,
    render,
    taken_back,
    unsupported,
)


def _fill(template: str, pool: list[dict[str, Any]], used: set[str]) -> list[dict[str, Any]] | None:
    name = template[template.index("{") + 1:template.index("}")]
    fresh = [s for s in pool if s["slot"] == name and s["text"].lower() not in used]
    return [fresh[-1]] if fresh else None      # the most recent one: it is what the person just talked about


def build(topic: Topic, answers: dict[str, str], pool: list[dict[str, Any]], used: set[str], asked: set[str],
          rng: random.Random, number: int, rewriter: Any = None, follow_ups: tuple[str, ...] = FOLLOW_UPS) -> dict[str, Any]:
    live = [s for s in pool if find_claimable(answers[s["answer_id"]], s["text"]) and not taken_back(answers, s["answer_id"], s["text"])]
    options = [(t, got) for t in topic.anchored if (got := _fill(t, live, used)) is not None]
    plain = [t for t in topic.plain if t not in asked]
    if not options and not plain:
        plain = [f.replace("{ask}", t) for f in follow_ups for t in topic.plain if f.replace("{ask}", t) not in asked] or list(topic.plain)
    template, slots = rng.choice(options) if options else (rng.choice(plain), [])
    return _checked(topic.id, topic.phase, template, slots, rng.choice(plain or topic.plain), answers, number, rewriter)


def build_conflict(kind: str, phase: str, first: dict[str, Any], second: dict[str, Any], fallback: str,
                   answers: dict[str, str], number: int, wording: str = CONFLICT) -> dict[str, Any]:
    pair = [{**first, "slot": "first"}, {**second, "slot": "second"}]
    return _checked(f"conflict-{kind}", phase, wording, pair, fallback, answers, number, None)


def _checked(topic_id: str, phase: str, template: str, slots: list[dict[str, Any]], fallback: str, answers: dict[str, str],
             number: int, rewriter: Any) -> dict[str, Any]:
    q: dict[str, Any] = {"id": f"q{number}", "topic": topic_id, "phase": phase, "template": template, "slots": slots,
                         "text": render(template, slots), "fallback": fallback, "after": list(answers)}
    good, findings = fix_question(q, answers)
    q = good or {**q, "text": fallback, "template": fallback, "slots": []}
    q["fixes"] = len(findings)
    if rewriter is not None:
        new = rewriter(q["text"])
        flat = "you " + " ".join(new.replace("?", " ").replace(".", " ").replace("!", " ").split()) if new else ""
        if new and new.strip().endswith("?") and len(new.split()) <= 45 and not unsupported(flat, answers, q["text"]):
            # keep the checked wording next to the rewrite: it is the rewrite's only source
            q = {**{k: v for k, v in q.items() if k != "template"}, "text": new.strip(), "known": q["text"], "base_template": q["template"]}
        else:
            q["rewrite_rejected"] = True
    return q


def may_be_asked(templates: set[str], wording: str) -> bool:
    """True when a wording is RAID's own: from the checklist, or a follow-up around a checklist wording."""
    return wording in templates or any(wording == f.replace("{ask}", t) for f in FOLLOW_UPS for t in templates)
