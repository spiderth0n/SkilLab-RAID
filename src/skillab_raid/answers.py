"""Read one answer: the words that can be quoted back, and the style signals it supports. Rules only, nothing inferred.

A signal is the style-twin's own StyleSignal (root SkilLab, styletwin/capture/signals.py) with a short label. The evidence
is a position in the answer, never a copy of it.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from .hallucination_fix import claimable, find_claimable

# kind -> label -> what the person has to say for the label to apply
RULES: dict[str, dict[str, str]] = {
    "naming": {
        "date-first-names": r"\b(?:date|day|month|year)\b[^.]{0,40}\b(?:first|front|start|then)\b|\b(?:start|begin)\w* with the (?:date|day|month|year)\b|\bby (?:date|month|year)\b",
        "client-first-names": r"\b(?:client|customer|patient|student|supplier|person|family|company)(?:'s)?(?: \w+)? names?\b|\bby (?:client|customer|patient|student|supplier)\b",
        "numbered-names": r"\bnumber(?:s|ed)?\b[^.]{0,30}\b(?:name|label|each|them|it|jobs?|files?)\b|\bjob numbers?\b",
        "abbreviated-names": r"\b(?:short|abbreviat\w+|initials?|codes?|shorthand|nicknames?|means|stands for)\b",
        "descriptive-names": r"\b(?:what it is|describ\w+|full name|plain words?|exactly what)\b",
    },
    "comments": {
        "symbol-marks": r"\b(?:circle|underline|highlight\w*|arrows?|stars?|ticks?|cross(?:es)?|colou?rs?|red|green|yellow|asterisks?|question marks?)\b",
        "short-notes": r"\b(?:short|quick|few words|one line|just the|brief|keywords?|bare)\b",
        "detailed-notes": r"\b(?:everything|details?|full|long|why|reasons?|whole story)\b",
    },
    "commit_voice": {
        "outcome-first": r"\b(?:done|finished|ready|sorted|result|total|bottom line)\b",
        "past-tense": r"\b(?:what i did|i (?:did|sent|finished|checked|fixed|made|changed))\b",
        "polite-letter": r"\b(?:dear|regards|thank|polite\w*|greet\w*|hope you)\b",
        "short-status": r"\b(?:short|quick|one line|brief|text|message)\b",
    },
    "error_handling": {
        "trace-to-source": r"\b(?:go back|trace|original|source|receipts?|look (?:it )?up|compare|recount|re-?check|from the top)\b",
        "stop-and-ask": r"\b(?:ask|call|phone|ring|check with|speak to)\b",
        "stop-first": r"\b(?:stop|pause|wait|hold|breathe|step back)\b",
        "fix-and-note": r"\b(?:fix|correct|cross (?:it )?out|write (?:it )?down|make a note)\b",
    },
    "abstractions": {
        "step-by-step": r"\b(?:first|then|next|after that|finally|steps?|in order)\b",
        "checklist-driven": r"\b(?:check ?list|to-?do|list|template|form|same way)\b",
        "kept-separate": r"\b(?:separate|each (?:client|customer|job|one)|own (?:folder|page|sheet|tab|box|file))\b",
        "deadline-first": r"\b(?:deadline|due|urgent\w*|soonest|today)\b",
        "big-picture-first": r"\b(?:big picture|overall|goal|whole thing|end result)\b",
    },
    "formatting": {
        "tables": r"\b(?:columns?|rows?|tables?|grid|spreadsheets?|sheets?|ledger)\b",
        "lists": r"\b(?:lists?|bullets?|one per line|lines?)\b",
        "colour-coded": r"\b(?:colou?r\w*|red|green|yellow)\b",
        "plain-paragraphs": r"\b(?:paragraphs?|sentences?|plain text|story)\b",
        "drawn": r"\b(?:draw\w*|sketch\w*|diagrams?|charts?|map)\b",
    },
    "test_style": {
        "recount": r"\b(?:add (?:it |them )?(?:up )?(?:again|twice)|twice|double[- ]?check\w*|recount|re-?read|again)\b",
        "second-person-review": r"\b(?:someone else|ask \w+ to (?:look|read|check)|second pair|other person)\b",
        "compare-to-source": r"\b(?:compare|against|match\w*|receipts?|original|statement)\b",
        "sample-checks": r"\b(?:a few|pick|sample|spot[- ]?check|random)\b",
        "gut-feel": r"\b(?:feel\w*|gut|just know|looks? right)\b",
    },
    "prompting": {
        "structured-with-constraints": r"\b(?:deadline|by when|due|exactly|must|limit\w*|budget|what i need|how much|background)\b",
        "example-led": r"\b(?:example|show (?:them|him|her)|last time|like this|sample)\b",
        "story-first": r"\b(?:what happened|from the beginning|story|start with what)\b",
        "short-plain": r"\b(?:short|straight|simple|just (?:say|ask|tell)|direct|to the point)\b",
    },
}
TOOLS = ("google sheets", "google docs", "spreadsheet", "spreadsheets", "excel", "notebook", "notebooks", "diary", "planner", "calendar", "ledger",
         "whiteboard", "clipboard", "sticky notes", "post-its", "index cards", "folders", "folder", "binder", "filing cabinet", "calculator",
         "whatsapp", "email", "outlook", "gmail", "word", "powerpoint", "quickbooks", "tally", "xero", "phone", "camera", "printer", "receipt book",
         "order book", "appointment book", "logbook", "log book", "chart", "charts", "map", "till", "sap", "notion", "trello", "forms", "invoice book")
_TOOL = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(t) for t in sorted(TOOLS, key=len, reverse=True)) + r")(?![\w-])", re.I)
_QUOTED = re.compile(r"[\"\u201c]([^\"\u201c\u201d]{2,30})[\"\u201d]")
_CAPS = re.compile(r"\b[A-Z][A-Z0-9]{1,5}\b")
_MEANS = re.compile(r"\b(?:we|i) (?:call (?:it|them|that|this)) (?:an? |the )?([a-z][\w-]{2,20})\b", re.I)
_NOT_TERM = {"OK", "AM", "PM", "TV", "USA", "UK", "II", "III", "ID", "PDF", "AI", "NO", "YES", "IT"}
_FILLER = {"it", "the", "that", "this", "them", "down", "what", "everything", "something", "yes", "no", "hello", "sorry", "thanks", "in", "on", "up",
           "their", "his", "her", "my", "our", "names", "name", "short"}
_FIRST_PERSON = re.compile(r"\b(?:I|we)\b(?!\s+(?:think|guess|suppose|mean|don|do not|am not|know|said)\b)[^.!?;,\n]{8,70}", re.I)
SKIP = re.compile(r"^\W*(?:skip|pass|next|no|none|nope|nothing|not really|i don'?t know|don'?t know|no idea|n/?a)\W*$", re.I)
STOP = re.compile(r"^\W*(?:stop|enough|that'?s enough|i'?m done|finish|quit|end|stop (?:here|now|please))\W*$", re.I)


# what the audit log and PII Scrubber leave in place of a secret or of personal data. It is never quoted back.
_PLACEHOLDER = re.compile(r"\[(?:REDACTED|[A-Z]+_\d+)\]")


def _slot(slot: str, answer_id: str, text: str, start: int, end: int) -> dict[str, Any]:
    return {"slot": slot, "text": text[start:end], "answer_id": answer_id, "start": start, "end": end}


def slots(answer_id: str, text: str, pack: Any = None) -> list[dict[str, Any]]:
    """What may be quoted back later: tools, own words and one short first-person clause."""
    out: list[dict[str, Any]] = []
    for m in _TOOL.finditer(text):
        if m.group().lower() == "word" and m.group() != "Word":
            continue
        if m.group().lower() in ("till", "forms", "map") and not re.search(r"\b(?:the|a|my|our|and)\s$", text[:m.start()], re.I):
            continue                # "I work till six" is not about a till
        if claimable(text, *m.span()) and find_claimable(text, m.group()):
            out.append(_slot("tool", answer_id, text, *m.span()))
    spans = [m.span(1) for m in _QUOTED.finditer(text)] + [m.span() for m in _CAPS.finditer(text) if m.group() not in _NOT_TERM]
    spans += [m.span(1) for m in _MEANS.finditer(text) if m.group(1).lower() not in _FILLER]
    if pack:
        out += [_slot("tool", answer_id, text, s, e) for s, e in pack.tools(text) if claimable(text, s, e)]
    tools = [(s["start"], s["end"]) for s in out]
    for s, e in dict.fromkeys(spans):
        if claimable(text, s, e) and not _PLACEHOLDER.search(text[s:e]) and len(text[s:e].split()) <= 3 and not any(a <= s < b for a, b in tools):
            out.append(_slot("term", answer_id, text, s, e))
    if pack:
        own = pack.quote(text)
        return out + ([_slot("quote", answer_id, text, *own)] if own and claimable(text, *own) else [])
    for m in _FIRST_PERSON.finditer(text):
        s, e = m.span()
        words = text[s:e].split()
        if len(words) > 12:
            e = s + len(" ".join(words[:12])) if text[s:e].startswith(" ".join(words[:12])) else e
            tail = re.search(r"\s+(?:and|or|the|a|an|to|of|in|on|with|for|my|then|so|because|if|when|who|that|by|before|after|from|until|but|which|where|is|at)$", text[s:e], re.I)
            e = s + tail.start() if tail else e
        if len(text[s:e].split()) >= 4 and '"' not in text[s:e] and claimable(text, s, e) and not _PLACEHOLDER.search(text[s:e]):
            out.append(_slot("quote", answer_id, text, s, len(text[:e].rstrip())))
            break
    return out


def signals(kind: str | None, answer_id: str, text: str, session_id: str, consent_id: str, at: str, pack: Any = None) -> list[dict[str, Any]]:
    """The one label with the most support in this answer, as a StyleSignal dict (at most one per answer)."""
    from .bridge import styletwin

    if not kind:
        return []
    hits = {}
    for label, rule in (_rules(pack) if pack else RULES)[kind].items():
        found = [m.span() for m in re.finditer(rule, text, re.I) if claimable(text, *m.span())]
        if found:
            hits[label] = found
    if not hits:
        return []
    best = max(hits, key=lambda k: len(hits[k]))        # a tie goes to the rule listed first
    start, end = hits[best][0]
    cap = styletwin().capture
    sig = cap.StyleSignal(kind=kind, value=best, weight=min(1.0, 0.6 + 0.1 * len(hits[best])),
                          provenance=cap.Provenance("raid-interview", f"session/{session_id}/{answer_id}", consent_id, at),
                          meta={"start": start, "end": end})
    return [sig.to_dict()]


@lru_cache(maxsize=16)
def _rules(pack: Any) -> dict[str, dict[str, str]]:
    return pack.rules(RULES)


def rule_table(pack: Any = None) -> dict[str, str]:
    """RULES in the flat form Hallucination Fix takes, so labels can be checked against their evidence again."""
    return {f"{k}:{v}": r for k, rows in (_rules(pack) if pack else RULES).items() for v, r in rows.items()}


__all__ = ["RULES", "SKIP", "STOP", "find_claimable", "rule_table", "signals", "slots"]
