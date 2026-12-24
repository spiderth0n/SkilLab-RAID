"""The base checklist: topics to cover, not questions to read out.

Each topic has an id, a phase, the style-signal kind it can feed (the modulator's own kinds), how much it says about each
proficiency dimension, and wordings. Wordings never assume a fact: no tool, habit or preference is named. The ones with a
{slot} are only used when an earlier answer fills it word for word.
"""

from __future__ import annotations

from dataclasses import dataclass

STYLE, SKILLS, BRIDGE = "style", "skills", "bridge"


@dataclass(frozen=True)
class Topic:
    id: str
    phase: str
    dims: dict[str, float]
    plain: tuple[str, ...]
    anchored: tuple[str, ...] = ()
    kind: str | None = None
    core: bool = False      # notes, marks, shorthand and records: the paper habits RAID exists for, so they go first


TOPICS: tuple[Topic, ...] = (
    # style: how they describe, name, mark up and decide
    Topic("explain-problem", STYLE, {"prompting": 1.0, "writing": 0.4}, (
        "When something goes wrong and you have to explain it to someone, how do you start?",
        "Think of the last problem you had to describe to another person. How did you put it?"), kind="prompting"),
    Topic("hand-over", STYLE, {"prompting": 1.0, "review": 0.3}, (
        "When you ask someone to do a job for you, what do you tell them first?",
        "If you had to hand one of your jobs to somebody new, what would you say to them?"),
        ("You said \"{quote}\". If you asked somebody new to do that, what would you tell them first?",), kind="prompting"),
    Topic("naming", STYLE, {"coding": 0.9, "architecture": 0.5}, (
        "When you want to find something again later, how do you name or label it?",
        "How do you decide what to call a piece of work, or how to label it?"), kind="naming"),
    Topic("shorthand", STYLE, {"coding": 0.6, "writing": 0.7}, (
        "Are there any short words, codes or nicknames you use that a newcomer would not understand? What do they mean?",
        "If a stranger read something you wrote for yourself, which words would they need explained?"), kind="naming", core=True),
    Topic("own-notes", STYLE, {"writing": 0.9, "review": 0.5}, (
        "If you write something down just for yourself, what goes in it and what do you leave out?",
        "What would a note you wrote only for yourself look like?"),
        ("You mentioned \"{tool}\". If you leave a note for yourself there, what goes in it?",), kind="comments", core=True),
    Topic("marking-up", STYLE, {"review": 0.9, "testing": 0.5}, (
        "If you mark things up as you read them, what marks do you make and what do they mean?",
        "When something on a page or a chart matters, how do you make it stand out, if you do?"), kind="comments", core=True),
    Topic("reporting-done", STYLE, {"writing": 0.9, "prompting": 0.4}, (
        "When a piece of work is finished, how do you tell people?",
        "What would your message say when a job is done?"), kind="commit_voice"),
    Topic("decision-order", STYLE, {"architecture": 1.0, "testing": 0.4}, (
        "When you have a decision to make, what do you look at first, and what comes after that?",
        "Think of a recent decision. What was the first thing you looked at, and what was next?"),
        ("You said \"{quote}\". When there is a choice to make in that, what do you look at first?",), kind="abstractions"),
    Topic("layout", STYLE, {"coding": 0.7, "architecture": 0.6, "writing": 0.3}, (
        "When you set out information for yourself, how do you arrange it?",
        "If I handed you a pile of facts, how would you lay them out so they made sense to you?"), kind="formatting"),
    Topic("doubt", STYLE, {"testing": 1.0, "review": 0.5}, (
        "When you are not sure about something, how do you say so?",
        "How do you decide that something is good enough?"), kind="test_style"),
    Topic("upset-plan", STYLE, {"testing": 0.7, "coding": 0.4, "architecture": 0.4}, (
        "When a plan falls apart, what do you do in the first few minutes?",
        "How do you react when something does not turn out the way you expected?"), kind="error_handling"),
    # skills: what they do each day, with what, and where they judge
    Topic("ordinary-day", SKILLS, {"architecture": 0.7, "coding": 0.5, "prompting": 0.4}, (
        "Walk me through an ordinary working day. What do you do first, and what comes next?",
        "What did you do on your last working day, from start to finish?")),
    Topic("what-they-use", SKILLS, {"coding": 1.0, "testing": 0.3}, (
        "What do you reach for to get your work done? Paper, a screen or a person all count.",
        "What would you have to pack if you had to work somewhere else tomorrow?"),
        ("You said \"{quote}\". What do you use for that?",)),
    Topic("records", SKILLS, {"coding": 0.7, "writing": 0.6}, (
        "If you keep records, where do they live and what do they look like?",
        "How do you keep track of what has been done and what has not?"),
        ("You mentioned \"{tool}\". What do you put in it, and how is it set out?",
         "Tell me more about \"{tool}\". What would I see if I looked at it?"), kind="formatting", core=True),
    Topic("same-every-time", SKILLS, {"architecture": 1.0, "coding": 0.5}, (
        "Is there a job you do the same way every time? What are the steps?",
        "What could you do with your eyes closed by now? Take me through it."),
        ("You said \"{quote}\". What are the steps, in order?",), kind="abstractions"),
    Topic("judgement-call", SKILLS, {"review": 1.0, "prompting": 0.5}, (
        "Tell me about a call you have to make yourself, where nobody gives you the answer. How do you decide?",
        "What do people come to you for because you just know?"),
        ("You said \"{quote}\". Which part of that takes judgement, and how do you judge it?",)),
    Topic("checking", SKILLS, {"testing": 1.0, "review": 0.5}, (
        "How do you make sure a piece of work is right before it leaves your hands?",
        "What do you check, and how, before you call something finished?"),
        ("You mentioned \"{tool}\". How do you know what is in there is right?",), kind="test_style"),
    Topic("looks-wrong", SKILLS, {"testing": 0.8, "review": 0.6, "coding": 0.3}, (
        "What do you do when a number or a detail looks wrong?",
        "Tell me about the last mistake you caught. What did you do about it?"), kind="error_handling"),
    Topic("written-for-others", SKILLS, {"writing": 1.0, "prompting": 0.4}, (
        "What do you write for other people as part of your work, if anything?",
        "When other people need something from you in writing, what does it look like?"), kind="commit_voice"),
    Topic("many-jobs", SKILLS, {"architecture": 0.8, "review": 0.4}, (
        "When several jobs are going at once, how do you stop them getting mixed up?",
        "How do you decide what to do next when everything is waiting?"), kind="abstractions"),
    Topic("asking-for-things", SKILLS, {"prompting": 1.0, "writing": 0.4}, (
        "When you need something from somebody else to do your work, how do you ask for it?",
        "How do you make sure people give you what you actually need?"), kind="prompting"),
    # bridge: connect how they talk with what they do
    Topic("term-meaning", BRIDGE, {"writing": 0.8, "coding": 0.8, "prompting": 0.4}, (
        "Which word in your work has a special meaning that outsiders get wrong?",),
        ("You used \"{term}\". What does it mean to you, and when do you use it?",), kind="naming"),
    Topic("helper-must-know", BRIDGE, {"prompting": 1.0, "review": 0.7}, (
        "If a helper did part of your work for you, what would they have to get right?",),
        ("You said \"{quote}\". If a helper did that for you, what would they have to get right?",), kind="prompting"),
    Topic("helper-check", BRIDGE, {"testing": 1.0, "review": 0.7}, (
        "If a helper finished a job for you, how would you check it?",),
        ("You said \"{quote}\". If somebody else did that, how would you check it?",), kind="test_style"),
    Topic("order-of-work", BRIDGE, {"architecture": 1.0, "coding": 0.5}, (
        "If you had to teach your work in one afternoon, what order would you teach it in?",),
        ("You mentioned \"{tool}\". Where does it come in the order of your work?",), kind="abstractions"),
    Topic("good-reply", BRIDGE, {"writing": 1.0, "prompting": 0.6}, (
        "When somebody answers a question of yours well, what does the answer look like?",), kind="formatting"),
    Topic("never-do", BRIDGE, {"review": 0.8, "testing": 0.8}, (
        "What should a helper never do in your work without asking you?",), kind="error_handling"),
    Topic("missed", BRIDGE, {d: 0.4 for d in ("prompting", "coding", "writing", "review", "testing", "architecture")}, (
        "What have I not asked about that matters in how you work?",
        "Is there anything about how you work that I should know and did not ask?")),
)

# Asked when an answer was too thin to learn from, or when two answers point different ways. Same rule: no assumed facts.
FOLLOW_UPS = ("Could you give me one real example of that, about this question: {ask}",
              "Take a recent case and tell me what happened. The question was: {ask}")
CONFLICT = "You said \"{first}\", and also \"{second}\". Which one is closer to how you normally work?"

BY_ID = {t.id: t for t in TOPICS}


def known_templates() -> set[str]:
    """Every wording a question may be built from. Anything else is not RAID's."""
    return {w for t in TOPICS for w in (*t.plain, *t.anchored)} | set(FOLLOW_UPS) | {CONFLICT}
