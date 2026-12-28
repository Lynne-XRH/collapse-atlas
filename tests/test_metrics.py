"""Independent checks of algebra, resampling, failure cases and deterministic ties."""

import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from collapse_atlas.metrics import (
    basins,
    bootstrap_indices,
    hivemind_pair,
    lexical,
    paired_gap,
    summarize,
    vendi_score,
)


def _angles(degrees):
    theta = np.deg2rad(degrees)
    return np.column_stack([np.cos(theta), np.sin(theta)])


def test_unequal_masses_have_entropy_effective_rank():
    vectors = [[1, 0], [2, 0], [3, 0], [0, 1]]
    expected = np.exp(-0.75 * np.log(0.75) - 0.25 * np.log(0.25))
    result = summarize(vectors, ["x"] * 4, "en", n_boot=0)
    assert result["vendi_score"] == pytest.approx(expected)
    assert result["vs_ratio"] == pytest.approx((expected - 1) / 3)
    assert result["negative_mass"] == 0
    assert result["ci95"] == {}


def test_vendi_invariant_to_positive_rescaling_rotation_and_order():
    X = np.random.default_rng(42).normal(size=(7, 3))
    scaled = X * np.geomspace(1e-200, 1e200, num=7)[:, None]
    rotated = scaled[:, [1, 2, 0]] * [-1, 1, 1]
    assert vendi_score(rotated[::-1]) == pytest.approx(vendi_score(X))


def test_indefinite_clipped_cosine_is_repaired_and_reported():
    # Eight directions at 45-degree increments yield a circulant clipped matrix
    # with one strictly negative eigenvalue, 1 - sqrt(2).
    X = _angles(np.arange(0, 360, 45))
    result = summarize(X, ["x"] * 8, "en", n_boot=0)
    assert result["negative_mass"] == pytest.approx((np.sqrt(2) - 1) / 8)
    p = np.array([1, 1, 2, 2, 1 + np.sqrt(2)])
    p /= p.sum()
    assert result["vendi_score"] == pytest.approx(np.exp(-np.sum(p * np.log(p))))


def test_singleton_and_empty_vocabulary_do_not_generate_nan():
    result = summarize([[7]], ["the"], "en", n_boot=4)
    assert result["vendi_score"] == 1
    assert result["vs_ratio"] == 0
    assert result["ci95"]["vendi_score"] == [1.0, 1.0]
    assert result["medoid_indices"] == [0]
    assert result["token_count"] == result["pair_count"] == 0
    assert result["top_terms"] == result["top_phrases"] == []
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("X", [[], [1, 2], [[]], [[0, 0]], [[np.nan]], [[np.inf]]])
def test_invalid_embedding_rejected(X):
    with pytest.raises(ValueError):
        vendi_score(X)


def test_antipodes_use_clipped_vendi_and_unclipped_clustering():
    X = [[-1, 0], [1, 0]]
    assert vendi_score(X) == pytest.approx(2)
    assert basins(X, 1.5)["attractor_count"] == 2
    assert basins(X, 2.0)["attractor_count"] == 1


def test_average_link_breaks_single_link_chain_and_selects_actual_medoid():
    X = _angles([0, 30, 60])
    result = summarize(X, ["x"] * 3, "en", threshold=0.4, thresholds=[0.2, 0.1, 0.2], n_boot=0)
    assert result["medoid_indices"] == [1]
    assert [item["threshold"] for item in result["sensitivity"]] == [0.1, 0.2, 0.4]
    assert [item["attractor_count"] for item in result["sensitivity"]] == [3, 2, 1]


def test_basin_order_and_ties_use_earliest_member():
    X = np.eye(4)[[1, 2, 0, 0, 3, 0, 2]]
    result = basins(X, 0)
    assert result["basin_sizes"] == [3, 2, 1, 1]
    assert result["medoid_indices"] == [2, 1, 0, 4]
    assert result["labels"] == [2, 1, 0, 0, 3, 0, 1]
    assert result["top1_basin_share"] == 3 / 7
    assert result["top3_basin_share"] == 6 / 7


@pytest.mark.parametrize(
    ("lang", "texts", "word", "phrase", "d2"),
    [
        ("en", ["The ＢLUE bird. Blue bird!", "blue sky"], "blue", "blue bird", 2 / 3),
        ("zh", ["星轨表，星轨表。", "星轨的风铃"], "星轨", "星轨表", 1 / 2),
    ],
)
def test_frequency_concentration_has_known_closed_form(lang, texts, word, phrase, d2):
    result = lexical(texts, lang)
    assert result["token_count"] == 6
    assert result["gini"] == pytest.approx(2 / 9)  # observed counts are [1, 2, 3]
    assert result["distinct_1"] == 1 / 2
    assert result["distinct_2"] == d2
    assert result["top_terms"][0] == {"text": word, "count": 3}
    assert result["top_phrases"][0] == {"text": phrase, "count": 2}


