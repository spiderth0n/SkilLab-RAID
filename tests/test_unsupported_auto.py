"""Bengali and Hinglish are recognized but not supported yet: an interview on auto does not move to them."""

import pytest

from skillab_raid import native

lingo = native.engine()


@pytest.mark.skipif(lingo is None, reason="SkilLab-Lingo not available")
@pytest.mark.parametrize("text", ["নমস্কার, আমি কোড লিখি।", "Hi, main code likhta hoon, mera kaam yahi hai."])
def test_unsupported_is_not_picked_on_auto(text):
    if not hasattr(lingo.le, "UNSUPPORTED"):
        pytest.skip("older Lingo")
    assert native.heard(text) is None


@pytest.mark.skipif(lingo is None, reason="SkilLab-Lingo not available")
def test_hindi_is_still_picked_on_auto():
    assert native.heard("मैं कोड लिखता हूँ और अपने ग्राहकों के लिए काम करता हूँ।") is not None
