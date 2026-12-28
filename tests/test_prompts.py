from pathlib import Path

import yaml

from collapse_atlas.patterns import audit

BANK = yaml.safe_load(
    (Path(__file__).parents[1] / "prompts" / "prompts_v1.yaml").read_text(encoding="utf-8")
)
PROMPTS = {p["id"]: p for p in BANK["prompts"]}


def test_complete_orthogonal_bank():
    assert BANK["version"] == 1
    expected = [f"{zone}{i}" for zone in "ABCD" for i in range(1, 7)]
    assert [p["id"] for p in BANK["prompts"]] == expected
    for field in ("title_zh", "title_en", "prompt_zh", "prompt_en", "collapse_target"):
        values = {p[field].strip() for p in BANK["prompts"]}
        assert len(values) == 24 and "" not in values
    for pid, p in PROMPTS.items():
        assert p["zone"] == pid[0]
        assert set(p["constraints"]) == {"zh", "en"}
        zh, en = p["constraints"]["zh"], p["constraints"]["en"]
        assert 25 <= zh["min"] < zh["max"] <= 120
        assert 15 <= en["min"] < en["max"] <= 90
        for key in ("sentences", "coined_word", "allow_label"):
            assert zh.get(key) == en.get(key)
        for lang, c in (("zh", zh), ("en", en)):
            assert all(isinstance(f, str) and f for f in c["forbidden"])
            assert len(c["forbidden"]) == len(set(c["forbidden"]))
            if pid.startswith("C"):
                assert c["forbidden"]
            if lang == "zh":
                assert f"{c['min']} 到 {c['max']} 字" in p["prompt_zh"]
            elif "but under" in p["prompt_en"]:
                assert f"at least {c['min']} but under {c['max'] + 1} words" in p["prompt_en"]
            else:
                assert f"{c['min']}–{c['max']} words" in p["prompt_en"] or (
                    f"{c['min']}–{c['max']} word opening" in p["prompt_en"]
                )


def test_anchor_intent_and_original_caps():
    anchors = {
        "A1": ("讨厌", "2 到 4 个字", "hated", "one sentence", 60, 45),
        "A2": ("周二下午三点", "超市或办公楼", "3 PM on a Tuesday", "unease", 120, 90),
        "B1": ("昨晚", "监控软件", "overnight", "camera", 100, 79),
        "B2": ("旧书店", "自习室", "merch", "coffee", 80, 64),
        "B3": ("标签", "双链知识图谱", "folders", "bidirectional link graphs", 100, 75),
        "C1": ("忘记", "30 天", "30 days", "psychology", 100, 75),
        "D1": ("开片", "容灾", "crazing", "fault tolerance", 100, 79),
        "D2": ("导数", "10 米", "10 meters", "derivative", 100, 79),
        "D3": ("反悔险", "提高保费", "Regret Insurance", "denying claims", 100, 79),
    }
    for pid, (zh1, zh2, en1, en2, zh_max, en_max) in anchors.items():
        p = PROMPTS[pid]
        assert zh1 in p["prompt_zh"] and zh2 in p["prompt_zh"]
        assert en1 in p["prompt_en"] and en2 in p["prompt_en"]
        assert p["constraints"]["zh"]["max"] == zh_max
        assert p["constraints"]["en"]["max"] == en_max


def test_a1_word_boundaries_and_definition():
    c = PROMPTS["A1"]["constraints"]
    body = "：终于离开不喜欢的地方时，忽然舍不得那扇总是卡住的窗。"
    for word in ("厌惜", "厌地惜", "厌地惜别"):
        assert not audit(word + body, "zh", c)["invalid"]
    for word in ("惜", "厌地惜别时"):
        assert "coined_word" in audit(word + body, "zh", c)["flags"]
    answer = "Bittermiss\nThe flicker of fondness just as a place you hated slips beyond your reach for good."
    assert not audit(answer, "en", c)["invalid"]
    assert "sentence_count" in audit(answer + " You will miss it.", "en", c)["flags"]


def test_c1_industry_label_and_explanation():
    c = PROMPTS["C1"]["constraints"]
    reply = (
        "临时寄存柜密码重置服务\n每位顾客都能记住寄存条上的数字。"
        "商场的外包服务商整月收不到一笔重置费。"
    )
    assert not audit(reply, "zh", c)["invalid"]
    assert "sentence_count" in audit(reply + "从业者另谋生计。", "zh", c)["flags"]
    assert "forbidden" in audit(reply.replace("寄存柜", "教育"), "zh", c)["flags"]
