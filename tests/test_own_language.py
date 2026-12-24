"""The interview in the person's own language, with SkilLab-Lingo's lines and word lists."""

import os

import pytest

from skillab_raid import Interview, Service
from skillab_raid.hallucination_fix import fix
from skillab_raid.native import engine

if engine() is None:
    if os.environ.get("SKILLAB_RAID_REQUIRE_CHAIN"):
        pytest.fail("no SkilLab-Lingo", pytrace=False)
    pytest.skip("no SkilLab-Lingo (install it or set SKILLAB_LINGO_PATH)", allow_module_level=True)
le = engine().le

# yes, then what a shop owner says, whatever the question
SHOP = {
    "hi": ["हाँ जी", "पहले मैं तारीख लिखता हूँ, फिर ग्राहक का नाम लिखता हूँ।", "मैं हर ग्राहक के लिए बही में अलग पन्ना रखता हूँ।", "मैं लाल पेन से गोला बनाता हूँ।", "मैं रसीद से दो बार मिलाता हूँ और जोड़ता हूँ।",
           "मैं मालिक से पूछता नहीं, मैं रुकता हूँ।", "मेरी पत्नी कैलकुलेटर चलाती है।", "मैं छोटा संदेश भेजता हूँ कि काम तैयार है।", "मैं सूची बनाता हूँ और एक एक करके करता हूँ।"],
    "hi-Latn": ["haan ji", "pehle main date likhta hoon, phir customer ka naam likhta hoon.", "main har customer ke liye notebook mein alag page rakhta hoon.", "main red pen se circle banata hoon.",
                "main receipt se do baar check karta hoon.", "mera bhai calculator chalata hai.", "main chhota message bhejta hoon ki kaam ho gaya hai.", "main list banata hoon aur ek ek karke karta hoon."],
    "es": ["sí, claro", "Primero escribo la fecha y luego el nombre del cliente.", "Tengo una página separada para cada cliente en mi cuaderno.", "Hago un círculo en rojo con el bolígrafo.",
           "Comparo todo con el recibo dos veces.", "Mi hermana usa la calculadora.", "Mando un mensaje corto cuando el trabajo está terminado.", "Hago una lista y voy paso a paso."],
    "ta": ["ஆம், தொடங்கலாம்", "முதலில் தேதி எழுதுவேன், பிறகு வாடிக்கையாளர் பெயர் எழுதுவேன்.", "ஒவ்வொரு வாடிக்கையாளருக்கும் குறிப்பேட்டில் தனிப் பக்கம் வைத்திருக்கிறேன்.", "சிவப்பு பேனாவால் வட்டம் போடுவேன்.",
           "நான் கணிப்பான் பயன்படுத்தவில்லை.", "என் மனைவி கணக்கு எழுதுகிறார்.", "வேலை முடிந்ததும் சிறிய செய்தி அனுப்புவேன்.", "பட்டியல் போட்டு ஒவ்வொன்றாகச் செய்வேன்."],
    "bn": ["হ্যাঁ, শুরু করুন", "প্রথমে আমি তারিখ লিখি, তারপর গ্রাহকের নাম লিখি।", "আমি প্রত্যেক গ্রাহকের জন্য খাতায় আলাদা পাতা রাখি।", "আমি লাল কলম দিয়ে গোল দাগ দিই।",
           "আমি ক্যালকুলেটর ব্যবহার করি না।", "আমার ভাই হিসাব লেখে।", "কাজ শেষ হলে আমি ছোট বার্তা পাঠাই।", "আমি তালিকা বানাই আর একে একে কাজ করি।"],
    "ar": ["نعم، تفضل", "أولا أكتب التاريخ ثم أكتب اسم العميل.", "عندي صفحة منفصلة لكل عميل في الدفتر.", "أرسم دائرة حمراء بالقلم.", "أقارن المبلغ مع الإيصال مرتين.",
           "أخي يستخدم الآلة الحاسبة.", "أرسل رسالة قصيرة عندما ينتهي العمل.", "أكتب قائمة وأعمل خطوة خطوة."],
}
NOT_MINE = ["कैलकुलेटर", "calculator", "calculadora", "கணிப்பான்", "ক্যালকুলেটর", "الحاسبة"]


