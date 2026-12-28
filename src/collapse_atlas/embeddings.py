"""Batch embeddings. Offline vectors belong to one fitted corpus and never enter the API cache."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from contextlib import closing, nullcontext
from pathlib import Path

import httpx
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

from . import BACKENDS
from ._sampling_config import api_root
from .storage import digest


def _offline(texts: list[str], training: list[str], seed: int) -> np.ndarray:
    # Include unigrams so even a single character is representable. For Chinese
    # the char branch captures sub-word overlap without an extra dictionary.
    features = FeatureUnion(
        [
            ("char", TfidfVectorizer(analyzer="char", ngram_range=(1, 4), sublinear_tf=True)),
            (
                "word",
                TfidfVectorizer(
                    token_pattern=r"(?u)[\u3400-\u9fff]|[^\W_\u3400-\u9fff]+|[^\w\s]|_",
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                ),
            ),
        ]
    )
    with threadpool_limits(limits=1):
        train = features.fit_transform(training)
        query = features.transform(texts)
        if train.shape[1] < 2:
            return query.toarray()
        k = min(256, *train.shape)
        # TruncatedSVD reports 0/0 for explained variance on one unique text.
        if len(training) == 1:
            return (query @ normalize(train).T).toarray()
        svd = TruncatedSVD(n_components=k, random_state=seed)
        reduced = svd.fit_transform(train)
        # Retain 95% of uncentered training energy within the component cap.
        # Discard weak axes, but never zero out a training document.
        energy = np.cumsum(svd.singular_values_**2)
        limit = 0.95 * float(train.multiply(train).sum())
        rank = min(k, 1 + int(np.searchsorted(energy, limit)))
        transformed = svd.transform(query)
        if np.any(np.linalg.norm(reduced[:, :rank], axis=1) < 1e-10):
            rank = k
        return transformed[:, :rank]


def _api_batch(client, texts, cfg, key):
    retries = int(cfg.get("retries", 3))
    if not 0 <= retries <= 20:
        raise ValueError("retries must be between 0 and 20")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    for attempt in range(retries + 1):
        try:
            response = client.post(
                cfg["base_url"].rstrip("/") + "/embeddings",
                headers=headers,
                json={"model": cfg["model"], "input": texts},
                timeout=float(cfg.get("timeout_s", 60)),
                follow_redirects=False,
            )
            if response.is_success:
                break
            if (
                response.status_code not in (408, 429) and response.status_code < 500
            ) or attempt == retries:
                raise ValueError(f"Embedding endpoint HTTP {response.status_code}")
        except httpx.TransportError:
            if attempt == retries:
                raise ValueError("Embedding transport error, retries exhausted") from None
        time.sleep(min(15, 0.5 * 2**attempt))
    try:
        raw_items = response.json()["data"]
        # Proto3-backed endpoints (e.g. Gemini OpenAI-compat) omit default index=0 on item 0.
        normalized = [
            (0 if ("index" not in item and pos == 0) else item["index"], item["embedding"])
            for pos, item in enumerate(raw_items)
        ]
        normalized.sort(key=lambda pair: pair[0])
        if [idx for idx, _ in normalized] != list(range(len(texts))):
            raise ValueError
        return [vec for _, vec in normalized]
    except (LookupError, TypeError, ValueError):
        raise ValueError("Malformed embeddings or missing/duplicate response indices") from None


def _cached(texts, cfg, namespace, client):
    batch_size = int(cfg.get("batch_size", 32))
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    path = Path(cfg.get("cache", "data/cache/vectors.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    hashes = [digest(t.encode()) for t in texts]
    found = {}
    with closing(sqlite3.connect(path, timeout=30)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS embeddings "
            "(space TEXT, hash TEXT, data BLOB, PRIMARY KEY(space, hash))"
        )
        for h in hashes:
            row = db.execute(
                "SELECT data FROM embeddings WHERE space=? AND hash=?", (namespace, h)
            ).fetchone()
            if row:
                found[h] = np.frombuffer(row[0], dtype="<f8")
        missing = [i for i, h in enumerate(hashes) if h not in found]
        is_api = cfg["backend"] == "api"
        if missing and is_api:
            env = cfg.get("api_key_env", "EMBEDDING_API_KEY")
            key = os.getenv(env) if env else None
            if env and (not key or not key.isascii() or not key.isprintable()):
                raise ValueError(f"Missing embedding credential environment variable {env}")
        elif missing:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError:
                raise ValueError(
                    "Install collapse-atlas[local] for sentence-transformers"
                ) from None
            encoder = SentenceTransformer(
                cfg["model"],
                device=cfg.get("device", "cpu"),
                revision=cfg.get("revision"),
                trust_remote_code=False,
            )
        create_client = missing and is_api and client is None
        dim = len(next(iter(found.values()))) if found else None
        with httpx.Client() if create_client else nullcontext(client) as session:
            for start in range(0, len(missing), batch_size):
                ids = missing[start : start + batch_size]
                batch = [texts[i] for i in ids]
                vectors = (
                    _api_batch(session, batch, cfg, key)
                    if is_api
                    else encoder.encode(batch, convert_to_numpy=True, show_progress_bar=False)
                )
                matrix = np.asarray(vectors, dtype="<f8")
                if (
                    matrix.ndim != 2
                    or len(matrix) != len(batch)
                    or (dim is not None and matrix.shape[1] != dim)
                    or not np.isfinite(matrix).all()
                    or np.any(np.linalg.norm(matrix, axis=1) < 1e-12)
                ):
                    raise ValueError("Invalid or inconsistent embedding vectors")
                dim = matrix.shape[1]
                with db:
                    for i, vector in zip(ids, matrix):
                        found[hashes[i]] = vector
                        db.execute(
                            "INSERT OR REPLACE INTO embeddings VALUES(?,?,?)",
                            (namespace, hashes[i], vector.tobytes()),
                        )
        return np.stack([found[h] for h in hashes])


def embed(
    texts: list[str],
    cfg: dict,
    *,
    seed: int = 42,
    valid: list[bool] | None = None,
    client: httpx.Client | None = None,
) -> tuple[np.ndarray, dict]:
    """Return one L2-normalized row per text, with zero rows reserved for unplottable input."""
    backend = cfg.get("backend")
    if backend not in BACKENDS:
        raise ValueError(f"Choose an embedding backend from {BACKENDS}")
    offline = backend in ("tfidf-svd", "tfidf-char")
    if valid is not None and len(valid) != len(texts):
        raise ValueError("Expected one validity indicator per text")
    unique = sorted({t for t in texts if t.strip()})
    meta = {"embedding_backend": backend, "dry_run": offline}
    if offline:
        training = (
            sorted({t for t, ok in zip(texts, valid) if ok and t.strip()})
            if valid is not None
            else unique
        )
        training = training or unique
        meta.update(
            embedding_model="char1-4+word1-2/svd95pct-cap256",
            fit_sha256=digest(json.dumps(training, ensure_ascii=False).encode()),
            warning="OFFLINE TEST ONLY. Lexical similarity, unsuitable for semantic comparisons.",
        )
        if backend == "tfidf-char":
            meta["embedding_model"] = "char1/no-svd"
        if unique:
            if backend == "tfidf-char":
                vocab = TfidfVectorizer(analyzer="char", ngram_range=(1, 1)).fit(training)
                vectors = vocab.transform(unique).toarray()
            else:
                vectors = _offline(unique, training, seed)
    else:
        if not isinstance(cfg.get("model"), str) or not cfg["model"].strip():
            raise ValueError("Missing embedding.model")
        if backend == "api":
            cfg = {**cfg, "base_url": api_root("embedding", cfg)}
            env = cfg.get("api_key_env", "EMBEDDING_API_KEY")
            if env is not None and (
                not isinstance(env, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", env)
            ):
                raise ValueError("Expected embedding.api_key_env variable name or null")
            if "api_key" in cfg:
                raise ValueError("Use embedding.api_key_env instead of inline secrets")
            if not 0 < float(cfg.get("timeout_s", 60)) < float("inf"):
                raise ValueError("Invalid embedding timeout")
        identity = [
            backend,
            cfg.get("base_url", "").rstrip("/"),
            cfg["model"],
            cfg.get("revision"),
            cfg.get("cache_version", "1"),
        ]
        space = digest(json.dumps(identity).encode())
        meta.update(
            embedding_model=cfg["model"], embedding_space_sha256=space, revision=cfg.get("revision")
        )
        if unique:
            vectors = _cached(unique, cfg, space, client)
    if not unique:
        return np.zeros((len(texts), 0)), {**meta, "dimensions": 0}
    if not np.isfinite(vectors).all():
        raise ValueError("Non-finite embeddings")
    norms = np.linalg.norm(vectors, axis=1)
    if not offline and (np.any(norms < 1e-12) or not np.isfinite(norms).all()):
        raise ValueError("Cached vector with invalid norm")
    vectors[norms < 1e-12] = 0
    lookup = dict(zip(unique, normalize(vectors)))
    out = np.zeros((len(texts), vectors.shape[1]))
    for i, t in enumerate(texts):
        if t.strip():
            out[i] = lookup[t]
    return out, {**meta, "dimensions": out.shape[1]}
