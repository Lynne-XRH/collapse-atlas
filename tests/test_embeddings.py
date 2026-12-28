import json
import sqlite3
import sys
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from collapse_atlas.embeddings import embed
from collapse_atlas.storage import digest


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDING_KEY", "test-credential")
    return {
        "backend": "api",
        "model": "model-A",
        "api_key_env": "EMBEDDING_KEY",
        "base_url": "https://vector.test",
        "cache": tmp_path / "cache" / "emb.sqlite3",
        "batch_size": 2,
    }


def test_api_reorders_deduplicates_batches_and_persists_cache(cfg, monkeypatch):
    calls = []

    def respond(request):
        assert request.url.path == "/v1/embeddings"
        assert request.headers["authorization"] == "Bearer test-credential"
        inputs = json.loads(request.content)["input"]
        calls.append(inputs)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": i, "embedding": [len(t), 1.0]}
                    for i, t in reversed(list(enumerate(inputs)))
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        docs = ["约定", "atlas", "约定", "  ", "x"]
        X, meta = embed(docs, cfg, client=client)
        assert len(calls) == 2 and sum(map(len, calls)) == 3
        assert meta["dry_run"] is False and "test-credential" not in repr(meta)
        np.testing.assert_allclose(
            X[[0, 1, 2, 4], 0], [2 / np.sqrt(5), 5 / np.sqrt(26), 2 / np.sqrt(5), 1 / np.sqrt(2)]
        )
        assert not X[3].any()
        embed(docs, {**cfg, "model": "model-B"}, client=client)
        embed(docs, {**cfg, "base_url": "https://other.test"}, client=client)
        embed(docs, {**cfg, "cache_version": "2"}, client=client)
        assert len(calls) == 8
    monkeypatch.delenv("EMBEDDING_KEY")
    cached, second_meta = embed(docs, cfg)
    assert meta == second_meta
    np.testing.assert_array_equal(X, cached)
    with sqlite3.connect(cfg["cache"]) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM embeddings WHERE hash=?", (digest(b"atlas"),)
        ).fetchone() == (4,)
    assert "约定".encode() not in cfg["cache"].read_bytes()


@pytest.mark.parametrize(
    "change",
    [
        {"api_key_env": "UNSET_TEST_EMB_VALUE"},
        {"api_key": "do-not-print"},
        {"base_url": "https://user:pass@test.invalid"},
        {"base_url": "http://test.invalid/v1"},
        {"api_key_env": "do-not-print"},
        {"batch_size": 0},
        {"backend": "bad"},
    ],
)
def test_config_validation_before_calls(change, cfg):
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("unexpected network request"))
    ) as client:
        with pytest.raises(ValueError) as err:
            embed(["once"], {**cfg, **change}, client=client)
        assert "do-not-print" not in str(err.value)


@pytest.mark.parametrize(
    "data",
    [
        [],
        [{"index": 1, "embedding": [1, 2]}],
        [{"index": 0, "embedding": [1, 2]}, {"index": 0, "embedding": [3, 4]}],
        [{"index": 0, "embedding": [0, 0]}],
        [{"index": 0, "embedding": ["NaN", 1]}],
    ],
)
def test_malformed_vectors_never_cached(cfg, data):
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"data": data}))
        ) as client,
        pytest.raises(ValueError),
    ):
        embed(["once"], cfg, client=client)
    with sqlite3.connect(cfg["cache"]) as db:
        assert db.execute("SELECT count(*) FROM embeddings").fetchone() == (0,)


def test_retry_transient_resumes_and_does_not_leak_error_body(cfg, monkeypatch):
    monkeypatch.setattr("collapse_atlas.embeddings.time.sleep", lambda _: None)
    responses = iter(
        [
            httpx.Response(429),
            httpx.ConnectError("secret"),
            httpx.Response(200, json={"data": [{"index": 0, "embedding": [1, 0]}]}),
            httpx.Response(401, text="secret"),
        ]
    )

    def respond(request):
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        x, _ = embed(["one"], cfg, client=client)
        assert x.tolist() == [[1, 0]]
        with pytest.raises(ValueError, match="401") as err:
            embed(["two"], cfg, client=client)
        assert "secret" not in str(err.value)


def test_sentence_transformer_lazy_pinned_and_cacheable(cfg, monkeypatch):
    calls = []

    class Encoder:
        def __init__(self, model, **kwargs):
            assert model == "local" and kwargs == {
                "device": "cpu",
                "revision": "v2",
                "trust_remote_code": False,
            }

        def encode(self, texts, **kwargs):
            calls.append(texts)
            return np.array([[0, 4, 3] for _ in texts])

    config = {
        "backend": "sentence-transformers",
        "model": "local",
        "revision": "v2",
        "cache": cfg["cache"],
    }
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=Encoder)
    )
    x, meta = embed(["花", "花"], config)
    assert calls == [["花"]] and not meta["dry_run"]
    np.testing.assert_allclose(x, [[0, 0.8, 0.6]] * 2)
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    assert embed(["花"], config)[0].shape == (1, 3)
    with pytest.raises(ValueError, match="local"):
        embed(["未见"], config)


def test_offline_fit_ignores_invalid_inputs_and_is_reproducible():
    cfg = {"backend": "tfidf-svd"}
    base = ["山谷传来几声鸟鸣", "A blue pencil", "another change", "山谷传来几声鸟鸣"]
    X, meta = embed(base, cfg)
    Y, other = embed(base + ["%%%%", ""], cfg, valid=[True] * 4 + [False] * 2)
    np.testing.assert_allclose(X, Y[:4], atol=1e-10)
    assert not Y[-1].any() and meta == other and meta["dry_run"]
    assert embed([" ", ""], cfg)[0].shape == (2, 0)
    assert embed(["单", "单"], cfg)[0].tolist() == [[1], [1]]


def test_proto3_omitted_first_index_resets_per_batch_and_preserves_order(cfg):
    batches = []

    def respond(request):
        batch = json.loads(request.content)["input"]
        batches.append(batch)
        data = [{"embedding": [1, 0]}]
        if len(batch) == 3:
            data.extend([{"index": 2, "embedding": [0, -1]}, {"index": 1, "embedding": [0, 1]}])
        return httpx.Response(200, json={"data": data})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        vectors, _ = embed(["a", "b", "c", "d"], {**cfg, "batch_size": 3}, client=client)
    assert batches == [["a", "b", "c"], ["d"]]
    np.testing.assert_array_equal(vectors, [[1, 0], [0, 1], [0, -1], [1, 0]])


@pytest.mark.parametrize(
    "indices",
    [
        (0, None),  # Only the first item may omit its index.
        (1, None),  # A later item cannot implicitly fill the missing zero.
        (None, None),
        (None, 0),  # Implicit zero collides with explicit zero.
        (1, 1),
        (None, 2),
    ],
)
def test_proto3_missing_or_duplicate_indices_reject_whole_batch(cfg, indices):
    data = [
        {"embedding": [i + 1, 1], **({} if index is None else {"index": index})}
        for i, index in enumerate(indices)
    ]
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"data": data}))
    with httpx.Client(transport=transport) as client, pytest.raises(ValueError, match="indices"):
        embed(["a", "b"], cfg, client=client)
    with sqlite3.connect(cfg["cache"]) as db:
        assert db.execute("SELECT count(*) FROM embeddings").fetchone() == (0,)