@pytest.fixture(autouse=True)
def _off(monkeypatch, tmp_path):
    monkeypatch.delenv("SKILLAB_LANGUAGE_ENGINE", raising=False)
    monkeypatch.setenv("SKILLAB_LANGUAGE_ENGINE_CONFIG", str(tmp_path / "le.json"))


def run(code, seed=4, **kw):
    iv = Interview(seed=seed, **kw)
    said = [iv.start()["say"]]
    lines = [SHOP[code][0], *SHOP[code][1:] * 5]
    for line in lines:
        if iv.done:
            break
        said.append(iv.answer(line)["say"])
    if not iv.done:
        said.append(iv.answer(le_stop(iv))["say"])
    return iv, said


def le_stop(iv):
    return iv.pack.say["stop"][0]


@pytest.mark.parametrize("code", SHOP)
def test_every_line_is_in_the_persons_language(code):
    iv, said = run(code, language=code)
    assert iv.state == "done" and len(iv.questions) >= 10
    for q in iv.questions:
        own = q["template"]
        assert le.detect(own)["code"] == code, own
    for line in (said[0], said[-1]):
        assert le.detect(line)["code"] == code, line
    assert iv.status()["language"] == code


@pytest.mark.parametrize("code", SHOP)
def test_nothing_is_invented(code):
    iv, _ = run(code, language=code)
    assert fix(iv.record())["verdict"] == "clean"
    for q in iv.questions:
        for s in q["slots"]:
            assert iv.answers[s["answer_id"]][s["start"]:s["end"]] == s["text"]
            assert not any(w in s["text"] for w in NOT_MINE)       # denied, or somebody else's
    seed = iv.seed()
    assert not any(w in " ".join(seed["personal_keywords"]) for w in NOT_MINE) and seed["raid"]["language"] == code
    for s in seed["signals"]:
        text = iv.answers[s["provenance"]["item_ref"].rsplit("/", 1)[-1]]
        assert text[s["meta"]["start"]:s["meta"]["end"]].strip()


@pytest.mark.parametrize("code", SHOP)
def test_native_answers_teach_something(code):
    # An answer only counts when it fits the question, and these answers ignore the question. So ask in several orders.
    found = [run(code, seed=n, language=code)[0].seed()["style_profile"]["traits"] for n in range(12)]
    assert sum(map(bool, found)) >= 3, found


def test_a_planted_keyword_is_quarantined():
    iv, _ = run("hi", language="Hindi")
    rec = iv.record()
    rec["seed"]["personal_keywords"].append("कैलकुलेटर")
    assert fix(rec)["verdict"] == "quarantined"


def test_it_follows_the_first_answer_only_when_the_engine_is_on(monkeypatch):
    assert Interview(seed=1)._listening is False
    monkeypatch.setenv("SKILLAB_LANGUAGE_ENGINE", "on")
    iv = Interview(seed=1)
    assert iv.start()["say"].endswith("You can answer in your own language.")
    assert le.detect(iv.answer("हाँ, शुरू करते हैं")["say"])["code"] == "hi"
    iv = Interview(seed=1)
    iv.start()
    assert le.detect(iv.answer("yes please, go ahead")["say"])["code"] == "en" and iv.pack is None


def test_no_and_skip_and_stop_in_hindi():
    iv = Interview(language="hi")
    iv.start()
    assert iv.answer("नहीं")["done"] and iv.state == "declined"
    iv = Interview(language="hi")
    iv.start()
    iv.answer("हाँ")
    iv.answer("पता नहीं")
    assert not iv.done and iv.pool == []
    assert iv.answer("बंद करें")["done"]


def test_ved_only_gets_a_native_line():
    svc = Service()
    first = svc.ved_turn(language="Hindi")
    assert set(first) == {"session_id", "say", "done"} and le.detect(first["say"])["code"] == "hi"
    assert le.detect(svc.ved_turn("हाँ", first["session_id"])["say"])["code"] == "hi"


def test_a_language_without_an_interview():
    with pytest.raises(ValueError, match="no interview"):
        Interview(language="ja")
