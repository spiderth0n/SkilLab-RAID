"""Personal data said in an interview stops at the answer: not in a question, the seed, a saved file, a log or a provider's prompt."""

import json
import os
import random

import pytest

from skillab_raid import Interview
from skillab_raid.answers import slots
from skillab_raid.bridge import styletwin
from skillab_raid.hallucination_fix import fix
from skillab_raid.seed import save

EMAIL, PHONE, CARD = "maria.lopez@example.com", "+1 555-201-7788", "4111 1111 1111 1111"
PRIVATE = ("maria.lopez", "555-201", "4111 1111")


@pytest.fixture
def scrubber():
    if not styletwin().capture.boundary.redact_personal("x")[1]:
        if os.environ.get("SKILLAB_RAID_REQUIRE_CHAIN"):
            pytest.fail("PII Scrubber was not found")
        pytest.skip("PII Scrubber is not installed (it comes with SkilLab-Router or skills/)")


def talk(shop, seed=3):
    iv, rng = Interview(seed=seed), random.Random(seed)
    heard = [iv.start(consent=True)["say"]]
    while not iv.done:
        extra = rng.choice([f' I write to "{EMAIL}" about it.', f" I call them on {PHONE} when it is late.", f" I keep card {CARD} in my ledger."])
        heard.append(iv.answer(shop(heard[-1]) + extra)["say"])
    return iv, heard


def test_it_stops_at_the_answer(shop, home, scrubber):
    for seed in range(6):
        iv, heard = talk(shop, seed)
        everything = json.dumps([heard, iv.record(), iv.status()])
        assert not any(p in everything for p in PRIVATE)
        assert not any("[EMAIL_" in h or "[PHONE_" in h or "[CARD_" in h for h in heard)       # a placeholder is not quoted back
        assert "[EMAIL_1]" in json.dumps(iv.answers) and iv.status()["personal_data_checked"] is True
        assert fix(iv.record())["verdict"] == "clean"
    save(iv)
    files = [p for p in home.rglob("*") if p.is_file()]
    assert files and not any(x in p.read_text(encoding="utf-8", errors="ignore") for p in files for x in PRIVATE)


def test_placeholders_are_never_quoted():
    text = 'We call it a runner. I always send "[EMAIL_1]" the list, and then I ring [PHONE_1] about the order.'
    assert [s["text"] for s in slots("a1", text)] == ["runner", "We call it a runner"]


def test_a_missing_scrubber_is_said(shop, monkeypatch):
    monkeypatch.setattr(styletwin().capture.boundary, "_pii_scrubber", lambda: None)
    iv = Interview(seed=1)
    assert iv.status()["personal_data_checked"] is None
    iv.answer(shop(iv.start(consent=True)["say"]))
    assert iv.status()["personal_data_checked"] is False


def test_an_answer_sent_through_the_router(shop, scrubber, tmp_path, monkeypatch):
    if not os.environ.get("SKILLAB_RAID_REQUIRE_CHAIN"):
        pytest.importorskip("skillab_router")
    from skillab_router import Router, RouterConfig, auditlog
    from skillab_router.providers import FakeProvider
    from skillab_router.providers.base import Capabilities

    monkeypatch.setenv("SKILLAB_AUDIT_LOG", "on")
    monkeypatch.setenv("SKILLAB_AUDIT_LOG_DIR", str(tmp_path / "audit"))
    monkeypatch.setenv("SKILLAB_WATCH_CONFIG", str(tmp_path / "none.json"))

    class Elsewhere(FakeProvider):
        capabilities = Capabilities(json_mode=True)
        seen: list = []

        def complete(self, messages, max_tokens=1200, json_mode=False):
            self.seen.append(json.dumps(messages))
            return super().complete(messages, max_tokens, json_mode)

    iv, _ = talk(shop)
    router = Router(RouterConfig(persist_sessions=False), provider=Elsewhere())
    for said in (iv.answers["a1"], f"I write to {EMAIL} and ring {PHONE}."):       # scrubbed by RAID, and never seen by it
        router.route("Write a cold email from this: " + said, skill="cold-email", clarify=False)
    written = "".join(p.read_text(encoding="utf-8") for p in auditlog.log_dir().glob("*.jsonl"))
    assert Elsewhere.seen and written
    assert not any(p in written + "".join(Elsewhere.seen) for p in PRIVATE)
