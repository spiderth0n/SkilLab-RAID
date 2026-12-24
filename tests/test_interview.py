import random

import pytest

from skillab_raid import Interview, Service
from skillab_raid.bridge import styletwin
from skillab_raid.checklist import BRIDGE, SKILLS, STYLE, TOPICS, known_templates
from skillab_raid.questions import may_be_asked
from skillab_raid.seed import save


def run(says, **kw):
    iv = Interview(**kw)
    reply = iv.start(consent=True)
    while not iv.done:
        reply = iv.answer(says(reply["say"]))
    return iv


def test_stops_on_confidence_not_on_the_checklist(shop):
    for seed in range(12):
        iv = run(shop, seed=seed)
        assert iv.stop_reason == "confident" and iv.confidence.overall >= iv.threshold
        assert 15 <= len(iv.answers) <= 25 and len(iv.answers) < len(TOPICS)
        assert 7 <= iv.count[STYLE] <= 10 and 7 <= iv.count[SKILLS] <= 10 and iv.count[BRIDGE] >= 1
        assert iv.history == sorted(iv.history)


def test_paper_habits_are_always_covered(shop):
    core = {t.id for t in TOPICS if t.core}
    assert core == {"shorthand", "own-notes", "marking-up", "records"}
    for seed in range(12):
        assert core <= {q["topic"] for q in run(shop, seed=seed).questions}


def test_threshold_is_configurable(shop):
    assert len(run(shop, seed=1, threshold=0.5).answers) < len(run(shop, seed=1, threshold=0.88).answers)
    for bad in (0, 1, 2):
        with pytest.raises(ValueError):
            Interview(threshold=bad)
    with pytest.raises(ValueError):
        Interview(max_questions=31)


def test_thin_answers_hit_the_hard_cap():
    iv = run(lambda q: "It depends.", seed=2)
    assert len(iv.answers) == 30 and iv.stop_reason == "question limit" and iv.confidence.overall < iv.threshold


def test_somebody_who_skips_everything_is_let_go():
    iv = run(lambda q: "skip", seed=2)
    assert len(iv.answers) == 5 and iv.stop_reason == "nothing more to say" and iv.seed()["style_profile"]["traits"] == []


def test_every_session_has_its_own_questions(shop):
    lists = [tuple(q["text"] for q in run(shop, seed=s).questions) for s in range(6)]
    assert len(set(lists)) == 6
    # same choices of topics, different answers: different questions
    a = run(shop, seed=3)
    b = run(lambda q: "I check the whiteboard in the kitchen first, then I ask the chef what is missing today.", seed=3)
    assert [q["text"] for q in a.questions] != [q["text"] for q in b.questions]
    assert any("ledger" in q["text"] for q in a.questions) and not any("ledger" in q["text"] for q in b.questions)


def test_no_question_twice(shop):
    for says in (shop, lambda q: "It depends."):
        texts = [q["text"] for q in run(says, seed=4).questions]
        assert len(texts) == len(set(texts))


def test_permission_first():
    iv = Interview()
    assert "all right to begin" in iv.start()["say"] and iv.questions == []
    assert "all right" in iv.answer("what?")["say"]
    assert iv.answer("No, thank you")["done"] and iv.state == "declined"
    assert styletwin().capture.ConsentStore().records() == []
    iv = Interview()
    iv.start()
    assert not iv.answer("yes, why not")["done"] and iv.consent_id


def test_stop_and_silence(shop):
    iv = Interview(seed=1)
    first = iv.start(consent=True)["say"]
    assert iv.answer("  ")["say"].endswith(iv.questions[-1]["text"]) and not iv.answers
    iv.answer(shop(first))
    assert iv.answer("stop")["done"] and iv.stop_reason == "stopped by the person"
    assert iv.seed()["raid"]["answers"] == 1 and "already finished" in iv.answer("hello")["say"]


def test_two_answers_that_disagree_are_asked_about():
    asked = []
    for seed in range(8):
        iv = Interview(seed=seed)
        iv.start(consent=True)
        says = {"naming": "I put the date first on every box that comes in.", "shorthand": "I use short codes for the regulars who come in."}
        while not iv.done:
            iv.answer(says.get(iv.questions[-1]["topic"], "I look at what is due and I do that before the rest of it."))
        asked += [q for q in iv.questions if q["topic"] == "conflict-naming"]
    assert asked and all({s["answer_id"] for s in q["slots"]} <= set(q["after"]) for q in asked)
    assert any("date first" in q["text"] and "short codes" in q["text"] for q in asked)


def test_seed_is_the_modulators_own_shape(shop):
    jsonschema = pytest.importorskip("jsonschema")
    import json
    from pathlib import Path

    iv = run(shop, seed=5)
    seed = iv.seed()
    st = styletwin()
    schemas = Path(st.__file__).parents[1] / "docs" / "style-twin" / "schemas"
    for key, name in (("style_profile", "style-profile"), ("proficiency_vector", "proficiency-vector")):
        jsonschema.validate(seed[key], json.loads((schemas / f"{name}.schema.json").read_text(encoding="utf-8")))
    again = st.modulator.modulate(seed["signals"])
    assert again["proficiency_vector"] == seed["proficiency_vector"]      # RAID never touches the scoring
    assert again["style_profile"]["traits"] == seed["style_profile"]["traits"]
    assert "ledger" in seed["personal_keywords"] and seed["confidence_score"] == iv.confidence.overall
    assert seed["consent_ids"] == [iv.consent_id]


def test_answers_are_never_saved_and_revoke_deletes_the_seed(shop, home):
    iv = run(shop, seed=6)
    path = save(iv)
    saved = "\n".join(p.read_text(encoding="utf-8") for p in home.rglob("*.json"))
    assert path.is_file() and not any(a in saved for a in iv.answers.values())
    styletwin().capture.ConsentStore().revoke("raid-interview")
    assert not path.exists() and not list((home / "signals").glob("*.json"))


def test_secrets_are_removed_from_answers():
    iv = Interview(seed=1)
    iv.start(consent=True)
    fake = "gh" + "p_" + "a" * 36
    iv.answer(f"I keep {fake} in my notebook next to the till.")
    assert fake not in str(iv.record()) and "notebook" in str(iv.pool)


def test_wordings_are_only_from_the_checklist(shop):
    for seed in range(5):
        for says in (shop, lambda q: "It depends."):
            for q in run(says, seed=seed).questions:
                assert may_be_asked(known_templates(), q["template"]), q


def test_status_is_for_programs(shop):
    svc = Service(seed=1)
    r = svc.ved_turn()
    while not r["done"]:
        assert set(r) == {"session_id", "say", "done"}
        r = svc.ved_turn(shop(r["say"]) if "all right to begin" not in r["say"] else "yes", r["session_id"])
    assert svc.status(r["session_id"])["confidence"] >= 0.8
    svc.forget(r["session_id"])
    with pytest.raises(KeyError):
        svc.status(r["session_id"])


def test_random_people_never_break_it():
    words = "I we use keep not never the a boss Excel notebook ledger date first then \"runner\" SAP, . ! ? and but my maybe red twice".split()
    for seed in range(40):
        rng = random.Random(seed)
        iv = run(lambda q, r=rng: " ".join(r.choice(words) for _ in range(r.randint(1, 25))), seed=seed)
        iv.seed()
