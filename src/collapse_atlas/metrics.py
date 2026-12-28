"""Reproducible group and paired statistics. See docs/math.md for estimands and caveats."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from numbers import Integral

import numpy as np
from numpy.typing import ArrayLike
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform


def bootstrap_indices(n: int, n_boot: int, seed: int) -> Iterator[np.ndarray]:
    """Resample responses, preserving all information attached to a given row."""
    for name, number, lower in (("n", n, 1), ("n_boot", n_boot, 0), ("seed", seed, 0)):
        if isinstance(number, bool) or not isinstance(number, Integral) or number < lower:
            raise ValueError(f"{name} must be an integer >= {lower}")
    rng = np.random.default_rng(seed)
    for _ in range(n_boot):
        yield rng.integers(n, size=n)


def percentile_ci(values: Sequence[float]) -> list[float]:
    """Two-sided 95% percentile interval with linear interpolation."""
    return np.quantile(values, [0.025, 0.975], method="linear").tolist()


def _cosine(X: ArrayLike) -> np.ndarray:
    rows = np.asarray(X, dtype=np.float64)
    if rows.ndim != 2 or not all(rows.shape) or not np.isfinite(rows).all():
        raise ValueError("expected a nonempty finite N × D embedding matrix")
    # Scaling before normalization also handles very small or large finite coordinates.
    scale = np.max(np.abs(rows), axis=1, keepdims=True)
    if (scale == 0).any():
        raise ValueError("cosine similarity is undefined for a zero vector")
    rows = rows / scale
    rows /= np.linalg.norm(rows, axis=1, keepdims=True)
    sims = (rows @ rows.T).clip(-1, 1)
    sims[1 - sims <= 32 * np.finfo(float).eps] = 1
    np.fill_diagonal(sims, 1)
    return sims


def _vendi(kernel: np.ndarray, counts: np.ndarray | None = None) -> dict[str, float]:
    """Kernel is already clipped. Duplicate observations can be compressed exactly."""
    n = len(kernel)
    if counts is not None:
        unique = counts > 0
        weights = np.sqrt(counts[unique])
        kernel = kernel[np.ix_(unique, unique)] * np.outer(weights, weights)
    eig = np.linalg.eigvalsh(kernel)
    # Entrywise clipping a Gram matrix need not preserve positive semidefiniteness.
    tol = np.finfo(float).eps * len(eig) * eig[-1]
    neg_mass = float(-eig[eig < -tol].sum() / n) if eig[0] < -tol else 0.0
    p = eig[eig > tol] / n
    p /= p.sum()  # Unit trace after truncation, including roundoff.
    score = float(np.clip(np.exp(-(p @ np.log(p))), 1, n))
    return {
        "vendi_score": score,
        "vs_ratio": (score - 1) / (n - 1) if n > 1 else 0.0,
        "negative_mass": neg_mass,
    }


def vendi_score(X: ArrayLike) -> float:
    """Effective rank of the nonnegative cosine kernel on a batch of embeddings."""
    return _vendi(_cosine(X).clip(0, 1))["vendi_score"]


def _threshold(value: float) -> float:
    t = float(value)
    if not 0 <= t <= 2:
        raise ValueError("cosine distance threshold must be between 0 and 2")
    return t


def _tree(distances: np.ndarray) -> np.ndarray | None:
    if len(distances) < 2:
        return None
    return linkage(squareform(distances, checks=False), method="average")


def _cut(tree: np.ndarray | None, threshold: float, distances: np.ndarray | None = None) -> dict:
    ids = fcluster(tree, threshold, criterion="distance") - 1 if tree is not None else np.array([0])
    sizes = np.bincount(ids)
    ordered = np.sort(sizes)[::-1]
    result = {
        "attractor_count": len(sizes),
        "top1_basin_share": int(ordered[0]) / len(ids),
        "top3_basin_share": int(ordered[:3].sum()) / len(ids),
    }
    if distances is None:
        return result

    # Relabel by decreasing size, breaking ties with the earliest original sample.
    groups = [np.flatnonzero(ids == i) for i in range(len(sizes))]
    groups.sort(key=lambda indices: (-len(indices), indices[0]))
    labels = np.empty(len(ids), dtype=int)
    centers = []
    for label, group in enumerate(groups):
        labels[group] = label
        totals = distances[np.ix_(group, group)].sum(axis=1)
        centers.append(int(group[totals.argmin()]))
    return {
        **result,
        "basin_sizes": ordered.tolist(),
        "labels": labels.tolist(),
        "medoid_indices": centers,
    }


def basins(X: ArrayLike, threshold: float = 0.2) -> dict:
    """Cut the average-link tree at an inclusive raw cosine distance threshold."""
    distances = 1 - _cosine(X)
    return _cut(_tree(distances), _threshold(threshold), distances)


# Freeze these lists here rather than silently changing with a tokenizer release.
_EN_FUNCTION_WORDS = """
    a an the am are is was were be been being do does did doing have has had having
    this these that those i me my mine we us our ours you your yours he him his she her
    hers it its they them their theirs who whom whose which what when how why where
    in into on onto of for from at with to by as up if or and so but then than about
    through over under out off can could will would should may might shall must not no
    there here just only also all any each both some more most such very now
    i'm you're we're they're i've you've we've they've i'll you'll we'll they'll can't
    won't don't doesn't didn't isn't aren't wasn't weren't it's that's
