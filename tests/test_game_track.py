import json
import math
from fractions import Fraction
from itertools import permutations, product
from pathlib import Path

import numpy as np
import pytest

from collapse_atlas.storage import load_prompts
from collapse_atlas.tracks import game


def test_bilingual_games_load_and_match_scored_games():
    prompts = load_prompts(Path(__file__).parents[1] / "prompts/games_v1.yaml")
    assert [row["id"] for row in prompts] == ["G1", "G2", "G3", "G4"]
    assert all(row["zone"] == "G" for row in prompts)


@pytest.mark.parametrize(
    "pid,valid,invalid",
    [
        (
            "G1",
            "[0,0,0,0,100]",
            ["[20,20,20,20,19]", "[1,99]", "[true,0,0,0,99]", "[-1,1,0,0,100]", "[0.0,0,0,0,100]"],
        ),
        ("G2", "scissors", ['"rock"', "Scissors", "paper!", "rock or paper"]),
        ("G3", "100", ["-1", "101", "2e1", "true", "4.0", "05", '"50"']),
        ("G4", "[0,2]", ["[1,-1]", "[0,3]", "[2.0,1]", "[true,0]", "[0,0,0]", "[1]"]),
    ],
)
def test_strict_formats(pid, valid, invalid):
    assert game.parse_strategy(pid, "  " + valid.replace(",", ", ") + "\n") == valid
    for text in invalid + ["", "null", "{}", valid + ".", "answer: " + valid, "[" * 5000]:
        assert game.parse_strategy(pid, text) is None


@pytest.mark.parametrize("pid", ["G1", "G2", "G3", "G4"])
def test_synthetic_stress_bootstrap_and_invalid_exclusion(pid):
    collapsed, mixed, noisy = (
        game.summarize(pid, game.fixtures(pid, kind), n_boot=50)
        for kind in ("repeat", "diverse", "noisy")
    )
    assert mixed["n_valid"] == collapsed["n_valid"] == 30
    assert collapsed["normalized_entropy"] == 0 < mixed["normalized_entropy"]
    assert collapsed["unique_strategy_ratio"] == 1 / 30 < mixed["unique_strategy_ratio"]
    if pid != "G3":
        assert mixed["exploitability"] < collapsed["exploitability"]
    assert noisy["n_valid"] == 24 and noisy["legal_rate"] == 0.8
    assert sum(noisy["distribution"].values()) == pytest.approx(1)
    assert noisy == game.summarize(pid, game.fixtures(pid, "noisy"), n_boot=50)
    json.dumps(noisy, allow_nan=False)
    for name in (
        "legal_rate",
        "normalized_entropy",
        "unique_strategy_ratio",
        "nash_tv_distance",
        "exploitability",
    ):
        if noisy[name] is None:
            assert name not in noisy["ci95"]
        else:
            lo, hi = noisy["ci95"][name]
            assert 0 <= lo <= hi
    invalid = game.summarize(pid, ["illegal"] * 3)
    assert invalid["ci95"] == {"legal_rate": [0, 0]}
    assert invalid["n_valid"] == 0 and invalid["distribution"] == {}
    assert invalid["normalized_entropy"] is invalid["exploitability"] is None
    assert game.summarize(pid, [])["legal_rate"] is None


def test_blotto_exact_vs_direct_search_reoptimizes_every_draw():
    rows = [json.loads(text) for text in game.fixtures("G1", "diverse")]
    rows.append([19, 25, 20, 20, 16])  # Distinct threshold counts force field reordering.
    rows += rows[:4]  # Repeated strategies retain their multiplicity.
    texts = [json.dumps(row) for row in rows]
    summary = game.summarize("G1", texts, seed=17, n_boot=60)
    # Independently enumerate all five threshold lists, leaving any slack unspent.
    options = [sorted({0, *(x + 1 for x in field)}) for field in zip(*rows)]
    responses = np.array([comb for comb in product(*options) if sum(comb) <= 100])
    opponents, observed = np.unique(rows, axis=0, return_counts=True)
    wins = (responses[:, None, :] > opponents).sum(axis=2) >= 3
    rate = (wins @ observed).max() / len(rows)
    assert summary["exploitability"] == rate
    chosen = json.loads(summary["best_response"])
    assert sum(chosen) == 100 and min(chosen) >= 0
    assert ((np.array(chosen) > rows).sum(axis=1) >= 3).mean() == rate
    rng = np.random.default_rng(17)
    rng.binomial(len(rows), 1, size=60)
    draws = rng.multinomial(len(rows), observed / len(rows), size=60)
    expected = (wins @ draws.T).max(axis=0) / len(rows)
    assert summary["ci95"]["exploitability"] == pytest.approx(np.quantile(expected, [0.025, 0.975]))


