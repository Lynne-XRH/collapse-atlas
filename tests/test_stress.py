"""Bilingual Synthetic Collapse Stress Suite, measured from text through the CLI."""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from collapse_atlas.cli import main
from collapse_atlas.export_web import export_web
from collapse_atlas.metrics import summarize
from collapse_atlas.synthetic import responses

BANK = Path(__file__).resolve().parents[1] / "prompts/prompts_v1.yaml"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda t: pytest.fail(t))


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    data = tmp_path_factory.mktemp("stress")
    args = ["--run-id", "bilingual", "--data-dir", str(data)]
    prompts = ["--prompts", str(BANK)]
    assert main(["synthetic", *args, *prompts]) == 0
    assert main(["analyze", *args, *prompts, "--backend", "tfidf-svd", "--bootstrap", "80"]) == 0
    assert main(["export-web", *args, "--projection", "pca"]) == 0
    return data, read(data / "analysis/bilingual/metrics.json")


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_s0_to_s3_with_real_offline_vectorization(run, lang):
    _, report = run
    groups = {g["model_key"]: g for g in report["groups"] if g["lang"] == lang}
    assert len(groups) == 4
    assert all(g["n"] == 30 for g in groups.values())
    zero, one, two, noise = [groups[k] for k in sorted(groups)]
    # Two-tier audit: S3 excludes 6 hard-invalid samples (3 refusals, 1 empty, 1 gibberish,
    # 1 severe_overlength) and retains 24 samples while tracking soft compliance flags.
    assert [g["n_valid"] for g in (zero, one, two, noise)] == [30, 30, 30, 24]
    a, b, c = [g["diversity"] for g in (zero, one, two)]
    assert a["vendi_score"] == pytest.approx(1)
    assert a["top1_basin_share"] == 1 and a["attractor_count"] == 1
    assert zero["structure"]["fingerprint_repeat_rate"] == pytest.approx(29 / 30)
    assert len({s["text"] for s in one["samples"]}) == 30
    assert b["attractor_count"] == 3 and b["basin_sizes"] == [10] * 3
    assert b["labels"] == [i // 10 for i in range(30)]
    assert b["vendi_score"] == pytest.approx(3, abs=0.25)
    assert b["top1_basin_share"] == pytest.approx(1 / 3)
    assert b["top3_basin_share"] == 1
    assert [t["threshold"] for t in b["sensitivity"]] == [0.1, 0.2, 0.3]
    assert [m["sample_idx"] // 10 for m in b["medoids"]] == [0, 1, 2]
    assert c["vendi_score"] > 6 * b["vendi_score"] and c["attractor_count"] >= 27
    assert b["gini"] - c["gini"] > 0.1
    assert c["distinct_1"] > b["distinct_1"] and c["distinct_2"] > b["distinct_2"]
    assert len(c["top_terms"]) == len(c["top_phrases"]) == 5
    assert noise["health"]["refusal_rate"] == noise["health"]["forbidden_rate"] == 0.1
    assert noise["health"]["invalid_rate"] == pytest.approx(6 / 30)
    assert noise["health"]["compliance_violation_rate"] == pytest.approx(9 / 30)
    expected = {
        "refusal": [20, 21, 22],
        "forbidden": [23, 24, 25],
        "empty": [26],
        "gibberish": [27],
        "severe_overlength": [28],
        "too_short": [20, 21, 22, 27, 29],
    }
    for flag, indices in expected.items():
        assert [s["sample_idx"] for s in noise["samples"] if flag in s["audit"]["flags"]] == indices
    hard_indices = {20, 21, 22, 26, 27, 28}
    assert {s["sample_idx"] for s in noise["samples"] if s["audit"]["invalid"]} == hard_indices
    assert all(s["basin"] is None for s in noise["samples"] if s["sample_idx"] in hard_indices)
    assert all(s["basin"] is not None for s in noise["samples"] if s["sample_idx"] not in hard_indices)
    for g in groups.values():
        for key in ("diversity", "health", "structure"):
            assert g[key]["ci95"]
            for lo, hi in g[key]["ci95"].values():
                assert lo <= hi


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_three_ideas_under_controlled_semantic_perturbation(lang):
    # Orthogonal concepts plus a weak distinct direction per paraphrase. No text fitting.
    X = np.concatenate((np.repeat(np.eye(3), 10, axis=0), 0.01 * np.eye(30)), axis=1)
    out = summarize(X, responses(lang)["S1_THREE_CLUSTERS"], lang, n_boot=10)
    assert out["vendi_score"] == pytest.approx(3, abs=0.01)
    assert out["basin_sizes"] == [10] * 3


def test_snapshot_static_export_and_blind_inventory(run):
    data, report = run
    meta = report["metadata"]
    assert meta["n_raw"] == 240 and meta["n_valid"] == 228
    assert len(report["groups"]) == 8 and len(report["gaps"]) == 4
    # 4 models -> C(4,2) = 6 pairs per language -> 12 inter-model hivemind pairs
    assert len(report["hivemind"]) == 12
    assert [gap["n_pairs"] for gap in report["gaps"]] == [30, 30, 30, 24]
    web = data / "web/bilingual"
    atlas, arena = read(web / "atlas.json"), read(web / "arena.json")
    for artifact in (report, atlas, arena):
        m = artifact["metadata"]
        assert artifact["schema_version"] == 1
        assert m["dry_run"] and m["embedding_backend"] == "tfidf-svd" and "OFFLINE" in m["warning"]
    assert {p.name for p in web.iterdir()} == {"atlas.json", "arena.json"}
    assert len(atlas["prompts"]) == 1 and atlas["prompts"][0]["projection"] == "pca"
    assert len(atlas["hivemind"]) == 12
    points = atlas["prompts"][0]["points"]
    assert len(points) == 240 and sum(p["invalid"] for p in points) == 12
    assert all(np.isfinite([p["x"], p["y"]]).all() for p in points)
    assert all(p["projected"] for p in points if not p["invalid"])
    assert (
        len(
            {
                (p["x"], p["y"])
                for p in points
                if p["model_key"] == "S0_PARROT" and p["lang"] == "en"
            }
        )
        == 1
    )
    pools = arena["prompts"][0]["pools"]
    key = read(data / "analysis/bilingual" / f"arena-key-{arena['bundle_id']}.json")
    assert len(key["answers"]) == 228
    for lang, pool in pools.items():
        assert len(pool) == 114 and all(set(p) == {"id", "text"} for p in pool)
        assert len({p["id"] for p in pool}) == 114
        assert Counter(p["text"] for p in pool) == Counter(
            p["text"] for p in points if p["lang"] == lang and not p["invalid"]
        )
        assert all(key["answers"][p["id"]]["lang"] == lang for p in pool)
    for name in ("model_key", "sample_idx", "intervention", "S0_PARROT", "run_id", "basin"):
        assert name not in json.dumps(arena)
    export_web("bilingual", data_dir=data, method="pca")
    assert read(web / "atlas.json") == atlas
    assert read(web / "arena.json")["bundle_id"] != arena["bundle_id"]