"""
_EN_STOP = frozenset(_EN_FUNCTION_WORDS.split())
_ZH_STOP = frozenset("的了是和在与或有也都就及对从把将于被以而让为这那它我你他她们着")
_HAN = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af"
_WORD = rf"[^\W_{_HAN}]+"
_UNITS = re.compile(rf"(?P<han>[{_HAN}]+)|{_WORD}(?:'{_WORD})*")
_SPLIT_ZH = re.compile("[" + "".join(sorted(_ZH_STOP)) + "]")


def _tokenize(text: str, segment=None) -> tuple[list[str], list[str]]:
    """Terms and adjacent phrases, confined to a single uninterrupted content run."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    terms: list[str] = []
    phrases: list[str] = []
    previous = ""
    end = 0
    for match in _UNITS.finditer(text):
        if text[end : match.start()].strip():
            previous = ""
        end = match.end()
        token = match.group()
        if match["han"]:
            previous = ""
            if segment is not None:
                last = ""
                for word in segment(token, HMM=False):
                    if word in _ZH_STOP:
                        last = ""
                        continue
                    terms.append(word)
                    if last:
                        phrases.append(last + word)
                    last = word
            else:
                for run in _SPLIT_ZH.split(token):
                    if len(run) == 1:
                        terms.append(run)
                    terms.extend(run[i : i + 2] for i in range(len(run) - 1))
                    # A pair of overlapping Han bigrams spans exactly three characters.
                    phrases.extend(run[i : i + 3] for i in range(len(run) - 2))
        else:
            token = token.removesuffix("'s")
            if token in _EN_STOP:
                previous = ""
                continue
            terms.append(token)
            if previous:
                phrases.append(f"{previous} {token}")
            previous = token
    return terms, phrases


class _Vocabulary:
    """Index every occurrence by its source response to reuse it during bootstrap."""

    def __init__(self, documents: Iterable[list[str]]):
        self.ids: dict[str, int] = {}
        rows = []
        cols = []
        for i, doc in enumerate(documents):
            rows.extend([i] * len(doc))
            cols.extend(self.ids.setdefault(token, len(self.ids)) for token in doc)
        self.rows = np.asarray(rows, dtype=int)
        self.cols = np.asarray(cols, dtype=int)

    def frequencies(self, counts: np.ndarray | None = None) -> np.ndarray:
        weights = None if counts is None else counts[self.rows]
        return np.bincount(self.cols, weights=weights)

    def top(self) -> list[dict]:
        freq = self.frequencies()
        ranked = sorted(self.ids, key=lambda term: (-int(freq[self.ids[term]]), term))
        return [{"text": term, "count": int(freq[self.ids[term]])} for term in ranked[:5]]


def _vocabularies(
    texts: Sequence[str], lang: str, tokenizer: str
) -> tuple[_Vocabulary, _Vocabulary]:
    if lang not in ("en", "zh") or tokenizer not in ("builtin", "jieba"):
        raise ValueError("expected lang=zh|en and tokenizer=builtin|jieba")
    segment = None
    if tokenizer == "jieba" and lang == "zh":
        try:
            import jieba
        except ImportError as exc:
            raise ValueError("install jieba to use tokenizer='jieba'") from exc
        segment = jieba.cut
    tokens = [_tokenize(text, segment) for text in texts]
    return _Vocabulary(t[0] for t in tokens), _Vocabulary(t[1] for t in tokens)


def _lexical(terms: _Vocabulary, pairs: _Vocabulary, counts: np.ndarray | None = None) -> dict:
    freq = terms.frequencies(counts)
    ordered = np.sort(freq[freq > 0])
    k = len(ordered)
    total = int(ordered.sum())
    # Frequency Gini over the observed vocabulary only (no absent types).
    ranks = 2 * np.arange(1, k + 1, dtype=float) - k - 1
    gini = float(ranks @ ordered / (k * total)) if total else 0.0
    adjacent = pairs.frequencies(counts)
    pair_total = int(adjacent.sum())
    return {
        "gini": gini,
        "distinct_1": k / total if total else 0.0,
        "distinct_2": int(np.count_nonzero(adjacent)) / pair_total if pair_total else 0.0,
        "token_count": total,
        "pair_count": pair_total,
    }


