"""Questions may only come from the checklist and from what the person said about themselves."""

import re

import pytest

from skillab_raid import Interview
from skillab_raid.answers import TOOLS, rule_table, slots
from skillab_raid.checklist import CONFLICT, FOLLOW_UPS, TOPICS
from skillab_raid.hallucination_fix import find_claimable, fix, fix_question, fix_seed
from skillab_raid.questions import build
from skillab_raid.rewrite import make_rewriter


def test_checklist_wordings_assume_no_tool():
    allowed = {"chart", "word"}     # "on a page or a chart", asked with "if you do"; "which word", not the program
    for t in TOPICS:
        for w in (*t.plain, *t.anchored, *FOLLOW_UPS, CONFLICT):
            named = {x for x in TOOLS if re.search(rf"\b{re.escape(x)}\b", w, re.I)}
            assert named <= allowed, (t.id, named)
            assert not re.search(r"\byou (?:always|never|usually|prefer|like|love|hate)\b", w, re.I), w
        for w in t.plain:
            assert "{" not in w and '"' not in w


def test_every_question_can_be_traced(shop):
    for seed in range(8):
        iv = Interview(seed=seed)
        r = iv.start(consent=True)
        while not iv.done:
            r = iv.answer(shop(r["say"]))
        rec = iv.record()
        rep = fix(rec, rule_table())
        assert rep["verdict"] == "clean", rep["findings"]
        for q in iv.questions:
            for s in q["slots"]:
                assert s["answer_id"] in q["after"]       # only answers given before the question
                assert iv.answers[s["answer_id"]][s["start"]:s["end"]] == s["text"]


@pytest.mark.parametrize("said, word, theirs", [
    ("I don't use Excel, Word or a calendar.", "Excel", False),
    ("I don't use Excel, Word or a calendar.", "calendar", False),
    ("My boss uses SAP, I use a notebook.", "SAP", False),
    ("My boss uses SAP, I use a notebook.", "notebook", True),
    ("Priya uses Tally for that.", "Tally", False),
    ("I keep a ledger. My lodger uses Excel.", "Excel", False),
    ("My ledger has columns for the money.", "ledger", True),
    ("Maybe I should use Excel.", "Excel", False),
    ("I used to keep a diary.", "diary", False),
    ("Not Excel but a ledger.", "ledger", True),
    ("I use a ledger instead of Excel.", "Excel", False),
    ("I use Excel. Actually no, I stopped using Excel.", "Excel", False),
])
def test_what_counts_as_theirs(said, word, theirs):
    assert bool(find_claimable(said, word)) is theirs
    assert (word.lower() in [s["text"].lower() for s in slots("a1", said) if s["slot"] == "tool"]) is theirs


def test_denied_and_other_peoples_tools_never_come_back():
    iv = Interview(seed=3)
    iv.start(consent=True)
    while not iv.done:
        iv.answer("My sister uses QuickBooks and I never use Excel, I write each order down by hand and then I check it.")
    assert not re.search("quickbooks|excel", " ".join(q["text"] for q in iv.questions), re.I)
    assert iv.seed()["personal_keywords"] == []


def test_a_tool_they_gave_up_is_dropped():
    iv = Interview(seed=3)
    iv.start(consent=True)
    iv.answer("I keep it all in Excel and I look at it each morning.")
    iv.answer("Actually I stopped using Excel last week.")
    n = len(iv.questions)
    while not iv.done:
        iv.answer("I count the money and then I go home for dinner.")
    assert not any("Excel" in q["text"] for q in iv.questions[n - 1:]) and "Excel" not in iv.seed()["personal_keywords"]


def test_an_invented_slot_falls_back_to_the_plain_question():
    a = {"a1": "I write orders in a notebook."}
    q = {"id": "q2", "template": "You mentioned \"{tool}\". What do you put in it?", "text": "You mentioned \"Excel\". What do you put in it?",
         "slots": [{"slot": "tool", "text": "Excel", "answer_id": "a1", "start": 18, "end": 26}], "fallback": "How do you keep track of what has been done?"}
    good, found = fix_question(q, a)
    assert good["text"] == q["fallback"] and good["slots"] == [] and found[0]["content"] == "Excel"
    assert fix_question({k: v for k, v in q.items() if k != "fallback"}, a)[0] is None
    # an extra word pushed in next to a real slot goes too
    ok = {**q, "slots": [{"slot": "tool", "text": "notebook", "answer_id": "a1", "start": 20, "end": 28}], "text": "You mentioned \"notebook\" and Salesforce. What do you put in it?"}
    assert fix_question(ok, a)[0]["text"] == "You mentioned \"notebook\". What do you put in it?"


def test_plain_sentences_are_enough():
    rep = fix({"answers": ["I use a notebook. My sister uses QuickBooks."],
               "questions": ["You mentioned a notebook. What do you write in it?", "How do you use QuickBooks?"],
               "seed": {"personal_keywords": ["notebook", "Salesforce"]}})
    assert [q["text"] for q in rep["questions"]] == ["You mentioned a notebook. What do you write in it?"]
    assert rep["seed"]["personal_keywords"] == ["notebook"] and rep["verdict"] == "quarantined"
    with pytest.raises(ValueError):
        fix({"answers": [3]})


def test_seed_with_invented_content_is_quarantined():
    from skillab_raid.answers import signals

    a = {"a1": "I put the date first on every box."}
    good = signals("naming", "a1", a["a1"], "s", "c", "")[0]
    bad = [{**good, "value": "client-first-names"}, {**good, "provenance": {**good["provenance"], "item_ref": "session/s/a9"}}, {**good, "meta": {}}]
    seed = {"signals": [good, *bad], "personal_keywords": ["box", "Salesforce"],
            "style_profile": {"traits": [{"kind": "naming", "value": "date-first-names"}, {"kind": "comments", "value": "short-notes"}]}}
    clean, found, held = fix_seed(seed, a, rule_table())
    assert clean["signals"] == [good] and clean["personal_keywords"] == ["box"] and len(clean["style_profile"]["traits"]) == 1
    assert len(held) == 5 and clean["needs_rebuild"] and all(f["action"] == "quarantined" for f in found)


class Model:
    def __init__(self, text):
        self.text = text

    def complete(self, messages, max_tokens=0):
        return self


@pytest.mark.parametrize("reply, kept", [
    ("How do you make sure your work is right before it leaves your hands?", True),
    ("How do you check your Excel formulas before they leave your hands?", False),
    ("You love spreadsheets, so how do you check them?", False),
    ("Here is the question.", False),
    ("", False),
])
def test_a_model_cannot_add_facts(reply, kept):
    import random

    topic = next(t for t in TOPICS if t.id == "checking")
    q = build(topic, {}, [], set(), {topic.plain[1]}, random.Random(0), 1, make_rewriter(Model(reply)))
    assert (q["text"] == reply) is kept
    assert kept or q["text"] == topic.plain[0]
