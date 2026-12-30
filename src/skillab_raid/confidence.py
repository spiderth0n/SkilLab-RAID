"""How sure RAID is that it has heard enough. A stopping heuristic, NOT the proficiency score.

The official numbers (scores and their confidence) come from the modulator, unchanged. This one only answers "should I ask
another question?". Each answer adds evidence to the dimensions its topic is about. Evidence is worth less the more there
is of it (1 - e^-x), which is why questions stop paying off somewhere past 25-30.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .bridge import dimensions
from .checklist import BRIDGE, SKILLS, STYLE, Topic

RATE = 0.80


@dataclass
class Confidence:
    evidence: dict[str, dict[str, float]] = field(default_factory=lambda: {p: dict.fromkeys(dimensions(), 0.0) for p in (STYLE, SKILLS)})

    @staticmethod
    def quality(text: str, found: int, skipped: bool) -> float:
        """0..1: how much this answer told us. Words help a little, something usable helps more."""
        if skipped:
            return 0.0
        return round(0.45 * min(1.0, len(text.split()) / 12) + (0.55 if found >= 2 else 0.4 if found else 0.0), 3)

    def add(self, topic: Topic, quality: float) -> None:
        for phase in ((STYLE, SKILLS) if topic.phase == BRIDGE else (topic.phase,)):
            for d, w in topic.dims.items():
                self.evidence[phase][d] += w * quality

    def of(self, phase: str) -> dict[str, float]:
        return {d: 1 - math.exp(-RATE * x) for d, x in self.evidence[phase].items()}

    def phase(self, phase: str) -> float:
        got = self.of(phase)
        return sum(got.values()) / len(got)

    def by_dimension(self) -> dict[str, float]:
        a, b = self.of(STYLE), self.of(SKILLS)
        return {d: round((a[d] + b[d]) / 2, 3) for d in a}

    @property
    def overall(self) -> float:
        return round((self.phase(STYLE) + self.phase(SKILLS)) / 2, 3)

    def gain(self, topic: Topic) -> float:
        """Expected rise if this topic gets a good answer: the topics that cover the weakest dimensions win."""
        total = 0.0
        for phase in ((STYLE, SKILLS) if topic.phase == BRIDGE else (topic.phase,)):
            for d, w in topic.dims.items():
                x = self.evidence[phase][d]
                total += math.exp(-RATE * x) - math.exp(-RATE * (x + w))
        return total
