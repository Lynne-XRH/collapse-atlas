import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from collapse_atlas.analyzer import analyze
from collapse_atlas.cli import main
from collapse_atlas.export_web import export_web, project
from collapse_atlas.storage import component, load_prompts, write_json
from collapse_atlas.synthetic import generate, responses

BANK = Path(__file__).resolve().parents[1] / "prompts/prompts_v1.yaml"


def raw(directory, specs):
    path = directory / "raw/trial/m.jsonl"
    path.parent.mkdir(parents=True)
    with path.open("w", encoding="utf-8") as stream:
        for lang, idx, text, extra in specs:
            row = {
                "run_id": "trial",
                "model_key": "m",
                "prompt_id": "B2",
                "lang": lang,
                "intervention": "default",
                "sample_idx": idx,
                "text": text,
                **extra,
            }
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def measure(directory):
    return analyze(
        "trial", {"backend": "tfidf-svd"}, data_dir=directory, prompts_path=BANK, n_boot=12
    )


def test_complete_cases_paired_only_by_index(tmp_path):
    en = responses("en")["S2_HIGH_DIVERSITY"]
    zh = responses("zh")["S2_HIGH_DIVERSITY"]
    raw(
        tmp_path,
        [
            ("en", 8, en[3], {}),
            ("zh", 2, zh[0], {}),
            ("zh", 9, zh[0], {}),
            ("en", 1, en[0], {}),
            ("en", 2, en[0], {}),
            ("zh", 8, zh[0], {}),
            ("zh", 1, zh[1], {"provider_refusal": True}),
            ("en", 9, en[2], {"finish_reason": "length"}),
            (
                "zh",
                7,
                zh[0],
                {"intervention": "verbalized_sampling", "intervention_parse_ok": False},
            ),
        ],
    )
    r = measure(tmp_path)
    gap, empty = r["gaps"]
    assert gap["paired_indices"] == [2, 8] and gap["unpaired_en"] == gap["unpaired_zh"] == 1
    assert gap["vs_zh"] == pytest.approx(1) and gap["gap"] < 0
    assert empty["n_pairs"] == 0 and empty["significant"] is None
    assert r["groups"][0]["health"]["truncated_rate"] == 0.25
    assert r["groups"][1]["health"]["refusal_rate"] == 0.25
    assert r["groups"][2]["health"]["intervention_parse_rate"] == 1


def test_all_empty_is_audited_without_artificial_diversity(tmp_path):
    raw(tmp_path, [("zh", 1, "", {}), ("en", 3, "  ", {})])
    r = measure(tmp_path)
    assert all(g["structure"] is g["diversity"] is None for g in r["groups"])
    assert r["gaps"][0]["gap"] is None
    result = export_web("trial", data_dir=tmp_path)
    assert result["anonymous"] == 0 and result["projections"] == {"B2": "none"}
    points = json.loads(Path(result["atlas"]).read_text(encoding="utf-8"))["prompts"][0]["points"]
    assert all(not p["projected"] and p["invalid"] for p in points)


@pytest.mark.parametrize(
    "change",
    [
        {"run_id": "other"},
        {"prompt_sha256": "wrong"},
        {"sample_idx": -1},
        {"lang": "bad"},
        {"prompt_id": "E8"},
        {"model_key": "else"},
        {},
    ],
)
def test_bad_or_duplicate_raw_never_enters_analysis(tmp_path, change):
    raw(tmp_path, [("en", 1, "test", {}), ("en", 1, "test", change)])
    with pytest.raises(ValueError, match="m.jsonl:2"):
        measure(tmp_path)


def test_snapshot_integrity_and_atomic_file(tmp_path):
    raw(tmp_path, [("zh", 1, responses("zh")["S0_PARROT"][0], {})])
    measure(tmp_path)
    path = tmp_path / "analysis/trial"
    old = (path / "metrics.json").read_bytes()
    with pytest.raises(ValueError):
        write_json(path / "metrics.json", {"invalid": float("nan")})
    assert (path / "metrics.json").read_bytes() == old
    (path / "vectors.npy").write_bytes(b"interrupted copy")
    with pytest.raises(ValueError, match="checksum"):
        export_web("trial", data_dir=tmp_path)


@pytest.mark.parametrize("bad", ["..", "../file", "x/y", "NUL", "com1.log", "x.", ".secret"])
def test_portable_run_id(bad):
    with pytest.raises(ValueError):
        component(bad)


def test_projection_backends_and_fallback(monkeypatch):
    monkeypatch.setenv("LOKY_MAX_CPU_COUNT", "1")
    vectors = np.eye(7)
    monkeypatch.setitem(sys.modules, "umap", None)
    assert project(vectors, "auto", 17)[1] == "pca"
    assert project(np.ones((2, 1)), "pca", 17)[1] == "constant"
    with pytest.raises(ValueError, match="UMAP"):
        project(vectors, "umap", 17)
    coords, used = project(vectors, "tsne", 17)
    assert used == "tsne" and coords.shape == (7, 2) and np.isfinite(coords).all()
    np.testing.assert_allclose(project(vectors, "tsne", 17)[0], coords)

    class MockUMAP:
        def __init__(self, **kwargs):
            assert kwargs["random_state"] == 17 and kwargs["n_jobs"] == 1

        def fit_transform(self, X):
            return X[:, :2]

    monkeypatch.setitem(sys.modules, "umap", SimpleNamespace(UMAP=MockUMAP))
    coords, used = project(vectors, "auto", 17)
    assert used == "umap"
    np.testing.assert_equal(coords, vectors[:, :2])


def test_synthetic_and_cli_safeguards(tmp_path, capsys):
    generate(tmp_path, "trial", BANK)
    with pytest.raises(ValueError, match="fresh"):
        generate(tmp_path, "trial", BANK)
    assert (
        main(
            [
                "analyze",
                "--run-id",
                "trial",
                "--backend",
                "tfidf-svd",
                "--prompts",
                str(BANK),
                "--data-dir",
                str(tmp_path),
                "--threshold",
                "nan",
            ]
        )
        == 2
    )
    assert "threshold" in capsys.readouterr().err
    bad = tmp_path / "bad.yaml"
    bad.write_text("version: 1\nprompts: []", encoding="utf-8")
    with pytest.raises(ValueError):
        load_prompts(bad)
