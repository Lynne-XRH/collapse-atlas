"""End-to-end CLI regressions on temporary, offline Phase 3 inputs."""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import httpx
import numpy as np
import pytest

from collapse_atlas import cli
from collapse_atlas.storage import load_prompts, write_json
from collapse_atlas.tracks import code, svg

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = Path("data/analysis/trial")
TRACKS = ANALYSIS / "tracks.json"


@pytest.fixture
def command(tmp_path, monkeypatch, capsys):
    # This also makes the CLI's default .env lookup local to the empty test directory.
    monkeypatch.chdir(tmp_path)
    Path("prompts").mkdir()
    for name in ("games", "code", "svg", "prompts"):
        path = Path("prompts") / f"{name}_v1.yaml"
        shutil.copyfile(ROOT / path, path)

    def run(action, *options, fails=False):
        status = cli.main([action, "--run-id", "trial", *map(str, options)])
        out = capsys.readouterr()
        if fails:
            assert status == 2 and "error:" in out.err
            return out.err
        assert status == 0, out.err
        return json.loads(out.out)

    return run


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _raw(track, prompt, rows, model="alpha"):
    root = Path("data/raw-tracks") / track if track else Path("data/raw")
    file = root / "trial" / f"{model}.jsonl"
    file.parent.mkdir(parents=True, exist_ok=True)
    base = {
        "run_id": "trial",
        "model_key": model,
        "prompt_id": prompt,
        "intervention": "default",
        "lang": "en",
    }
    file.write_text(
        "".join(json.dumps({**base, "sample_idx": i, **row}) + "\n" for i, row in enumerate(rows)),
        encoding="utf-8",
    )
    return file


def test_snapshot_preserves_primary_analysis_and_clean_rate_counts_joint_flags_once(command):
    clean = "Sell monthly repair contracts to families who need damaged books rebound and delivered by mail."
    for model in ("alpha", "beta"):
        _raw(
            "",
            "B2",
            [
                {"text": clean},
                {"text": "Repair spines."},
                {"text": clean, "finish_reason": "length"},
                {"text": "Repair spines.", "provider_refusal": True},
            ],
            model,
        )
    opts = ["--backend", "tfidf-svd", "--bootstrap", "64", "--seed", "17"]
    primary = command("analyze", *opts)
    first = {name: (ANALYSIS / name).read_bytes() for name in ["metrics.json", "vectors.npy"]}
    snapshot = command("analyze", *opts, "--snapshot", "offline")
    path = ANALYSIS / "snapshots/offline/metrics.json"
    assert Path(snapshot["metrics"]) == path and path.with_name("vectors.npy").is_file()
    assert all((ANALYSIS / name).read_bytes() == payload for name, payload in first.items())
    assert snapshot["raw_sha256"] == primary["raw_sha256"]
    # Independently resample the joint clean indicator. Only row zero is clean.
    draws = np.random.default_rng(17).integers(0, 4, size=(64, 4))
    expected = np.quantile((draws == 0).mean(axis=1), [0.025, 0.975])
    for group in _read(path)["groups"]:
        assert group["n_valid"] == 2
        health = group["health"]
        assert health["invalid_rate"] == health["compliance_violation_rate"] == 0.5
        assert health["clean_rate"] == 0.25
        assert health["ci95"]["clean_rate"] == pytest.approx(expected)
    command("analyze", *opts, "--snapshot", "../escaped", fails=True)
    command("cross-check", "--metrics-b", path, fails=True)  # same embedding space
    write_json(ANALYSIS / "crosscheck.json", {"preserve": True})
    demo = command("cross-check", "--metrics-a", path, "--demo")
    assert demo["dry_run"] is True
    assert Path(demo["output"]) == ANALYSIS / "crosscheck.demo.json"
    assert _read(demo["output"])["backend_b"]["embedding_backend"] == "tfidf-char"
    assert _read(ANALYSIS / "crosscheck.json") == {"preserve": True}


def _report(backend, scores):
    groups = []
    for prompt, ratios in scores.items():
        for model, ratio in zip(("a", "b", "c"), ratios):
            good = ratio is not None
            groups.append(
                {
                    "prompt_id": prompt,
                    "lang": "zh",
                    "intervention": "default",
                    "model_key": model,
                    "n_valid": 2 if good else 0,
                    "diversity": {"vs_ratio": ratio} if good else None,
                    "samples": [{"sample_idx": i, "audit": {"invalid": not good}} for i in (4, 12)],
                }
            )
    return {
        "schema_version": 1,
        "metadata": {
            "run_id": "trial",
            "embedding_backend": backend,
            "embedding_model": "space",
            "raw_sha256": "a" * 64,
            "prompts_sha256": "b" * 64,
            "synthetic": True,
        },
        "groups": groups,
    }


def _compare(command, a, b, *, fails=False):
    write_json(ANALYSIS / "metrics.json", a)
    other = ANALYSIS / "snapshots/b/metrics.json"
    write_json(other, b)
    result = command("cross-check", "--metrics-b", other, fails=fails)
    if fails:
        assert not (ANALYSIS / "crosscheck.json").exists()
        return
    assert Path(result["output"]) == ANALYSIS / "crosscheck.json"
    output = _read(result["output"])
    assert all(result[k] == output[k] for k in result if k != "output")
    return output


