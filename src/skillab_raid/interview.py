"""One interview: ask, listen, keep track of confidence, stop when it is high enough.

    iv = Interview()
    print(iv.start()["say"])                 # asks for permission first
    while not iv.done:
        print(iv.answer(input("> "))["say"])
    seed = iv.seed()                          # what the style-twin modulator made of it, ready for the Router

Answers stay in memory. Only short labels, chosen keywords and scores are ever saved.
"""

from __future__ import annotations

import datetime as _dt
import random
import re
import secrets
from typing import Any

from . import answers as read
from . import native
from .bridge import dimensions, styletwin
from .checklist import BRIDGE, BY_ID, SKILLS, STYLE, TOPICS, Topic
from .confidence import Confidence
from .questions import CONFLICT, FOLLOW_UPS, build, build_conflict

THRESHOLD, HARD_CAP, PHASE_CAP, PHASE_TARGET, MAX_SKIPS = 0.80, 30, 10, 0.77, 5
SOURCE = "raid-interview"
HELLO = ("Hello. I would like to ask how you talk about your work and what you do each day, so that an assistant can work your way. "
         "It takes about twenty short answers. What you say stays on this machine, and only a short summary is kept. "
         "You can say skip or stop at any time. Is it all right to begin?")
YES = re.compile(r"\b(?:yes|yeah|yep|sure|ok(?:ay)?|go ahead|fine|begin|start|please do|all right|alright|of course)\b", re.I)
NO = re.compile(r"\b(?:no|nope|not|don'?t|later|never)\b", re.I)
LEADS = ("Thanks.", "Got it.", "Okay.", "I see.", "That helps.", "Understood.")