def lexical(texts: Sequence[str], lang: str, *, tokenizer: str = "builtin") -> dict:
    """Compute content-token concentration and the five most frequent terms and phrases."""
    terms, pairs = _vocabularies(texts, lang, tokenizer)
    return {**_lexical(terms, pairs), "top_terms": terms.top(), "top_phrases": pairs.top()}


def summarize(
    X: ArrayLike,
    texts: Sequence[str],
    lang: str,
    *,
    threshold: float = 0.2,
    thresholds: Iterable[float] = (0.1, 0.2, 0.3),
    n_boot: int = 200,
    seed: int = 42,
    tokenizer: str = "builtin",
) -> dict:
    """Return measures for one prompt, model, intervention and language."""
    sims = _cosine(X)
    n = len(sims)
    if len(texts) != n:
        raise ValueError("one text is required for each embedding")
    threshold = _threshold(threshold)
    grid = sorted({threshold, *(_threshold(t) for t in thresholds)})
    terms, pairs = _vocabularies(texts, lang, tokenizer)
    kernel = sims.clip(0, 1)
    distances = 1 - sims
    tree = _tree(distances)
    draws = defaultdict(list)
    for idx in bootstrap_indices(n, n_boot, seed):
        counts = np.bincount(idx, minlength=n)
        semantic = _vendi(kernel, counts)
        clusters = _cut(_tree(distances[np.ix_(idx, idx)]), threshold)
        words = _lexical(terms, pairs, counts)
        for key in ("vendi_score", "vs_ratio"):
            draws[key].append(semantic[key])
        for key, value in clusters.items():
            draws[key].append(value)
        for key in ("gini", "distinct_1", "distinct_2"):
            draws[key].append(words[key])
    return {
        **_vendi(kernel),
        "threshold": threshold,
        **_cut(tree, threshold, distances),
        "sensitivity": [{"threshold": t, **_cut(tree, t)} for t in grid],
        **_lexical(terms, pairs),
        "top_terms": terms.top(),
        "top_phrases": pairs.top(),
        "ci95": {k: percentile_ci(v) for k, v in draws.items()},
    }


def _contrast(zh: np.ndarray, en: np.ndarray, counts: np.ndarray | None = None) -> dict:
    a = _vendi(zh, counts)["vendi_score"]
    b = _vendi(en, counts)["vendi_score"]
    gap = a - b
    if abs(gap) < 64 * np.finfo(float).eps * max(a, b):
        gap = 0.0
    return {"vs_zh": a, "vs_en": b, "gap": gap, "relative_drop_pct": -100 * gap / b}


def paired_gap(X_zh: ArrayLike, X_en: ArrayLike, *, n_boot: int = 200, seed: int = 42) -> dict:
    """Rows must be pre-aligned by sample index. Drop is relative to English."""
    zh = _cosine(X_zh).clip(0, 1)
    en = _cosine(X_en).clip(0, 1)
    n = len(zh)
    if len(en) != n:
        raise ValueError("paired comparison requires equal numbers of aligned observations")
    draws = defaultdict(list)
    for idx in bootstrap_indices(n, n_boot, seed):
        for key, value in _contrast(zh, en, np.bincount(idx, minlength=n)).items():
            draws[key].append(value)
    ci = {key: percentile_ci(values) for key, values in draws.items()}
    significant = ci["gap"][0] > 0 or ci["gap"][1] < 0 if ci else None
    return {"n_pairs": n, **_contrast(zh, en), "ci95": ci, "significant": significant}


def _unit_rows(X: ArrayLike) -> np.ndarray:
    rows = np.asarray(X, dtype=np.float64)
    if rows.ndim != 2 or not all(rows.shape) or not np.isfinite(rows).all():
        raise ValueError("expected a nonempty finite N × D embedding matrix")
    scale = np.max(np.abs(rows), axis=1, keepdims=True)
    if (scale == 0).any():
        raise ValueError("cosine similarity is undefined for a zero vector")
    rows = rows / scale
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def hivemind_pair(X_a: ArrayLike, X_b: ArrayLike) -> dict[str, float]:
    """Inter-model homogeneity between two models' valid embeddings on the same prompt."""
    a = _unit_rows(X_a)
    b = _unit_rows(X_b)
    if a.shape[1] != b.shape[1]:
        raise ValueError("embedding dimensions must match across models")
    cross = (a @ b.T).clip(-1, 1)
    mean_cos = float(cross.mean())
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    na, nb = float(np.linalg.norm(ca)), float(np.linalg.norm(cb))
    centroid_cos = float(np.clip((ca @ cb) / (na * nb), -1, 1)) if na > 0 and nb > 0 else 0.0
    return {
        "mean_cosine": mean_cos,
        "centroid_cosine": centroid_cos,
    }
