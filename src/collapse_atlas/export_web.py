"""Static Phase 2 artifacts built solely from an analysis snapshot."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import numpy as np
from sklearn.decomposition import PCA
from sklearn.manifold import TSNE
from threadpoolctl import threadpool_limits

from . import PROJECTIONS
from .storage import component, file_hash, write_json


def project(vectors: np.ndarray, method: str, seed: int) -> tuple[np.ndarray, str]:
    """Embed unique vectors jointly. Duplicate texts must occupy the same point."""
    if method not in PROJECTIONS:
        raise ValueError(f"Unknown projection {method}")
    xy = np.zeros((len(vectors), 2))
    exists = np.any(vectors != 0, axis=1)
    if not exists.any():
        return xy, "none"
    unique, inverse = np.unique(vectors[exists], axis=0, return_inverse=True)
    n = len(unique)
    if n == 1:
        return xy, "constant"
    if n < 5:
        method = "pca"
    if method in ("auto", "umap"):
        try:
            from umap import UMAP
        except ImportError:
            if method == "umap":
                raise ValueError("Install collapse-atlas[umap] to select UMAP") from None
            method = "pca"
        else:
            method = "umap"
    with threadpool_limits(limits=1):
        if method == "pca":
            dim = min(2, unique.shape[1])
            coords = PCA(n_components=dim, svd_solver="full").fit_transform(unique)
        elif method == "umap":
            coords = UMAP(
                n_components=2,
                n_neighbors=min(n - 1, 15),
                metric="cosine",
                init="random",
                random_state=seed,
                n_jobs=1,
            ).fit_transform(unique)
        else:
            coords = TSNE(
                n_components=2,
                random_state=seed,
                perplexity=min(30, (n - 1) / 3),
                init="random",
                learning_rate="auto",
                metric="cosine",
                n_jobs=1,
            ).fit_transform(unique)
    if not np.isfinite(coords).all():
        raise ValueError("Projection failed to produce finite coordinates")
    xy[exists, : coords.shape[1]] = coords[inverse.reshape(-1)]
    # A missing vector gets a placement marker, never a fabricated cluster label.
    xy[~exists] = xy[exists].mean(axis=0)
    return xy, method


def _blind_matches(cells: dict[str, dict[str, list[str]]]) -> list[dict]:
    """Make disjoint 5 vs 5 sets within a question, language and intervention.

    Draw from the two largest remaining groups to avoid stranding a majority
    unnecessarily. Randomize ties, sides and order before discarding all labels.
    Unused candidates remain in the original, independently shuffled pool.
    """
    rng = secrets.SystemRandom()
    rounds = []
    for models in cells.values():
        stacks = [ids.copy() for ids in models.values() if len(ids) >= 5]
        for ids in stacks:
            rng.shuffle(ids)
        while len(stacks) >= 2:
            rng.shuffle(stacks)
            stacks.sort(key=lambda ids: len(ids) // 5, reverse=True)
            sides = [[stack.pop() for _ in range(5)] for stack in stacks[:2]]
            rng.shuffle(sides)
            rounds.append({"left": sides[0], "right": sides[1]})
            stacks = [ids for ids in stacks if len(ids) >= 5]
    rng.shuffle(rounds)
    return rounds


def export_web(run_id: str, *, data_dir: Path | str = "data", method: str = "auto") -> dict:
    component(run_id)
    directory = Path(data_dir) / "analysis" / run_id
    public = Path(data_dir) / "web" / run_id
    report = json.loads((directory / "metrics.json").read_text(encoding="utf-8"))
    meta = report["metadata"]
    if report["schema_version"] != 1 or meta["run_id"] != run_id:
        raise ValueError("Wrong analysis schema or run")
    path = directory / "vectors.npy"
    if file_hash(path) != meta["vectors_sha256"]:
        raise ValueError("Embedding matrix checksum mismatch. Re-run analyze.")
    vectors = np.load(path, allow_pickle=False)
    if vectors.shape != (meta["n_raw"], meta["dimensions"]) or not np.isfinite(vectors).all():
        raise ValueError("Invalid vector matrix")
    data = {p["id"]: [] for p in report["prompts"]}
    for g in report["groups"]:
        for sample in g["samples"]:
            data[g["prompt_id"]].append((g, sample))
    public_meta = {
        k: meta[k] for k in ("embedding_backend", "dry_run", "synthetic", "warning") if k in meta
    }
    atlas = {
        "schema_version": 1,
        "metadata": {
            **public_meta,
            "run_id": run_id,
            "seed": meta["seed"],
            "threshold": meta["threshold"],
            "projection_requested": method,
        },
        "prompts": [],
        "hivemind": report.get("hivemind", []),
    }
    bundle_id = secrets.token_hex(12)
    arena = {"schema_version": 1, "bundle_id": bundle_id, "metadata": public_meta, "prompts": []}
    private = {"schema_version": 1, "bundle_id": bundle_id, "run_id": run_id, "answers": {}}
    for prompt in report["prompts"]:
        pid = prompt["id"]
        pairs = data[pid]
        indices = [s["vector_index"] for _, s in pairs]
        coords, actual = project(vectors[indices], method, meta["seed"])
        desc = {
            k: prompt[k] for k in ("id", "zone", "title_zh", "title_en", "prompt_zh", "prompt_en")
        }
        points = []
        pools = {"en": [], "zh": []}
        cells = {lang: {} for lang in pools}
        for (g, sample), (x, y) in zip(pairs, coords):
            identity = {
                "model_key": g["model_key"],
                "lang": g["lang"],
                "intervention": g["intervention"],
                "sample_idx": sample["sample_idx"],
            }
            invalid = sample["audit"]["invalid"]
            points.append(
                {
                    **identity,
                    "x": float(x),
                    "y": float(y),
                    "text": sample["text"],
                    "projected": bool(vectors[sample["vector_index"]].any()),
                    "basin": sample["basin"],
                    "invalid": invalid,
                    "compliance_violation": sample["audit"]["compliance_violation"],
                    "flags": sample["audit"]["flags"],
                }
            )
            if not invalid:
                opaque = secrets.token_hex(16)
                pools[g["lang"]].append({"id": opaque, "text": sample["text"]})
                private["answers"][opaque] = {"prompt_id": pid, **identity}
                models = cells[g["lang"]].setdefault(g["intervention"], {})
                models.setdefault(g["model_key"], []).append(opaque)
        for pool in pools.values():
            secrets.SystemRandom().shuffle(pool)
        atlas["prompts"].append({**desc, "projection": actual, "points": points})
        matches = {lang: _blind_matches(cells[lang]) for lang in pools}
        arena["prompts"].append({**desc, "pools": pools, "matches": matches})
    # Keep a separate local answer key for every issued bundle, including past exports.
    key = directory / f"arena-key-{bundle_id}.json"
    write_json(key, private)
    write_json(public / "atlas.json", atlas)
    write_json(public / "arena.json", arena)
    return {
        "atlas": str(public / "atlas.json"),
        "arena": str(public / "arena.json"),
        "private_key_path": str(key),
        "points": meta["n_raw"],
        "anonymous": len(private["answers"]),
        "projections": {p["id"]: p["projection"] for p in atlas["prompts"]},
    }
