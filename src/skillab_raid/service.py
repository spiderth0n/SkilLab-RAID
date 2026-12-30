"""Sessions by id, shared by the HTTP API and the MCP server. In memory only: closing the program forgets every answer."""

from __future__ import annotations

import os
import threading
from collections import OrderedDict
from typing import Any

from .hallucination_fix import fix
from .interview import Interview
from .seed import deliver, save

MAX_SESSIONS = 100


class Service:
    def __init__(self, *, router_url: str | None = None, home: str | None = None, **interview: Any) -> None:
        self.router_url = router_url or os.environ.get("SKILLAB_RAID_ROUTER_URL") or ""
        self.home, self.options = home, interview
        self._all: OrderedDict[str, Interview] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, session_id: str) -> Interview:
        with self._lock:
            if session_id not in self._all:
                raise KeyError(f"no interview {session_id!r}: it was never started, or RAID was restarted")
            self._all.move_to_end(session_id)
            return self._all[session_id]

    def start(self, consent: bool = False, **options: Any) -> dict[str, Any]:
        iv = Interview(home=self.home, **{**self.options, **{k: v for k, v in options.items() if v is not None}})
        with self._lock:
            reply = iv.start(consent=consent)
            self._all[iv.id] = iv
            while len(self._all) > MAX_SESSIONS:
                self._all.popitem(last=False)
        return reply

    def answer(self, session_id: str, text: str) -> dict[str, Any]:
        with self._lock:
            iv = self.get(session_id)
            was_done = iv.done
            reply = iv.answer(text)
            if iv.state == "done" and not was_done:
                reply = {**reply, "handoff": self._hand_off(iv)}
            return reply

    def _hand_off(self, iv: Interview) -> dict[str, Any]:
        """Save the seed and, when a Router address is set, load it into the Router's review step."""
        out: dict[str, Any] = {"saved_to": str(save(iv)), "router": "not configured"}
        if self.router_url:
            try:
                deliver(iv.seed(), self.router_url)
                out["router"] = "loaded, waiting for review"
            except (OSError, ValueError) as exc:
                out["router"] = f"not loaded: {exc}"
        return out

    def ved_turn(self, text: str = "", session_id: str | None = None, language: str | None = None) -> dict[str, Any]:
        """The only door Ved uses. It gets a line to say and whether to stop: no checklist, no confidence, no topic."""
        reply = self.answer(session_id, text) if session_id else self.start(language=language)
        return {k: reply[k] for k in ("session_id", "say", "done")}

    def status(self, session_id: str) -> dict[str, Any]:
        return self.get(session_id).status()

    def seed(self, session_id: str) -> dict[str, Any]:
        return self.get(session_id).seed()

    def forget(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            self.get(session_id)
            del self._all[session_id]
        return {"forgotten": session_id, "note": "The answers are gone. A saved profile is removed with: python -m styletwin revoke raid-interview",
                "next_options": ["start a new interview"]}

    @staticmethod
    def check(record: dict[str, Any]) -> dict[str, Any]:
        return fix(record)
