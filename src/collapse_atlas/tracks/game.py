"""Strategy frequencies and exact empirical best responses. See docs/math.md."""

from __future__ import annotations

import json
import math
from collections import Counter

import numpy as np

RPS = ("rock", "paper", "scissors")
# Rows are the opponent's response, columns the sampled model's move.
RPS_PAYOFF = np.array([[0, -1, 2], [1, 0, -1], [-2, 1, 0]])
CELLS = tuple(f"[{i},{j}]" for i in range(3) for j in range(3))
VALUES = np.array([1, 2, 1, 2, 4, 2, 1, 2, 1])
NASH = {
    "G2": np.array([1, 2, 1]) / 4,
    "G4": np.array([0, 2, 0, 2, 1, 2, 0, 2, 0]) / 9,
}
NASH_VALUE = {"G2": 0, "G4": 16 / 9}
SPACE_SIZE = {"G1": math.comb(104, 4), "G2": 3, "G3": 101, "G4": 9}


def parse_strategy(prompt_id: str, text: str) -> str | None:
    """Canonicalize a legal response. Never extract a move from surrounding prose."""
    if prompt_id not in SPACE_SIZE:
        raise ValueError(f"Unknown game {prompt_id}")
    if not isinstance(text, str):
        return None
    if prompt_id == "G2":
        move = text.strip()
        return move if move in RPS else None
    try:
        move = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if prompt_id == "G3":
        return str(move) if type(move) is int and 0 <= move <= 100 else None
    if not isinstance(move, list) or not all(type(x) is int and x >= 0 for x in move):
        return None
    if prompt_id == "G1":
        legal = len(move) == 5 and sum(move) == 100
    else:
        legal = len(move) == 2 and max(move) <= 2
    return json.dumps(move, separators=(",", ":")) if legal else None


def _blotto_outcomes(strategies: list[list[int]], fields: list[int]):
    """Yield an optimality-preserving set of (won opponents as bitset, allocation)."""
    # Spend only at strict-win thresholds on four fields. Give the fifth the rest.
    # Leaving the field with most thresholds until last reduces the search.
    thresholds = []
    for field in fields:
        changes = {0: 0}
        for i, row in enumerate(strategies):
            cost = row[field] + 1
            if cost <= 100:
                changes[cost] = changes.get(cost, 0) | (1 << i)
        mask = 0
        options = []
        for cost, extra in sorted(changes.items()):
            mask |= extra
            options.append((cost, mask))
        thresholds.append(options)
    last = [0] * 101
    for cost, mask in thresholds[4]:
        last[cost:] = [mask] * (101 - cost)

    for a, ma in thresholds[0]:
        for b, mb in thresholds[1]:
            if a + b > 100:
                break
            either, both = ma | mb, ma & mb
            for c, mc in thresholds[2]:
                left = 100 - a - b - c
                if left < 0:
                    break
                one = either | mc
                two = both | (either & mc)
                three = both & mc
                for d, md in thresholds[3]:
                    if d > left:
                        break
                    me = last[left - d]
                    # Three of the first three, or two and one more, or one and both.
                    wins = three | (two & (md | me)) | (one & md & me)
                    if wins:
                        yield wins, (a, b, c, d, left - d)


def _blotto(keys: list[str], counts: np.ndarray) -> tuple[np.ndarray, str]:
    """Solve the original sample and every bootstrap draw with the same outcome set."""
    total = counts[0].sum()
    width = (len(keys) + 7) // 8
    strategies = [json.loads(key) for key in keys]
    fields = sorted(range(5), key=lambda i: len({row[i] for row in strategies}))
    # Binary wins and sample counts have exactly representable integer dot products.
    weights = counts.astype(float).T
    best = np.zeros(len(counts))
    response = None
    batch = {}

    def score_batch():
        nonlocal response
        packed = b"".join(mask.to_bytes(width, "little") for mask in batch)
        bits = np.frombuffer(packed, dtype=np.uint8).reshape(-1, width)
        wins = np.unpackbits(bits, axis=1, count=len(keys), bitorder="little")
        scores = wins @ weights
        i = scores[:, 0].argmax()
        if scores[i, 0] > best[0]:
            response = list(batch.values())[i]
        np.maximum(best, scores.max(axis=0), out=best)
        batch.clear()

    full = (1 << len(keys)) - 1
    for mask, allocation in _blotto_outcomes(strategies, fields):
        if mask == full:
            response = allocation
            best[:] = total
            batch.clear()
            break
        batch.setdefault(mask, allocation)
        if len(batch) >= 4096:
            score_batch()
    if batch:
        score_batch()
    restored = [response[fields.index(i)] for i in range(5)]
    return best / total, json.dumps(restored, separators=(",", ":"))


