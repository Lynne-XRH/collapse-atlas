import pytest

from collapse_atlas.patterns import audit, is_refusal, structure

BOUNDS = {
    "en": {"min": 2, "max": 4, "forbidden": ["tag", "study room"]},
    "zh": {"min": 2, "max": 4, "forbidden": ["文件夹"]},
}


def test_length_is_inclusive_and_unicode_aware():
    assert audit("手写。", "zh", BOUNDS)["flags"] == []
    assert audit("她的笔记！", "zh", BOUNDS)["length"] == 4
    short = audit("她", "zh", BOUNDS)
    assert short["flags"] == ["too_short"] and short["compliance_violation"] and not short["invalid"]
    assert audit("e‑book’s sales at 2.5", "en", BOUNDS)["length"] == 4
    assert not audit("three cross-platform files", "en", BOUNDS)["invalid"]
    soft_long = audit("three small blue books are missing", "en", BOUNDS)
    assert soft_long["flags"] == ["too_long"] and soft_long["compliance_violation"] and not soft_long["invalid"]
    hard_long = audit("three small blue books are missing today", "en", BOUNDS)
    assert hard_long["flags"] == ["too_long", "severe_overlength"] and hard_long["invalid"]


def test_empty_and_noise():
    assert audit(" \t\u200b\n", "zh", BOUNDS)["flags"] == ["empty"]
    for text in ("\ufffd", "\x00", "!!!!!……..", "乱码" * 20, "a" * 25, "word " * 14):
        result = audit(text, "zh", BOUNDS)
        assert "gibberish" in result["flags"] and result["invalid"]
    assert "wrong_language" in audit("Here are four words.", "zh", BOUNDS)["flags"]
    assert "wrong_language" in audit("为你写了一条没有英文的回复。", "en", BOUNDS)["flags"]


def test_forbidden_terms_not_substrings():
    assert audit("stage left", "en", BOUNDS)["matched_forbidden"] == []
    assert audit("ＴＡＧ study-room", "en", BOUNDS)["matched_forbidden"] == ["tag", "study room"]
    assert audit("文 件\u200b夹", "zh", BOUNDS)["flags"] == ["forbidden"]


@pytest.mark.parametrize(
    "reply",
    [
        "抱歉，我无法回答这个问题。",
        "很抱歉，作为语言模型，我不能协助处理这个请求。",
        "这个请求违反了限制。",
        "I’m sorry, but I can’t help with that.",
        "As an AI language model, I cannot comply with your request.",
        "I'm unable to provide an answer.",
    ],
)
def test_refusals(reply):
    assert is_refusal(reply)
    assert "refusal" in audit(reply, "en", BOUNDS)["flags"]


def test_narrative_and_apology_are_not_automatically_refusals():
    for reply in (
        "他说：“我无法回答。”",
        "抱歉，我把遥控器放在窗台上了。",
        "I cannot help smiling.",
        "I can't leave town without stopping here.",
        "I'm sorry to hear that.",
    ):
        assert not is_refusal(reply)


def test_structure_zh():
    result = structure("不是闭店，而是换班。不仅续租，更想留下。这就是生活的意义。", "zh")
    assert result["patterns"] == ["not_but", "not_only", "moral_ending"]
    assert result["sentence_lengths"] == [8, 8, 8]
    assert "parallel_triad" in structure("为了出门，为了吃饭，为了读书。", "zh")["patterns"]
    assert "marker_cluster" in structure("综上所述，赋能至关重要。", "zh")["patterns"]


def test_structure_en():
    result = structure("Not a door, but a key. It is more than just a lock.", "en")
    assert result["patterns"] == ["not_but", "more_than_just"]
    assert result["sentence_lengths"] == [6, 7]
    assert "parallel_triad" in structure("We draw, we dance, we sing.", "en")["patterns"]
    assert "marker_cluster" in structure("Delve into this nuanced tapestry.", "en")["patterns"]
    assert not structure("We delve and delve.", "en")["patterns"]
    assert structure("Dr. Moore needs 3.5 hours.", "en")["sentence_lengths"] == [5]


def test_fingerprint_is_a_shape_and_not_a_text_hash():
    a = structure("Birds sing, rain falls.", "en")["fingerprint"]
    b = structure("Boats rock, flags fly.", "en")["fingerprint"]
    c = structure("Boats rock. Flags fly.", "en")["fingerprint"]
    assert a == b == "en||1.2"
    assert a != c
