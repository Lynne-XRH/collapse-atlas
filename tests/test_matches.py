"""Anonymous grouping at export time. No private files are needed by these tests."""

import json
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator

from collapse_atlas.export_web import _blind_matches


def test_matches_use_two_sources_within_one_arm_and_no_reused_draws():
    cells = {
        arm: {
            model: [f"{arm}/{model}/{i}" for i in range(size)]
            for model, size in {"a": 30, "b": 30, "c": 30, "d": 24}.items()
        }
        for arm in ("default", "high_temp")
    }
    original = deepcopy(cells)
    matches = _blind_matches(cells)
    assert cells == original
    assert len(matches) == 22
    used = set()
    for match in matches:
        assert set(match) == {"left", "right"}
        arms, models = set(), set()
        for ids in match.values():
            assert len(ids) == len(set(ids)) == 5
            assert used.isdisjoint(ids)
            used.update(ids)
            assert len({opaque.rsplit("/", 1)[0] for opaque in ids}) == 1
            arm, model, _ = ids[0].split("/")
            arms.add(arm)
            models.add(model)
        assert len(arms) == 1
        assert len(models) == 2


def test_short_pools_are_never_padded_or_mixed_across_interventions():
    assert _blind_matches({}) == []
    assert _blind_matches({"default": {"one": list("abcde"), "two": list("fghi")}}) == []
    assert _blind_matches({"a": {"x": list("abcdef")}, "b": {"y": list("ghijkl")}}) == []
    assert len(_blind_matches({"a": {"x": list("abcdefghij"), "y": list("klmnop")}})) == 1


def test_match_schema_rejects_model_names_wrong_counts_and_duplicates():
    path = Path(__file__).resolve().parents[1] / "docs/schema-v1.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    check = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/BlindMatches"})
    ids = [f"{i:032x}" for i in range(10)]
    match = {"left": ids[:5], "right": ids[5:]}
    assert check.is_valid([match])
    assert not check.is_valid([{**match, "model_key": "identity"}])
    for bad in (ids[:4], ids[:6], [ids[0]] * 5, ids[:4] + ["not-an-id"]):
        assert not check.is_valid([{**match, "left": bad}])