class Interview:
    def __init__(self, *, threshold: float = THRESHOLD, max_questions: int = HARD_CAP, seed: int | None = None, home: str | None = None,
                 rewriter: Any = None, language: str | None = None) -> None:
        if not 0 < threshold < 1:
            raise ValueError("threshold must be between 0 and 1")
        if not 1 <= max_questions <= HARD_CAP:
            raise ValueError(f"max_questions must be from 1 to {HARD_CAP}")
        self.pack = native.named(language)      # the person's language, when it is not English
        self._listening = self.pack is None and (language or "auto").strip().lower() == "auto" and native.switched_on(language)
        self.id = "raid-" + secrets.token_hex(5)
        self.threshold, self.max_questions, self.home, self.rewriter = threshold, max_questions, home, rewriter
        self.rng = random.Random(secrets.randbits(32) if seed is None else seed)
        self.confidence = Confidence()
        self.state = "new"              # new, consent, asking, done, declined
        self.stop_reason = ""
        self.phase = STYLE
        self.consent_id = ""
        self.questions: list[dict[str, Any]] = []
        self.answers: dict[str, str] = {}
        self.pool: list[dict[str, Any]] = []
        self.signals: list[dict[str, Any]] = []
        self.history: list[float] = []  # confidence after each answer
        self.count = {STYLE: 0, SKILLS: 0, BRIDGE: 0}
        self._topic: Topic | None = None
        self._used: set[str] = set()
        self._settled: set[str] = set()
        self._skips = 0
        self._seed: dict[str, Any] | None = None
        self.personal_data_checked: bool | None = None      # None until the first answer; False: PII Scrubber was not found

    # ------------------------------------------------------------------ talking
    @property
    def done(self) -> bool:
        return self.state in ("done", "declined")

    def start(self, consent: bool = False) -> dict[str, Any]:
        """Ask for permission, or begin at once when the caller already has it."""
        styletwin()                     # fail now, not after twenty answers
        hello = self._line("hello", HELLO + (" You can answer in your own language." if self._listening else ""))
        if self.state != "new":
            return self._reply(self.questions[-1]["text"] if self.questions else hello)
        self.state = "consent"
        return self._begin() if consent else self._reply(hello)

    def _line(self, key: str, english: str) -> str:
        return self.pack.say[key] if self.pack else english

    def _hear(self, text: str) -> None:
        """Move to the person's language at the first answer that shows it."""
        if self._listening and (pack := native.heard(text)):
            self.pack, self._listening = pack, False

    def _is(self, what: str, text: str, english: bool) -> bool:
        return english or bool(self.pack and getattr(self.pack, what)(text))

    def answer(self, text: str) -> dict[str, Any]:
        text = (text or "").strip()
        if self.state == "new":
            return self.start()
        if self.done:
            return self._reply(self._line("finished", "We have already finished.") + " " + self._closing())
        self._hear(text)
        stop, yes, no = self._is("stop", text, bool(read.STOP.match(text))), self._is("yes", text, bool(YES.search(text))), self._is("no", text, bool(NO.search(text)))
        if self.state == "consent":
            if stop or (no and not (yes if self.pack else YES.match(text))):
                self.state, self.stop_reason = "declined", "no permission"
                return self._reply(self._line("declined", "That is fine. I have not kept anything."))
            return self._begin() if yes else self._reply(self._line("sorry", "Sorry, I did not catch that. Is it all right to begin? Yes or no."))
        if not text:
            return self._reply(self._line("unheard", "I did not hear anything.") + " " + self.questions[-1]["text"])
        if stop:
            return self._finish("stopped by the person")
        self._learn(text)
        if self.confidence.overall >= self.threshold:
            return self._finish("confident")
        if len(self.answers) >= self.max_questions:
            return self._finish("question limit")
        if self._skips >= MAX_SKIPS:
            return self._finish("nothing more to say")
        return self._ask(self.rng.choice(self.pack.leads if self.pack else LEADS) + " ")

    def _begin(self) -> dict[str, Any]:
        rec = styletwin().capture.ConsentStore(self.home).grant(SOURCE, [f"session/{self.id}"], purpose="build my style profile from an interview")
        self.consent_id, self.state = rec.consent_id, "asking"
        return self._ask(self._line("good", "Good.") + " ")

    def _finish(self, reason: str) -> dict[str, Any]:
        self.state, self.stop_reason = "done", reason
        return self._reply(self._line("thanks", "Thank you, that is all I need.") + " " + self._closing())

    def _closing(self) -> str:
        if self.state == "declined":
            return self._line("nothing", "Nothing was kept.")
        return self._line("ready", "Your starting profile is ready. You can look at it, change anything in it, or have it deleted.")

    def _reply(self, say: str) -> dict[str, Any]:
        opts = {"consent": ["yes", "no"], "asking": ["answer in your own words", "say skip", "say stop"], "declined": ["start again another time"],
                "done": ["look at the profile and confirm it", "change a trait", "delete it: python -m styletwin revoke raid-interview"]}
        return {"session_id": self.id, "say": say, "done": self.done, "status": self.state, "next_options": opts.get(self.state, [])}

    # ------------------------------------------------------------------ learning
    def _learn(self, text: str) -> None:
        text, self.personal_data_checked = styletwin().capture.boundary.redact_personal(text)
        q, topic = self.questions[-1], self._topic
        assert topic is not None
        aid, skipped = f"a{len(self.answers) + 1}", self._is("skip", text, bool(read.SKIP.match(text)))
        self.answers[aid] = text
        self._skips = self._skips + 1 if skipped else 0
        q["answer_id"] = aid
        got = [] if skipped else read.slots(aid, text, self.pack)
        now = _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        sigs = [] if skipped else read.signals(topic.kind, aid, text, self.id, self.consent_id, now, self.pack)
        if topic.id.startswith("conflict-") and sigs:   # the person chose: older signals of that kind no longer count
            self.signals = [s for s in self.signals if s["kind"] != topic.kind]
        self.pool += got
        self.signals += sigs
        self.confidence.add(topic, Confidence.quality(text, len(got) + 2 * len(sigs), skipped))
        self.history.append(self.confidence.overall)
        self.count[topic.phase] += 1

    # ------------------------------------------------------------------ asking
    def _advance(self) -> None:
        for now, nxt in ((STYLE, SKILLS), (SKILLS, BRIDGE)):
            if self.phase == now and (self.confidence.phase(now) >= PHASE_TARGET or self.count[now] >= PHASE_CAP):
                self.phase = nxt

    def _conflict(self) -> dict[str, Any] | None:
        """Two answers of the same kind that point different ways, each with something to quote."""
        for kind in sorted({s["kind"] for s in self.signals} - self._settled):
            rows = [s for s in self.signals if s["kind"] == kind]
            quotes = {}
            for s in rows:
                aid = s["provenance"]["item_ref"].rsplit("/", 1)[-1]
                quote = next((p for p in self.pool if p["answer_id"] == aid and p["slot"] == "quote"), None)
                if quote:
                    quotes.setdefault(s["value"], quote)
            if len({s["value"] for s in rows}) >= 2 and len(quotes) >= 2:
                self._settled.add(kind)
                a, b = list(quotes.values())[:2]
                base = next(t for t in TOPICS if t.kind == kind)
                self._topic = Topic(f"conflict-{kind}", BRIDGE, base.dims, base.plain, kind=kind)
                return build_conflict(kind, BRIDGE, a, b, self._native(base).plain[-1], self.answers, len(self.questions) + 1,
                                      self.pack.conflict if self.pack else CONFLICT)
        return None

    def _native(self, topic: Topic) -> Topic:
        return native.topic(self.pack, topic) if self.pack else topic

    def _ask(self, lead: str) -> dict[str, Any]:
        self._advance()
        q = self._conflict() if self.phase == BRIDGE else None
        if q is None:
            asked = {x["topic"] for x in self.questions}
            left = [t for t in TOPICS if t.phase == self.phase and t.id not in asked]
            if not left:                # everything was asked once: go back to the topics that gave the least
                told = {s["provenance"]["item_ref"].rsplit("/", 1)[-1] for s in self.signals}
                thin = [BY_ID[x["topic"]] for x in self.questions if x["topic"] in BY_ID and x.get("answer_id") not in told]
                left = thin or list(TOPICS)
            live = {s["slot"] for s in self.pool if s["text"].lower() not in self._used}
            self._topic = max(left, key=lambda t: self.confidence.gain(t) * (1 + 0.3 * self.rng.random()) * (1.6 if t.core else 1)
                              * (1.2 if any("{" + n + "}" in a for a in t.anchored for n in live) else 1))
            wordings = {x.get("template") or x.get("base_template", "") for x in self.questions}
            q = build(self._native(self._topic), self.answers, self.pool, self._used, wordings, self.rng, len(self.questions) + 1, None if self.pack else self.rewriter,
                      self.pack.follow_ups if self.pack else FOLLOW_UPS)
        self._used |= {s["text"].lower() for s in q["slots"]}
        self.questions.append(q)
        return self._reply(lead + q["text"])

    # ------------------------------------------------------------------ results
    def status(self) -> dict[str, Any]:
        """For the program that runs RAID, not for the voice in front: Ved never gets this."""
        return {"session_id": self.id, "status": self.state, "phase": self.phase, "answers": len(self.answers), "by_phase": dict(self.count),
                "confidence": self.confidence.overall, "by_dimension": self.confidence.by_dimension(), "threshold": self.threshold,
                "language": self.pack.code if self.pack else "en", "stop_reason": self.stop_reason, "personal_data_checked": self.personal_data_checked, "note": "RAID's own stopping estimate, not the official proficiency score",
                "next_options": self._reply("")["next_options"]}

    def seed(self) -> dict[str, Any]:
        if self.state != "done":
            raise ValueError("the interview is not finished yet")
        if self._seed is None:
            from .seed import assemble
            self._seed = assemble(self)
        return self._seed

    def record(self) -> dict[str, Any]:
        """Questions, answers and seed for Hallucination Fix. It holds the raw answers, so it is never saved by RAID."""
        return {"answers": [{"id": k, "text": v} for k, v in self.answers.items()], "questions": self.questions, "rules": read.rule_table(self.pack),
                "seed": self.seed() if self.state == "done" else None}


__all__ = ["HARD_CAP", "THRESHOLD", "Interview", "dimensions"]