def test_top_five_stable_and_phrases_never_cross_boundaries():
    result = lexical(["zenith in field: echo", "delta's", "briar", "amber"], "en")
    assert result["pair_count"] == 0
    assert [entry["text"] for entry in result["top_terms"]] == [
        "amber",
        "briar",
        "delta",
        "echo",
        "field",
    ]


def test_jieba_mode_is_explicit_even_if_installed(monkeypatch):
    def cut(token, *, HMM):
        assert not HMM
        return [token[:2], token[2:]]

    monkeypatch.setitem(sys.modules, "jieba", SimpleNamespace(cut=cut))
    texts = ["云团路由"]
    assert lexical(texts, "zh")["token_count"] == 3
    assert lexical(texts, "zh", tokenizer="jieba")["top_phrases"] == [
        {"text": "云团路由", "count": 1}
    ]
    monkeypatch.setitem(sys.modules, "jieba", None)
    with pytest.raises(ValueError, match="jieba"):
        lexical(texts, "zh", tokenizer="jieba")


def test_bootstrap_matches_brute_force_recomputation_for_every_group_measure():
    X = _angles([0, 13, 45, 104, 185, 280])
    texts = ["silver compass", "compass", "a", "green tea", "green", "green tea"]
    result = summarize(X, texts, "en", n_boot=41, seed=101)
    assert summarize(X, texts, "en", n_boot=41, seed=101) == result
    assert set(result["ci95"]) == {
        "vendi_score",
        "vs_ratio",
        "attractor_count",
        "top1_basin_share",
        "top3_basin_share",
        "gini",
        "distinct_1",
        "distinct_2",
    }
    rng = np.random.default_rng(101)
    draws = [
        summarize(X[idx], [texts[i] for i in idx], "en", n_boot=0)
        for idx in rng.integers(len(X), size=(41, len(X)))
    ]
    for key, ci in result["ci95"].items():
        expected = np.percentile([sample[key] for sample in draws], [2.5, 97.5])
        assert ci == pytest.approx(expected), key


def test_paired_bootstrap_preserves_the_joint_row_distribution():
    X = _angles([0, 0, 0, 110, 140, 190, 300])
    Y = _angles([1, 1, 70, 170, 190, 190, 200])
    result = paired_gap(X, Y, n_boot=71, seed=15)
    draws = np.random.default_rng(15).integers(7, size=(71, 7))
    gaps = [vendi_score(X[i]) - vendi_score(Y[i]) for i in draws]
    assert result["ci95"]["gap"] == pytest.approx(np.percentile(gaps, [2.5, 97.5]))
    null = paired_gap(X, X, n_boot=71, seed=15)
    assert null["ci95"]["gap"] == [0, 0]
    assert null["significant"] is False


def test_gap_sign_reference_and_disabled_inference():
    X = np.ones((10, 2))
    Y = np.eye(10)
    result = paired_gap(X, Y, n_boot=100)
    assert result["gap"] == pytest.approx(-9)
    assert result["relative_drop_pct"] == pytest.approx(90)
    assert result["significant"] is True
    json.dumps(result, allow_nan=False)
    reverse = paired_gap(Y, X, n_boot=0)
    assert reverse["relative_drop_pct"] == pytest.approx(-900)
    assert reverse["significant"] is None


def test_invalid_configuration_and_pairing_rejected():
    with pytest.raises(ValueError, match="aligned"):
        paired_gap([[1]], [[1], [2]])
    with pytest.raises(ValueError, match="one text"):
        summarize([[1]], [], "en")
    with pytest.raises(ValueError, match="lang"):
        lexical(["abc"], "fr")
    for threshold in (-1, 2.1, np.nan):
        with pytest.raises(ValueError, match="threshold"):
            basins([[1]], threshold)
    for args in [(0, 5, 1), (1, -1, 1), (2, True, 0), (3, 5, -1)]:
        with pytest.raises(ValueError):
            list(bootstrap_indices(*args))


def test_hivemind_pair_identical_and_orthogonal():
    a = np.array([[1.0, 0.0], [1.0, 0.0]])
    b = np.array([[0.0, 1.0], [0.0, 1.0]])
    same = hivemind_pair(a, a)
    assert same["mean_cosine"] == pytest.approx(1.0)
    assert same["centroid_cosine"] == pytest.approx(1.0)
    orth = hivemind_pair(a, b)
    assert orth["mean_cosine"] == pytest.approx(0.0)
    assert orth["centroid_cosine"] == pytest.approx(0.0)