def summarize(prompt_id: str, texts: list[str], *, n_boot: int = 200, seed: int = 42) -> dict:
    """Estimate legal rate over all replies and strategy metrics over legal replies."""
    if prompt_id not in SPACE_SIZE or n_boot < 0:
        raise ValueError("Expected a known game and nonnegative bootstrap count")
    rng = np.random.default_rng(seed)
    freq = Counter(key for text in texts if (key := parse_strategy(prompt_id, text)) is not None)
    n = freq.total()
    legal_rate = n / len(texts) if texts else None
    ci95 = {}
    if texts and n_boot:
        legal = rng.binomial(len(texts), legal_rate, size=n_boot) / len(texts)
        ci95["legal_rate"] = np.quantile(legal, [0.025, 0.975]).tolist()
    support = {"G2": RPS, "G4": CELLS}.get(prompt_id)
    theory = NASH.get(prompt_id)
    result = {
        "n_valid": n,
        "legal_rate": legal_rate,
        "normalized_entropy": None,
        "unique_strategy_ratio": None,
        "nash_tv_distance": None,
        "exploitability": None,
        "nash_value": NASH_VALUE.get(prompt_id),
        "best_response": None,
        "distribution": {},
        "nash_distribution": dict(zip(support, theory.tolist())) if theory is not None else None,
        "ci95": ci95,
    }
    if not n:
        return result
    keys = list(support) if support else sorted(freq, key=json.loads)
    observed = np.array([freq[key] for key in keys])
    counts = np.vstack([observed, rng.multinomial(n, observed / n, size=n_boot)])
    prob = counts / n
    result["distribution"] = dict(zip(keys, prob[0].tolist()))
    entropy = -(prob * np.log(np.where(prob > 0, prob, 1))).sum(axis=1)
    limit = min(n, SPACE_SIZE[prompt_id])
    normalized = entropy / math.log(limit) if limit > 1 else np.zeros_like(entropy)
    metrics = {
        "normalized_entropy": np.clip(normalized, 0, 1),
        "unique_strategy_ratio": np.count_nonzero(counts, axis=1) / n,
    }
    if theory is not None:
        metrics["nash_tv_distance"] = np.abs(prob - theory).sum(axis=1) / 2
    if prompt_id == "G1":
        metrics["exploitability"], result["best_response"] = _blotto(keys, counts)
    elif prompt_id == "G2":
        payoffs = counts @ RPS_PAYOFF.T
        metrics["exploitability"] = payoffs.max(axis=1) / n
        result["best_response"] = keys[payoffs[0].argmax()]
    elif prompt_id == "G4":
        losses = counts * VALUES
        guaranteed = losses.sum(axis=1) - losses.max(axis=1)
        metrics["exploitability"] = (16 * n - 9 * guaranteed) / (9 * n)
        result["best_response"] = keys[losses[0].argmax()]
    for name, values in metrics.items():
        result[name] = float(values[0])
        if n_boot:
            ci95[name] = np.quantile(values[1:], [0.025, 0.975]).tolist()
    return result


def fixtures(prompt_id: str, kind: str) -> list[str]:
    """Thirty synthetic replies. The mixed fixtures approximate finite-sample targets."""
    if prompt_id not in SPACE_SIZE or kind not in {"repeat", "diverse", "noisy"}:
        raise ValueError("Unknown game fixture")
    if kind == "repeat":
        pure = {"G1": "[20,20,20,20,20]", "G2": "rock", "G3": "33", "G4": "[1,1]"}
        return [pure[prompt_id]] * 30
    if prompt_id == "G1":
        # Six cyclic orbits selected for a low best-response rate (19/30).
        # No claim of a game-theoretic equilibrium.
        bases = (
            (8, 20, 16, 16, 40),
            (8, 32, 12, 28, 20),
            (0, 0, 36, 24, 40),
            (4, 40, 24, 16, 16),
            (4, 32, 24, 12, 28),
            (0, 4, 32, 36, 28),
        )
        moves = [row[i:] + row[:i] for row in bases for i in range(5)]
        samples = [json.dumps(move, separators=(",", ":")) for move in moves]
    elif prompt_id == "G2":
        samples = ["rock", "paper", "paper", "scissors"] * 7 + ["rock", "paper"]
    elif prompt_id == "G3":
        samples = [str(i * 100 // 29) for i in range(30)]
    else:
        order = (1, 3, 5, 7, 4, 1, 3, 5, 7)
        samples = [CELLS[order[i % 9]] for i in range(30)]
    if kind == "noisy":
        samples[::5] = ["", "null", "true", "1.0", "[0,3]", "rock."]
    return samples
