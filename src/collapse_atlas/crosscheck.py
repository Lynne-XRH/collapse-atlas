"""Paired robustness check across embedding spaces; never mix runs or cohorts."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from scipy.stats import kendalltau, rankdata, spearmanr
from sklearn.feature_extraction.text import TfidfVectorizer

from .metrics import vendi_score
from .storage import component, write_json


def _cohort(report: dict):
    rows = {}
    for g in report["groups"]:
        key = g["model_key"], (g["prompt_id"], g["lang"], g["intervention"])
        valid = tuple(sorted(s["sample_idx"] for s in g["samples"] if not s["audit"]["invalid"]))
        if (
            key in rows
            or len(valid) != g["n_valid"]
            or len(set(valid)) != len(valid)
            or bool(valid) != bool(g["diversity"])
        ):
            raise ValueError("Inconsistent sampling cells or audited indices")
        score = g["diversity"]["vs_ratio"] if valid else None
        if valid and (type(score) not in (float, int) or not 0 <= score <= 1 + 1e-12):
            raise ValueError("Invalid VS ratio")
        rows[key] = (valid, score)
    return rows


def _backend(metadata):
    return {k: metadata[k] for k in ("embedding_backend", "embedding_model")} | {
        "revision": metadata.get("revision")
    }


def compare(first: dict, second: dict) -> dict:
    ma, mb = first["metadata"], second["metadata"]
    for key in ("run_id", "raw_sha256", "prompts_sha256"):
        if not ma.get(key) or ma[key] != mb.get(key):
            raise ValueError(f"Different or missing {key}")
    if _backend(ma) == _backend(mb):
        raise ValueError("Choose distinct embedding backends, models or revisions")
    left, right = _cohort(first), _cohort(second)
    if left.keys() != right.keys() or any(left[k][0] != right[k][0] for k in left):
        raise ValueError("Unpaired cells or different valid sample indices")
    models = sorted({m for m, _ in left})
    cells = sorted({cell for _, cell in left})
    common = [c for c in cells if all(left.get((m, c), (None,))[0] for m in models)]
    if len(models) < 2 or not common:
        raise ValueError("Need at least two models and a shared valid cell")

    def ranking(selected):
        # Equal weight per shared experimental cell. Midranks for exact ties.
        def means(table):
            return np.array(
                [math.fsum(table[m, c][1] for c in selected) / len(selected) for m in models]
            )

        a, b = means(left), means(right)
        ra, rb = rankdata(-a), rankdata(-b)
        return [
            {
                "model_key": m,
                "score_a": float(a[i]),
                "score_b": float(b[i]),
                "rank_a": float(ra[i]),
                "rank_b": float(rb[i]),
                "abs_drift": float(abs(ra[i] - rb[i])),
            }
            for i, m in enumerate(models)
        ]

    scatter = ranking(common)
    ra, rb = ([item[k] for item in scatter] for k in ("rank_a", "rank_b"))
    defined = len(set(ra)) > 1 and len(set(rb)) > 1
    by_prompt = []
    for pid in sorted({c[0] for c in common}):
        subset = [c for c in common if c[0] == pid]
        points = ranking(subset)
        peak = max(row["abs_drift"] for row in points)
        by_prompt.append(
            {"prompt_id": pid, "n_cells": len(subset), "max_rank_drift": peak, "scatter": points}
        )
    return {
        "schema_version": 1,
        "run_id": ma["run_id"],
        "raw_sha256": ma["raw_sha256"],
        "prompts_sha256": ma["prompts_sha256"],
        "synthetic": any(m.get("synthetic", False) for m in (ma, mb)),
        "dry_run": any(
            m.get("dry_run", False) or m["embedding_backend"] in ("tfidf-svd", "tfidf-char")
            for m in (ma, mb)
        ),
        "backend_a": _backend(ma),
        "backend_b": _backend(mb),
        "n_models": len(models),
        "n_cells": len(common),
        "excluded_cells": len(cells) - len(common),
        "spearman_rho": float(spearmanr(ra, rb).statistic) if defined else None,
        "kendall_tau": float(kendalltau(ra, rb, variant="b").statistic) if defined else None,
        "max_rank_drift": max(p["max_rank_drift"] for p in by_prompt),
        "scatter": scatter,
        "by_prompt": by_prompt,
    }


def _demo(first):
    """Fit a second lexical space on the same audited corpus for the offline demonstration."""
    texts = [
        [s["text"] for s in g["samples"] if not s["audit"]["invalid"]] for g in first["groups"]
    ]
    space = TfidfVectorizer(analyzer="char", ngram_range=(1, 1)).fit(
        sorted({t for group in texts for t in group})
    )
    groups = []
    for g, group in zip(first["groups"], texts):
        n = len(group)
        d = None
        if n:
            score = vendi_score(space.transform(group).toarray())
            d = {"vs_ratio": (score - 1) / (n - 1) if n > 1 else 0}
        groups.append({**g, "diversity": d})
    meta = {
        **first["metadata"],
        "embedding_backend": "tfidf-char",
        "embedding_model": "char1/no-svd",
        "dry_run": True,
        "revision": None,
    }
    return {"metadata": meta, "groups": groups}


def cross_check(data_dir: Path, run_id: str, a: Path | None, b: Path | None, *, demo=False):
    folder = data_dir / "analysis" / component(run_id)

    def read(path):
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["schema_version"] != 1 or report["metadata"]["run_id"] != run_id:
            raise ValueError("Expected two schema-v1 reports for the selected run_id")
        return report

    first = read(a or folder / "metrics.json")
    second = _demo(first) if demo else read(b)
    result = compare(first, second)
    output = folder / ("crosscheck.demo.json" if demo else "crosscheck.json")
    write_json(output, result)
    return {
        "output": str(output),
        **{
            key: result[key]
            for key in (
                "n_models",
                "n_cells",
                "spearman_rho",
                "kendall_tau",
                "max_rank_drift",
                "synthetic",
                "dry_run",
            )
        },
    }