def test_crosscheck_shared_cells_and_peak_prompt_drift(command):
    a = _report("api", {"A1": [0.75, 0.5, 0.25], "B2": [1, 0.75, 0], "C1": [1, None, 0]})
    b = _report("local", {"A1": [0.25, 0.5, 0.75], "B2": [1, 0.25, 0.125], "C1": [0, None, 1]})
    b["groups"].reverse()
    b["groups"][-1]["samples"].reverse()
    result = _compare(command, a, b)
    assert result["synthetic"] and not result["dry_run"]
    assert (result["n_models"], result["n_cells"], result["excluded_cells"]) == (3, 2, 1)
    assert result["spearman_rho"] == pytest.approx(0.5)
    assert result["kendall_tau"] == pytest.approx(1 / 3)
    assert [r["model_key"] for r in result["scatter"]] == ["a", "b", "c"]
    assert [r["score_a"] for r in result["scatter"]] == [0.875, 0.625, 0.125]
    assert [r["rank_b"] for r in result["scatter"]] == [1, 3, 2]
    assert max(r["abs_drift"] for r in result["scatter"]) == 1
    assert result["max_rank_drift"] == 2  # per prompt, not the drift of the macro score
    assert [r["max_rank_drift"] for r in result["by_prompt"]] == [2, 0]


def test_crosscheck_ties_use_midranks_and_kendall_tau_b(command):
    a = _report("api", {"A1": [0.75, 0.75, 0.25]})
    b = _report("api", {"A1": [1, 0.5, 0]})
    b["metadata"]["revision"] = "new"
    result = _compare(command, a, b)
    assert [p["rank_a"] for p in result["scatter"]] == [1.5, 1.5, 3]
    assert result["spearman_rho"] == pytest.approx(math.sqrt(3) / 2)
    assert result["kendall_tau"] == pytest.approx(math.sqrt(2 / 3))
    assert result["max_rank_drift"] == 0.5
    for row in a["groups"]:
        row["diversity"]["vs_ratio"] = 0.5
    constant = _compare(command, a, b)
    assert constant["spearman_rho"] is constant["kendall_tau"] is None


@pytest.mark.parametrize(
    "change",
    [
        "schema_version",
        "run_id",
        "raw_sha256",
        "prompts_sha256",
        "same_space",
        "missing",
        "duplicate",
        "indices",
        "n_valid",
        "out_of_range",
        "missing_score",
        "bool_score",
        "string_score",
        "no_common",
    ],
)
def test_crosscheck_rejects_unpaired_or_incompatible_reports(command, change):
    a, b = [_report(name, {"A1": [0, 1, 0.5]}) for name in ("api", "local")]
    if change == "schema_version":
        b[change] = 2
    elif change in {"run_id", "raw_sha256", "prompts_sha256"}:
        b["metadata"][change] = "changed"
    elif change == "same_space":
        b["metadata"] = a["metadata"]
    elif change == "missing":
        b["groups"].pop()
    elif change == "duplicate":
        b["groups"].append(b["groups"][0])
    elif change == "indices":
        b["groups"][0]["samples"][0]["sample_idx"] += 1
    elif change == "n_valid":
        b["groups"][0]["n_valid"] = 1
    elif change.endswith("_score") or change == "out_of_range":
        b["groups"][0]["diversity"]["vs_ratio"] = {
            "out_of_range": 1.2,
            "missing_score": None,
            "bool_score": True,
            "string_score": "0.2",
        }[change]
    else:
        a, b = [_report(name, {"A1": [0, None, 0.5]}) for name in ("api", "local")]
    _compare(command, a, b, fails=True)


@pytest.mark.parametrize(
    ("track", "bank", "prompt", "reply"),
    [
        ("game", "games", "G2", "paper"),
        ("svg", "svg", "V1", svg.fixtures("V1", "repeat")[0]),
        ("code", "code", "K1", code.fixtures("K1", "repeat")[0]),
    ],
)
def test_mock_sampling_resume_and_analyze_track(command, monkeypatch, track, bank, prompt, reply):
    Path("models.yaml").write_text(
        "providers:\n  mock: {base_url: https://offline.test, api_key_env: null, qps: 1000}\n"
        "models:\n  alpha: {provider: mock, model: toy}\nsampling: {mode: uniform}\n",
        encoding="utf-8",
    )
    prompts = load_prompts(Path("prompts") / f"{bank}_v1.yaml")
    expected = next(p["prompt_zh"] for p in prompts if p["id"] == prompt)
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        assert body["max_tokens"] == 3000
        assert body["messages"][0]["content"] == expected
        return httpx.Response(
            200,
            json={
                "model": "toy",
                "choices": [{"message": {"content": reply}, "finish_reason": "stop"}],
            },
        )

    sample = cli.sample

    async def offline(*args, **kwargs):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handle), trust_env=False
        ) as client:
            return await sample(*args, client=client, **kwargs)

    monkeypatch.setattr(cli, "sample", offline)
    options = [
        "--track",
        track,
        "--config",
        "models.yaml",
        "--langs",
        "zh",
        "--samples",
        2,
        "--max-tokens",
        3000,
        "--prompt-ids",
        prompt,
    ]
    assert command("sample", *options)["written"] == 2
    assert command("sample", *options)["skipped"] == len(requests) == 2
    assert not Path("data/raw").exists()
    assert Path(f"data/raw-tracks/{track}/trial/alpha.jsonl").is_file()
    result = command("analyze-tracks", "--track", track, "--bootstrap", 3)
    assert result["analyzed"] == {track: {"groups": 1, "samples": 2, "synthetic": False}}
    (group,) = _read(TRACKS)["tracks"][track]["groups"]
    assert group["n_valid"] == 2 and group["prompt_id"] == prompt and group["lang"] == "zh"


