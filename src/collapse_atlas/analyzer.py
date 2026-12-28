"""Audit the whole run, score valid responses, then pair surviving indices."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from . import __version__, metrics, patterns
from .embeddings import embed
from .sampler import INTERVENTIONS
from .storage import atomic, component, digest, file_hash, load_prompts, write_json

HEALTH_FLAGS = (*patterns.AUDIT_FLAGS, "truncated", "intervention_parse")
HARD_HEALTH_FLAGS = patterns.HARD_INVALID_FLAGS | {"truncated", "intervention_parse"}


def read_raw(folder: Path, bank: dict) -> list[dict]:
    """Validate identities before making any (potentially billable) embedding requests."""
    rows = {}
    for file in sorted(folder.glob("*.jsonl")):
        with file.open(encoding="utf-8") as stream:
            for line_num, line in enumerate(stream, 1):
                where = f"{file.name}:{line_num}"
                try:
                    row = json.loads(line)
                    pid, lang, idx = row["prompt_id"], row["lang"], row["sample_idx"]
                    arm, model = row["intervention"], row["model_key"]
                    if (
                        row["run_id"] != folder.name
                        or model != file.stem
                        or pid not in bank
                        or lang not in ("zh", "en")
                        or arm not in INTERVENTIONS
                        or type(idx) is not int
                        or idx < 0
                        or not isinstance(row["text"], str)
                    ):
                        raise ValueError("invalid identity or text")
                    if "prompt_sha256" in row and row["prompt_sha256"] != digest(
                        bank[pid]["prompt_" + lang].encode()
                    ):
                        raise ValueError("prompt changed since sampling")
                    key = pid, model, arm, lang, idx
                    if key in rows:
                        raise ValueError("duplicate sampling identity")
                    rows[key] = row
                except (KeyError, ValueError, TypeError) as err:
                    raise ValueError(f"{where}: {err}") from err
    if not rows:
        raise ValueError(f"No raw records in {folder}")
    return [rows[k] for k in sorted(rows)]


def _observation(row, bank, i):
    text, lang = row["text"], row["lang"]
    audit = patterns.audit(text, lang, bank[row["prompt_id"]]["constraints"])
    flags = set(audit["flags"])
    if row.get("finish_reason") in ("length", "max_tokens"):
        flags.add("truncated")
    if row.get("provider_refusal") or row.get("finish_reason") == "content_filter":
        flags.add("refusal")
    if row.get("intervention_parse_ok") is False:
        flags.add("intervention_parse")
    hard_flags = sorted(f for f in flags if f in HARD_HEALTH_FLAGS)
    soft_flags = sorted(f for f in flags if f not in HARD_HEALTH_FLAGS)
    audit.update(
        flags=sorted(flags),
        hard_flags=hard_flags,
        soft_flags=soft_flags,
        invalid=bool(hard_flags),
        compliance_violation=bool(soft_flags),
    )
    return {
        "sample_idx": row["sample_idx"],
        "text": text,
        "vector_index": i,
        "audit": audit,
        "basin": None,
    }


def _bootstrap(items, statistic, n_boot, seed):
    point = statistic(items)
    draws = defaultdict(list)
    for idx in metrics.bootstrap_indices(len(items), n_boot, seed):
        values = statistic([items[i] for i in idx])
        for k, v in values.items():
            draws[k].append(v)
    return {**point, "ci95": {k: metrics.percentile_ci(v) for k, v in draws.items()}}


def _health(samples, n_boot, seed):
    audits = [s["audit"] for s in samples]
    names = sorted(set(HEALTH_FLAGS).union(*(a["flags"] for a in audits)))

    def rates(batch):
        counts = Counter(f for row in batch for f in row["flags"])
        return {
            "clean_rate": sum(not r["invalid"] and not r["compliance_violation"] for r in batch)
            / len(batch),
            "invalid_rate": sum(bool(row["invalid"]) for row in batch) / len(batch),
            "compliance_violation_rate": sum(bool(row["compliance_violation"]) for row in batch)
            / len(batch),
            **{f + "_rate": counts[f] / len(batch) for f in names},
        }

    return _bootstrap(audits, rates, n_boot, seed)


def _cadence(samples, lang, n_boot, seed):
    items = [patterns.structure(s["text"], lang) for s in samples]
    names = sorted({p for item in items for p in item["patterns"]})

    def scores(batch):
        lengths = [v for item in batch for v in item["sentence_lengths"]]
        counts = Counter(p for item in batch for p in set(item["patterns"]))
        return {
            "pattern_rate": sum(bool(t["patterns"]) for t in batch) / len(batch),
            "fingerprint_repeat_rate": 1 - len({t["fingerprint"] for t in batch}) / len(batch),
            "sentence_length_variance": float(np.var(lengths)) if lengths else 0.0,
            **{name + "_rate": counts[name] / len(batch) for name in names},
        }

    for sample, features in zip(samples, items):
        sample["structure"] = features
    return _bootstrap(items, scores, n_boot, seed)


def _gaps(pairing, vectors, n_boot, seed):
    results = []
    for (pid, model, arm), by_lang in sorted(pairing.items()):
        zh, en = by_lang.get("zh", {}), by_lang.get("en", {})
        ids = sorted(zh.keys() & en.keys())
        result = {
            "prompt_id": pid,
            "model_key": model,
            "intervention": arm,
            "unpaired_zh": len(zh) - len(ids),
            "unpaired_en": len(en) - len(ids),
            "paired_indices": ids,
        }
        if ids:
            result.update(
                metrics.paired_gap(
                    vectors[[zh[i] for i in ids]],
                    vectors[[en[i] for i in ids]],
                    n_boot=n_boot,
                    seed=seed,
                )
            )
        else:
            result.update(
                n_pairs=0,
                vs_zh=None,
                vs_en=None,
                gap=None,
                relative_drop_pct=None,
                significant=None,
                ci95={},
            )
        results.append(result)
    return results


def _hivemind(by_cell, vectors):
    """Inter-model homogeneity (Artificial Hivemind matrix) across valid responses."""
    results = []
    for (pid, arm, lang), models in sorted(by_cell.items()):
        keys = sorted(k for k, indices in models.items() if indices)
        for i, m_a in enumerate(keys):
            for m_b in keys[i + 1 :]:
                idx_a, idx_b = models[m_a], models[m_b]
                pair = metrics.hivemind_pair(vectors[idx_a], vectors[idx_b])
                results.append(
                    {
                        "prompt_id": pid,
                        "intervention": arm,
                        "lang": lang,
                        "model_a": m_a,
                        "model_b": m_b,
                        "n_a": len(idx_a),
                        "n_b": len(idx_b),
                        **pair,
                    }
                )
    return results


def analyze(
    run_id: str,
    embedding: dict,
    *,
    data_dir: Path | str = "data",
    prompts_path: Path | str = "prompts/prompts_v1.yaml",
    threshold: float = 0.2,
    thresholds=(0.1, 0.2, 0.3),
    n_boot: int = 1000,
    seed: int = 42,
    tokenizer: str = "builtin",
    snapshot: str | None = None,
) -> dict:
    component(run_id)
    data_dir = Path(data_dir)
    if not 0 <= seed < 2**32 or n_boot < 0 or tokenizer not in ("builtin", "jieba"):
        raise ValueError("Invalid seed, bootstrap count or tokenizer")
    grid = sorted({threshold, *thresholds})
    if any(not 0 <= t <= 2 for t in grid):
        raise ValueError("Cosine distance thresholds must be in [0,2]")
    versions = {p: version(p) for p in ("numpy", "scipy", "scikit-learn")}
    if tokenizer == "jieba":
        try:
            versions["jieba"] = version("jieba")
        except ModuleNotFoundError:
            raise ValueError("Install collapse-atlas[zh] to select jieba") from None
    folder = data_dir / "raw" / run_id
    out = data_dir / "analysis" / run_id
    if snapshot is not None:
        out = out / "snapshots" / component(snapshot)
    bank = {p["id"]: p for p in load_prompts(Path(prompts_path))}
    rows = read_raw(folder, bank)
    observations = [_observation(row, bank, i) for i, row in enumerate(rows)]
    valid = [not s["audit"]["invalid"] for s in observations]
    vectors, meta = embed([s["text"] for s in observations], embedding, seed=seed, valid=valid)
    grouped = defaultdict(list)
    temperatures = defaultdict(set)
    for row, sample in zip(rows, observations):
        cell = row["prompt_id"], row["model_key"], row["intervention"], row["lang"]
        grouped[cell].append(sample)
        temperatures[cell].add(row.get("parameters", {}).get("temperature"))
    groups, pairs, by_cell = [], defaultdict(dict), defaultdict(dict)
    with threadpool_limits(limits=1):
        for (pid, model, arm, lang), samples in grouped.items():
            kept = [s for s in samples if not s["audit"]["invalid"]]
            by_idx = {s["sample_idx"]: s["vector_index"] for s in kept}
            pairs[pid, model, arm][lang] = by_idx
            by_cell[pid, arm, lang][model] = list(by_idx.values())
            temps = temperatures[pid, model, arm, lang]
            group = {
                "temperature": next(iter(temps)) if len(temps) == 1 else None,
                "prompt_id": pid,
                "model_key": model,
                "intervention": arm,
                "lang": lang,
                "n": len(samples),
                "n_valid": len(kept),
                "samples": samples,
                "health": _health(samples, n_boot, seed),
                "diversity": None,
                "structure": None,
            }
            if kept:
                stats = metrics.summarize(
                    vectors[list(by_idx.values())],
                    [s["text"] for s in kept],
                    lang,
                    threshold=threshold,
                    thresholds=grid,
                    n_boot=n_boot,
                    seed=seed,
                    tokenizer=tokenizer,
                )
                for sample, label in zip(kept, stats["labels"]):
                    sample["basin"] = label
                stats["medoids"] = [
                    {
                        "basin": kept[i]["basin"],
                        "sample_idx": kept[i]["sample_idx"],
                        "text": kept[i]["text"],
                    }
                    for i in stats["medoid_indices"]
                ]
                group.update(diversity=stats, structure=_cadence(kept, lang, n_boot, seed))
            groups.append(group)
        gaps = _gaps(pairs, vectors, n_boot, seed)
        hivemind = _hivemind(by_cell, vectors)
    with atomic(out / "vectors.npy") as stream:
        np.save(stream, vectors, allow_pickle=False)
    used = sorted({r["prompt_id"] for r in rows})
    meta.update(
        run_id=run_id,
        seed=seed,
        n_boot=n_boot,
        tokenizer=tokenizer,
        threshold=threshold,
        thresholds=grid,
        n_raw=len(rows),
        n_valid=sum(valid),
        software_version=__version__,
        synthetic=any(row.get("mode") == "fixture" for row in rows),
        dependencies=versions,
        raw_sha256=digest(
            json.dumps(rows, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
        ),
        prompts_sha256=file_hash(Path(prompts_path)),
        vectors_sha256=file_hash(out / "vectors.npy"),
    )
    report = {
        "schema_version": 1,
        "metadata": meta,
        "prompts": [bank[pid] for pid in used],
        "groups": groups,
        "gaps": gaps,
        "hivemind": hivemind,
    }
    write_json(out / "metrics.json", report)
    return report