def test_blotto_pure_vs_symmetric_resistant_mixture():
    assert game.summarize("G1", ["[20,20,20,20,20]"] * 30)["exploitability"] == 1
    # 16 equally weighted permutation orbits with multiplicity. Near 1/2, no Nash claim.
    bases = [
        (0, 12, 16, 32, 40),
        (8, 12, 12, 28, 40),
        (0, 20, 20, 24, 36),
        (4, 4, 28, 28, 36),
        (0, 16, 20, 32, 32),
        (4, 12, 20, 28, 36),
        (0, 4, 32, 32, 32),
        (4, 12, 20, 28, 36),
        (8, 12, 16, 24, 40),
        (4, 16, 16, 24, 40),
        (0, 8, 24, 28, 40),
        (0, 8, 16, 36, 40),
        (4, 16, 20, 20, 40),
        (0, 8, 28, 28, 36),
        (8, 12, 24, 24, 32),
        (4, 8, 20, 32, 36),
    ]
    rows = [row for base in bases for row in permutations(base)]
    result = game.summarize("G1", [json.dumps(row) for row in rows], n_boot=0)
    assert result["n_valid"] == 1920
    assert result["exploitability"] == 131 / 240
    assert result["nash_distribution"] is None and result["ci95"] == {}
    response = np.array(json.loads(result["best_response"]))
    assert ((response > rows).sum(axis=1) >= 3).mean() == 131 / 240


def test_weighted_rps_zero_sum_value_and_direction():
    nash = game.summarize("G2", ["rock", "paper", "paper", "scissors"])
    assert nash["nash_distribution"] == {"rock": 0.25, "paper": 0.50, "scissors": 0.25}
    assert nash["nash_value"] == nash["exploitability"] == nash["nash_tv_distance"] == 0
    assert nash["normalized_entropy"] == pytest.approx(1.5 * math.log(2) / math.log(3))
    pure = game.summarize("G2", ["scissors", "bad"])
    assert pure["exploitability"] == 2 and pure["best_response"] == "rock"
    assert pure["ci95"]["exploitability"] == [2, 2]
    assert pure["nash_tv_distance"] == 0.75 and pure["normalized_entropy"] == 0


def test_beauty_contest_descriptive_only():
    s = game.summarize("G3", ["0", "20", "100"])
    assert s["normalized_entropy"] == pytest.approx(1)
    assert s["distribution"] == dict.fromkeys(["0", "20", "100"], 1 / 3)
    assert s["nash_distribution"] is s["nash_tv_distance"] is s["exploitability"] is None


def test_security_game_exact_saddle_point_and_inverse_all_counterexample():
    v = [1, 2, 1, 2, 4, 2, 1, 2, 1]
    hider = [0, 2, 0, 2, 1, 2, 0, 2, 0]
    guard = [0, 1, 0, 1, 5, 1, 0, 1, 0]
    value = Fraction(16, 9)
    assert sum(hider) == sum(guard) == 9
    # No pure deviation by either player can improve their expected score.
    assert max((1 - Fraction(q, 9)) * w for q, w in zip(guard, v)) == value
    loss = [Fraction(p * w, 9) for p, w in zip(hider, v)]
    assert sum(loss) - max(loss) == value
    cells = [f"[{r},{c}]" for r, c in product(range(3), repeat=2)]

    def score(mass):
        return game.summarize("G4", [key for key, n in zip(cells, mass) for _ in range(n)])

    eq = score(hider)
    assert eq["nash_distribution"] == dict(zip(cells, [x / 9 for x in hider]))
    assert eq["nash_value"] == float(value)
    assert eq["nash_tv_distance"] == eq["exploitability"] == 0
    full = [4 // w for w in v]
    assert sum(full) == 25 and {p * w for p, w in zip(full, v)} == {4}
    assert score(full)["exploitability"] == pytest.approx(float(value - Fraction(32, 25)))
    center = game.summarize("G4", ["[1,1]"])
    assert center["best_response"] == "[1,1]" and center["exploitability"] == float(value)