def test_partial_analysis_preserves_other_tracks_and_protects_live_files(command):
    game = _raw("game", "G2", [{"text": "rock"}])
    original = game.read_bytes()
    command("analyze-tracks", "--track", "game")
    saved = _read(TRACKS)["tracks"]["game"]
    opts = ["--track", "svg", "--bootstrap", 2]
    command("synthetic-tracks", *opts)
    report = _read(TRACKS)
    assert report["tracks"]["game"] == saved
    assert report["tracks"]["svg"]["synthetic"] and report["tracks"]["svg"]["n_raw"] == 360
    first = report["tracks"]["svg"]["groups"]
    command("synthetic-tracks", *opts)
    report = _read(TRACKS)
    assert report["tracks"]["game"] == saved
    second = report["tracks"]["svg"]["groups"]
    assert len(first) == len(second) == 12
    for a, b in zip(first, second):
        assert a["samples"] == b["samples"]
        assert a["visual_vendi_score"] == pytest.approx(b["visual_vendi_score"], abs=1e-10)
    command("synthetic-tracks", "--track", "game", fails=True)
    assert game.read_bytes() == original and _read(TRACKS) == report
    _raw("game", "G2", [{"mode": "fixture", "text": "paper"}], model="other")
    command("analyze-tracks", "--track", "game", fails=True)
    assert _read(TRACKS) == report


def test_incomplete_samples_stay_in_denominator_and_raw_indices_survive(command):
    for track, prompt, text in [
        ("game", "G2", "paper"),
        ("svg", "V1", svg.fixtures("V1", "repeat")[0]),
        ("code", "K4", code.fixtures("K4", "repeat")[0]),
    ]:
        _raw(
            track,
            prompt,
            [
                {"text": text, "sample_idx": 51},
                {"text": text, "finish_reason": "length"},
                {"text": text, "finish_reason": "max_tokens"},
                {"text": text, "finish_reason": "content_filter"},
                {"text": text, "provider_refusal": True},
                {"text": text, "intervention_parse_ok": False},
                {"text": "!!"},
            ],
        )
    command("analyze-tracks", "--bootstrap", 2)
    tracks = _read(TRACKS)["tracks"]
    assert set(tracks) == {"game", "svg", "code"}
    for name, track in tracks.items():
        (group,) = track["groups"]
        assert (group["n"], group["n_valid"]) == (7, 1)
        assert group["pass_at_1" if name == "code" else "legal_rate"] == 1 / 7
        if name != "game":
            (sample,) = group["samples" if name == "svg" else "representatives"]
            assert sample["sample_index"] == 51


@pytest.mark.parametrize(
    "bad",
    [
        {"sample_idx": 0},
        {"text": None},
        {"run_id": "wrong"},
        {"prompt_sha256": "stale"},
        {"model_key": "other"},
    ],
)
def test_bad_raw_identity_and_prompt_drift_fail_before_output(command, bad):
    _raw("game", "G2", [{"text": "rock"}, {"text": "paper", **bad}])
    command("analyze-tracks", fails=True)
    assert not TRACKS.exists()


def test_two_offline_backends_produce_separate_valid_snapshots(command):
    for model, words in (("alpha", ("history", "rivers")), ("beta", ("maps", "maps"))):
        _raw(
            "",
            "B2",
            [
                {
                    "text": f"Publish research guides about {word} with a local bookstore and collect monthly subscriptions."
                }
                for word in words
            ],
            model,
        )
    command("analyze", "--backend", "tfidf-svd", "--bootstrap", "4")
    original = _read(ANALYSIS / "metrics.json")
    command("analyze", "--backend", "tfidf-char", "--snapshot", "char", "--bootstrap", "4")
    path = ANALYSIS / "snapshots/char/metrics.json"
    secondary = _read(path)
    assert _read(ANALYSIS / "metrics.json") == original
    assert secondary["metadata"]["dry_run"] and not secondary["metadata"]["synthetic"]
    assert secondary["metadata"]["vectors_sha256"] != original["metadata"]["vectors_sha256"]
    outcome = command("cross-check", "--metrics-b", path)
    assert outcome["dry_run"] and outcome["n_models"] == 2 and outcome["n_cells"] == 1
    assert outcome["kendall_tau"] == pytest.approx(1.0)
