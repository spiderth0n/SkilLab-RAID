import os

import pytest

os.environ.setdefault("SKILLAB_AUDIT_LOG", "off")

# A shop owner who has never used an AI. (words in the question, what they say)
SHOP = [
    ("ordinary working day|last working day", "First I open the till, then I check yesterday's total, after that I ring the suppliers and write the orders in my ledger."),
    ("how do you start|had to describe", "I start with what happened, then I say what I need and by when it is due."),
    ("name or label|call a piece of work", "I put the date first and then the customer name, so I can find it again in the box."),
    ("newcomer|which words would they need", "I write TBC when the supplier has not confirmed, and I call it a runner when somebody has not paid."),
    ("for yourself, what goes|only for yourself|note for yourself", "Just a few words and a number, I keep it short because I know the rest."),
    ("marks do you make|stand out", "I circle the odd ones in red and I put a tick when it is paid."),
    ("tell people|message say", "I send a short text that says it is ready and what the total is."),
    ("look at first|first thing you looked", "First I look at what is due today, then at who has waited longest, and then at the money."),
    ("arrange it|lay them out|set out", "I like columns, one row for each order, with the urgent ones at the top."),
    ("good enough|not sure", "I compare it with the receipts, and if it matches twice I let it go."),
    ("falls apart|not turn out", "I stop and I go back to the original order before I say anything to anybody."),
    ("reach for|pack if|use for that", "My ledger, a calculator, the phone and a pencil, nothing else really."),
    ("keep records|keep track|see if I looked", "In a paper ledger, one page for each customer, with columns for the date and the money."),
    ("same way every time|eyes closed|steps, in order", "Closing up. First I count the till, then I write the total, then I lock the money box."),
    ("nobody gives you|just know|takes judgement", "Whether to give credit. I look at how they paid last time and I decide from that."),
    ("leaves your hands|before you call|in there is right", "I add it up twice and compare it with the receipts before I give it to anybody."),
    ("looks wrong|last mistake", "I go back to the receipt and recount from the top until I find where it went off."),
    ("write for other people|in writing", "Short messages to customers that say what is ready and what they owe."),
    ("getting mixed up|everything is waiting", "Each customer has a separate page, and I do the one that is due soonest first."),
    ("how do you ask for it|give you what you actually", "I tell them exactly what I need, how much, and the deadline."),
    ("special meaning|what does it mean to you", "A runner means somebody who has not paid yet, we say it about nobody to their face."),
    ("helper|somebody else did", "They must compare it with the receipts twice and ask me before they change a price."),
    ("order would you teach|order of your work", "First the till, then the ledger, then the suppliers, in that order."),
    ("answers a question", "Short, with a list and the total on the last line."),
    ("closer to how you normally", "The first one, with the date first, then the customer name, and it is due that day."),
]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLAB_STYLETWIN_HOME", str(tmp_path / "twin"))
    monkeypatch.delenv("SKILLAB_STYLETWIN_STATE", raising=False)
    monkeypatch.delenv("SKILLAB_RAID_KEY", raising=False)
    monkeypatch.delenv("SKILLAB_RAID_ROUTER_URL", raising=False)
    return tmp_path / "twin"


def shop_says(question: str) -> str:
    """The last matching line wins on the question itself, after any quoted words."""
    import re

    bare = re.sub(r"\"[^\"]*\"", "", question)
    for pattern, reply in SHOP:
        if re.search(pattern, bare, re.I):
            return reply
    return "It depends on the day, but mostly I look at what is due and I do that before anything else."


@pytest.fixture
def shop():
    return shop_says
