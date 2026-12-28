"""Validate serialized v1 contracts against freshly produced files, never checked-in snapshots."""

import asyncio
import json
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
from jsonschema import Draft202012Validator

from collapse_atlas.analyzer import analyze
from collapse_atlas.export_web import export_web
from collapse_atlas.sampler import INTERVENTIONS, load_config, sample
from collapse_atlas.storage import load_prompts
from collapse_atlas.synthetic import generate

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "prompts/prompts_v1.yaml"
SCHEMA = json.loads((ROOT / "docs/schema-v1.json").read_text(encoding="utf-8"))


def validator(name):
    return Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": f"#/$defs/{name}"})


def outputs(data):
    analyze("trial", {"backend": "tfidf-svd"}, data_dir=data, prompts_path=BANK, n_boot=5)
    paths = export_web("trial", data_dir=data, method="pca")
    files = {
        "Metrics": data / "analysis/trial/metrics.json",
        "Atlas": Path(paths["atlas"]),
        "Arena": Path(paths["arena"]),
        "ArenaKey": Path(paths["private_key_path"]),
    }
    return {name: json.loads(path.read_text(encoding="utf-8")) for name, path in files.items()}


def records(data):
    for path in (data / "raw/trial").glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            yield json.loads(line)


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory):
    directory = tmp_path_factory.mktemp("contracts")
    generate(directory, "trial", BANK)
    return outputs(directory), list(records(directory))


def test_v1_contracts_match_full_synthetic_run(artifacts):
    Draft202012Validator.check_schema(SCHEMA)
    objects, raw = artifacts
    root = Draft202012Validator(SCHEMA)
    line = validator("RawRecord")
    assert len(raw) == 240
    for record in raw:
        line.validate(record)
    root.validate(raw[0])
    for name, obj in objects.items():
        validator(name).validate(obj)
        root.validate(obj)


def test_live_shapes_allow_missing_usage_and_all_invalid_batches(tmp_path):
    path = tmp_path / "models.yaml"
    path.write_text(
        """providers:
  mock: {base_url: https://mock.invalid/v1, api_key_env: null, qps: 10000}
models:
  chat: {model: example, provider: mock}
  base: {model: example, provider: mock, mode: completions}
sampling: {mode: provider_default}
""",
        encoding="utf-8",
    )

    async def run():
        def empty_reply(request):
            choice = {"message": {"content": ""}} if "/chat/" in request.url.path else {"text": ""}
            return httpx.Response(200, json={"choices": [choice]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(empty_reply)) as client:
            return await sample(
                load_config(path),
                load_prompts(BANK)[:1],
                run_id="trial",
                samples=1,
                langs=["en"],
                interventions=INTERVENTIONS,
                raw_root=tmp_path / "raw",
                client=client,
            )

    assert asyncio.run(run())["written"] == 2 * len(INTERVENTIONS)
    for row in records(tmp_path):
        validator("RawRecord").validate(row)
        assert row["prompt_tokens"] is row["completion_tokens"] is None
    for name, obj in outputs(tmp_path).items():
        validator(name).validate(obj)


def test_arena_schema_excludes_identifiers_at_every_level(artifacts):
    objects, _ = artifacts
    arena = deepcopy(objects["Arena"])
    prompt = arena["prompts"][0]
    check = validator("Arena")
    for node in [arena, arena["metadata"], prompt, prompt["pools"], prompt["pools"]["en"][0]]:
        node["model_key"] = "model identity"
        assert not check.is_valid(arena)
        del node["model_key"]
    assert check.is_valid(arena)


def test_malformed_data_fails_the_relevant_contract(artifacts):
    objects, raw = artifacts
    assert not validator("RawRecord").is_valid({**raw[0], "sample_idx": -1})
    assert not validator("RawRecord").is_valid({**raw[0], "sample_id": "invalid"})
    bad_key = {
        **objects["ArenaKey"],
        "answers": {"guessable": next(iter(objects["ArenaKey"]["answers"].values()))},
    }
    assert not validator("ArenaKey").is_valid(bad_key)
    for name in ("Metrics", "Atlas", "Arena"):
        doc = deepcopy(objects[name])
        doc["metadata"]["dry_run"] = False
        assert not validator(name).is_valid(doc)
        doc["metadata"]["dry_run"] = True
        del doc["metadata"]["synthetic"]
        assert not validator(name).is_valid(doc)
    atlas = deepcopy(objects["Atlas"])
    atlas["prompts"][0]["points"][0]["x"] = None
    assert not validator("Atlas").is_valid(atlas)
    report = deepcopy(objects["Metrics"])
    report["groups"][0]["diversity"]["ci95"]["vendi_score"] = [1]
    assert not validator("Metrics").is_valid(report)
