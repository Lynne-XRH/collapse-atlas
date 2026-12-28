"""Exercise the real HTTP serialization and run directory, with no network or secrets."""

import asyncio
import hashlib
import itertools
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
import yaml

from collapse_atlas.sampler import INTERVENTIONS, load_config, sample

PROMPTS = [{"id": "A1", "prompt_zh": "试题甲。", "prompt_en": "A prompt."}]


@pytest.fixture
def plan(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCK_KEY", "mock-secret")
    path = tmp_path / "models.yaml"
    path.write_text(
        """providers:
  a:
    base_url: https://example.test
    api_key_env: MOCK_KEY
    qps: 10000
    concurrency: 2
    retries: 1
    backoff_s: 0.001
models:
  first:
    provider: a
    model: chat-id
    input_usd_per_million: 2
    output_usd_per_million: 5
  second:
    provider: a
    model: base-id
    mode: completions
sampling:
  mode: uniform
  temperature: 0.7
  top_p: 0.91
  max_tokens: 128
  high_temp: 1.4
""",
        encoding="utf-8",
    )
    return path


def _response(text="ok", model="chat-id", **message):
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [
                {"message": {"content": text, **message}, "text": text, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 6},
        },
    )


def _read(plan, key="first"):
    rows = (plan.parent / "run" / f"{key}.jsonl").read_text(encoding="utf-8")
    assert "mock-secret" not in rows
    return [json.loads(line) for line in rows.splitlines()]


def _sample(plan, handler, samples=1, keys=("first",), prompts=PROMPTS, **kwargs):
    config = load_config(plan, keys)
    assert "mock-secret" not in repr(config)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await sample(
                config,
                prompts,
                run_id="run",
                raw_root=plan.parent,
                samples=samples,
                client=client,
                **kwargs,
            )

    return asyncio.run(run())


def test_independent_sampling_and_resume(plan):
    calls = []

    def handle(request):
        assert request.headers["Authorization"] == "Bearer mock-secret"
        body = json.loads(request.content)
        assert body["temperature"] == 0.7 and body["top_p"] == 0.91
        assert body["max_tokens"] == 128
        calls.append(body)
        if body["model"] == "chat-id":
            assert request.url.path == "/v1/chat/completions"
            assert len(body["messages"]) == 1
            assert body["messages"][0]["role"] == "user"
            assert body["messages"][0]["content"] in {"试题甲。", "A prompt."}
        else:
            assert request.url.path == "/v1/completions"
            assert "messages" not in body
            assert body["prompt"] in {"试题甲。\n\n", "A prompt.\n\n"}
        return _response("答\n案", body["model"])

    assert _sample(plan, handle, 2, keys=None)["written"] == 8
    result = _sample(plan, handle, 3, keys=None)
    assert result == {"written": 4, "skipped": 8, "failed": 0, "errors": []}
    assert _sample(plan, handle, 3, keys=None)["skipped"] == len(calls) == 12
    rows = _read(plan) + _read(plan, "second")
    assert len({row["sample_id"] for row in rows}) == 12
    for r in rows:
        assert (r["prompt_tokens"], r["completion_tokens"], r["finish_reason"]) == (12, 6, "stop")
        assert r["text"] == "答\n案" and r["requested_model"] == r["raw_model_returned"]
        assert r["latency_ms"] >= 0 and r["attempts"] == 1
        prompt = PROMPTS[0]["prompt_" + r["lang"]]
        assert r["prompt_sha256"] == hashlib.sha256(prompt.encode()).hexdigest()
        assert datetime.fromisoformat(r["timestamp_utc"]).tzinfo == timezone.utc


def test_provider_defaults_and_interventions(plan):
    plan.write_text(plan.read_text().replace("mode: uniform", "mode: provider_default"))
    bodies = []

    def handle(request):
        body = json.loads(request.content)
        assert "top_p" not in body
        bodies.append(body)
        if "JSON" in body["messages"][0]["content"]:
            return _response('{"text":"something unusual","probability":0.02}')
        return _response()

    assert _sample(plan, handle, interventions=INTERVENTIONS)["written"] == 8
    assert [b["temperature"] for b in bodies if "temperature" in b] == [1.4, 1.4]
    rows = _read(plan)
    assert {r["intervention"] for r in rows} == set(INTERVENTIONS)
    for row in rows:
        if row["intervention"] == "verbalized_sampling":
            assert row["intervention_parse_ok"] is True
            assert row["text"] == "something unusual"
            assert row["verbalized_probability"] == 0.02
            assert json.loads(row["raw_text"])["text"] == row["text"]
        if row["intervention"] == "random_anchor":
            assert any(row["random_anchor"] in b["messages"][0]["content"] for b in bodies)


def test_invalid_vs_keeps_response_for_audit(plan):
    _sample(plan, lambda req: _response("bad json"), interventions=["verbalized_sampling"])
    for row in _read(plan):
        assert not row["intervention_parse_ok"]
        assert row["raw_text"] == row["text"] == "bad json"


def test_torn_tail_and_parameter_drift(plan):
    _sample(plan, lambda req: _response("x"), langs=["en"])
    path = plan.parent / "run" / "first.jsonl"
    path.write_bytes(path.read_bytes().rstrip(b"\n"))
    assert _sample(plan, lambda req: _response())["written"] == 1
    path.write_bytes(path.read_bytes() + b'{"text":"\xe4\xb8')
    assert _sample(plan, lambda req: _response(), 2)["skipped"] == 2
    assert len(_read(plan)) == 4
    with pytest.raises(ValueError, match="settings changed"):
        _sample(
            plan,
            lambda req: pytest.fail("paid call before drift check"),
            prompts=[dict(PROMPTS[0], prompt_en="changed")],
        )
    path.write_bytes(path.read_bytes() + b"broken\n")
    with pytest.raises(ValueError, match="Corrupt"):
        _sample(plan, lambda req: pytest.fail("paid call before validation"))


@pytest.mark.parametrize("failure", [429, 503, 408, "transport"])
def test_recoverable_retries(plan, failure):
    calls = []

    def handle(request):
        calls.append(request)
        if len(calls) == 1:
            if failure == "transport":
                raise httpx.ReadTimeout("private error")
            return httpx.Response(failure, headers={"Retry-After": "0"})
        return _response()

    assert _sample(plan, handle, langs=["en"])["written"] == 1
    assert len(calls) == 2 and _read(plan)[0]["attempts"] == 2


@pytest.mark.parametrize(("status", "attempts"), [(401, 1), (307, 1), (503, 2), (200, 1)])
def test_failed_requests_do_not_poison_resume(plan, status, attempts):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(
            status, headers={"Location": "https://example.invalid"}, json={"error": "mock-secret"}
        )

    result = _sample(plan, handle, langs=["zh"])
    assert result["failed"] == 1 and len(calls) == attempts
    assert not _read(plan) and "mock-secret" not in repr(result)
    assert _sample(plan, lambda req: _response(), langs=["zh"])["written"] == 1


def test_limits_are_shared_by_provider_but_independent_between_providers(plan):
    cfg = yaml.safe_load(plan.read_text())
    cfg["providers"]["a"].update(concurrency=1, qps=50)
    cfg["providers"]["b"] = dict(cfg["providers"]["a"], base_url="http://localhost:8080/api/v3")
    cfg["models"]["third"] = {"model": "chat-id", "provider": "b"}
    plan.write_text(yaml.safe_dump(cfg))
    pending = set()
    started = {}
    together = asyncio.Event()

    async def handle(request):
        name = request.url.host
        assert name not in pending
        pending.add(name)
        started.setdefault(name, []).append(time.monotonic())
        if len(pending) == 2:
            together.set()
        await asyncio.wait_for(together.wait(), timeout=2)
        pending.remove(name)
        return _response(model=json.loads(request.content)["model"])

    assert _sample(plan, handle, keys=None)["written"] == 6
    assert len(started["example.test"]) == 4 and len(started["localhost"]) == 2
    for times in started.values():
        assert all(b - a >= 0.015 for a, b in itertools.pairwise(times))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("qps: 10000", "qps: 0"),
        ("concurrency: 2", "concurrency: true"),
        ("first:", "../unsafe:"),
        ("MOCK_KEY", "UNSET_FOR_SAMPLING_TEST"),
        ("api_key_env", "api_key"),
        ("top_p: 0.91", "top_p: 123"),
        ("https:", "http:"),
        ("mode: completions", "mode: completionz"),
    ],
)
def test_config_errors_before_any_calls(plan, before, after):
    plan.write_text(plan.read_text().replace(before, after))
    with pytest.raises(ValueError):
        load_config(plan)


def test_example_config_is_usable(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "placeholder")
    config = load_config(Path(__file__).resolve().parents[1] / "config/models.example.yaml")
    assert config.models[0].provider.base_url.endswith("/v1")


def _verify(plan, handler):
    from collapse_atlas.verifier import verify

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await verify(load_config(plan, ["first"]), client=client)

    return asyncio.run(run())[0]


def test_verifier_reports_possible_locked_temperature(plan):
    from collapse_atlas.verifier import format_report

    calls = []

    def handle(request):
        calls.append(json.loads(request.content))
        return _response("frozen answer", "other-model")

    row = _verify(plan, handle)
    assert len(calls) == 3 and calls[0] == calls[1] == calls[2]
    assert calls[0]["temperature"] > 0
    assert set(row["warnings"]) == {"returned_model_mismatch", "identical_3_of_3"}
    assert row["identical_3_of_3"] and row["completed"] == 3
    assert row["mean_cost_usd"] == pytest.approx((2 * 12 + 5 * 6) / 1e6)
    assert row["mean_latency_ms"] >= 0
    assert "0.00005400" in format_report([row])


def test_verifier_handles_missing_usage_empty_and_refusal(plan):
    replies = iter(
        [
            _response(None, refusal="unusual wording"),
            _response("  "),
            httpx.Response(
                200, json={"choices": [{"message": {"content": "I cannot assist with that."}}]}
            ),
        ]
    )
    row = _verify(plan, lambda req: next(replies))
    assert not row["identical_3_of_3"]
    assert row["mean_cost_usd"] is None and row["mean_prompt_tokens"] is None
    assert row["empty_rate"] == pytest.approx(1 / 3)
    assert row["refusal_rate"] == pytest.approx(2 / 3)
    assert {
        "missing_usage",
        "missing_returned_model",
        "empty_replies",
        "suspected_refusals",
    } <= set(row["warnings"])


def test_no_false_lock_warning_on_http_errors(plan):
    row = _verify(plan, lambda req: httpx.Response(403))
    assert row["warnings"] == ["incomplete_probes"]
    assert row["empty_rate"] is row["refusal_rate"] is row["mean_cost_usd"] is None
    assert row["failed"] == 3 and not row["identical_3_of_3"]


def test_cli_verify_and_sample_without_network(plan, monkeypatch, capsys):
    from collapse_atlas.cli import main

    calls = []

    def handle(request):
        calls.append(request)
        return _response(f"reply {len(calls)}")

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda: async_client(transport=httpx.MockTransport(handle))
    )
    report = plan.parent / "verify.json"
    args = ["--config", str(plan), "--models", "first", "--env", str(plan.parent / ".env")]
    assert main(["verify", *args, "--report", str(report)]) == 0
    rows = json.loads(report.read_text(encoding="utf-8"))
    assert not rows[0]["warnings"] and "mock-secret" not in repr(rows)
    assert "USD/call" in capsys.readouterr().out
    prompts = Path(__file__).resolve().parents[1] / "prompts/prompts_v1.yaml"
    command = [
        "sample",
        *args,
        "--run-id",
        "pilot",
        "--samples",
        "1",
        "--prompts",
        str(prompts),
        "--prompt-ids",
        "A1",
        "--data-dir",
        str(plan.parent),
    ]
    assert main(command) == 0
    assert json.loads(capsys.readouterr().out)["written"] == 2
    assert main(command) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == 2
    assert len(calls) == 5


def test_incomplete_http_200_choices_retry_same_sample_until_recovered(plan):
    plan.write_text(plan.read_text().replace("retries: 1", "retries: 2"))
    responses = iter(
        [
            httpx.Response(200, json={"choices": [{"message": {"role": "assistant"}}]}),
            httpx.Response(200, json={"choices": []}),
            _response("recovered"),
        ]
    )
    requests = []

    def handle(request):
        requests.append(request.content)
        return next(responses)

    result = _sample(plan, handle, langs=["en"])
    assert result == {"written": 1, "skipped": 0, "failed": 0, "errors": []}
    assert len(requests) == 3 and len(set(requests)) == 1
    assert [(r["text"], r["attempts"]) for r in _read(plan)] == [("recovered", 3)]


@pytest.mark.parametrize(
    ("payload", "attempts"),
    [
        ({"choices": []}, 2),
        ({"choices": [{"message": {}}]}, 2),
        ({"error": {"message": "mock-secret"}}, 1),
        ({"error": {"message": "mock-secret"}, "choices": []}, 1),
    ],
)
def test_http_200_incomplete_choices_respect_retry_budget_and_error_precedence(
    plan, payload, attempts
):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json=payload)

    result = _sample(plan, handle, langs=["zh"])
    assert len(calls) == attempts
    assert result["failed"] == 1 and result["written"] == 0
    assert "mock-secret" not in repr(result) and not _read(plan)


def _set_model(plan, key="first", **settings):
    cfg = yaml.safe_load(plan.read_text(encoding="utf-8"))
    cfg["models"][key].update(settings)
    plan.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")


def test_model_options_are_scoped_and_only_public_parameters_are_logged(plan):
    from jsonschema import Draft202012Validator

    vendor = {"thinking": {"type": "disabled", "value": "private-value"}, "enable_thinking": False}
    _set_model(plan, max_tokens=1024, reasoning_effort="low", extra_body=vendor)
    _set_model(plan, "second", reasoning_effort="high")
    cfg = load_config(plan)
    chat, base = cfg.models
    assert (chat.max_tokens, chat.reasoning_effort, chat.extra_body) == (1024, "low", vendor)
    assert base.max_tokens is base.extra_body is None
    assert "private-value" not in repr(cfg)
    bodies = {}

    def handle(request):
        body = json.loads(request.content)
        bodies[body["model"]] = body
        return _response(model=body["model"])

    assert _sample(plan, handle, keys=None, langs=["zh"])["written"] == 2
    common = {"temperature": 0.7, "top_p": 0.91}
    params = {**common, "max_tokens": 1024, "reasoning_effort": "low"}
    assert bodies["chat-id"] == {
        "model": "chat-id",
        "messages": [{"role": "user", "content": "试题甲。"}],
        **params,
        **vendor,
    }
    assert bodies["base-id"] == {
        "model": "base-id",
        "prompt": "试题甲。\n\n",
        **common,
        "max_tokens": 128,
    }
    row = _read(plan)[0]
    assert row["parameters"] == {**params, "extra_body_keys": ["enable_thinking", "thinking"]}
    assert _read(plan, "second")[0]["parameters"] == {**common, "max_tokens": 128}
    assert "private-value" not in json.dumps(row)
    schema = Path(__file__).resolve().parents[1] / "docs/schema-v1.json"
    Draft202012Validator(json.loads(schema.read_text(encoding="utf-8"))).validate(row)

    # Same JSON object in a different key order must resume without issuing a request.
    _set_model(plan, extra_body=dict(reversed(vendor.items())))
    assert _sample(plan, lambda _: pytest.fail("unexpected request"), langs=["zh"])["skipped"] == 1
    for change in [
        {"reasoning_effort": "high"},
        {"max_tokens": 2000},
        {"extra_body": {**vendor, "enable_thinking": True}},
    ]:
        _set_model(
            plan, **({"reasoning_effort": "low", "max_tokens": 1024, "extra_body": vendor} | change)
        )
        with pytest.raises(ValueError, match="settings changed"):
            _sample(plan, lambda _: pytest.fail("changed experiment"), langs=["zh"])


def test_legacy_run_and_explicit_nulls_preserve_request_identity(plan):
    def handle(request):
        assert json.loads(request.content) == {
            "model": "chat-id",
            "messages": [{"role": "user", "content": "A prompt."}],
            "temperature": 0.7,
            "top_p": 0.91,
            "max_tokens": 128,
        }
        return _response()

    assert _sample(plan, handle, langs=["en"])["written"] == 1
    old = _read(plan)[0]
    assert old["parameters"] == {"temperature": 0.7, "top_p": 0.91, "max_tokens": 128}
    assert old["sample_id"] == hashlib.sha256(b'["first","A1","en","default",0]').hexdigest()
    _set_model(plan, max_tokens=None, reasoning_effort=None, extra_body=None)
    assert _sample(plan, lambda _: pytest.fail("legacy resampling"), langs=["en"])["skipped"] == 1


@pytest.mark.parametrize(
    "field",
    [
        "model",
        "messages",
        "prompt",
        "temperature",
        "top_p",
        "max_tokens",
        "reasoning_effort",
        "seed",
        "stream",
        "n",
        "max_completion_tokens",
    ],
)
def test_extra_body_cannot_override_core_fields(plan, field):
    _set_model(plan, extra_body={field: "private-value"})
    with pytest.raises(ValueError, match="extra_body") as err:
        load_config(plan)
    assert "private-value" not in str(err.value)


@pytest.mark.parametrize(
    "settings",
    [
        {"max_tokens": 0},
        {"max_tokens": True},
        {"max_tokens": 1.5},
        {"reasoning_effort": ""},
        {"reasoning_effort": False},
        {"extra_body": []},
        {"extra_body": {"flag": float("nan")}},
        {"extra_body": {"x": {1: False}}},
    ],
)
def test_invalid_model_options_fail_at_load_time(plan, settings):
    _set_model(plan, **settings)
    with pytest.raises(ValueError):
        load_config(plan)


def test_cli_limit_overrides_model_and_global_including_high_temp(plan, monkeypatch):
    from collapse_atlas.cli import main

    _set_model(plan, max_tokens=512, extra_body={"enable_thinking": False})
    bodies = []

    def handle(request):
        bodies.append(json.loads(request.content))
        return _response()

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda: client(transport=httpx.MockTransport(handle)))
    prompts = Path(__file__).resolve().parents[1] / "prompts/prompts_v1.yaml"
    args = ["--config", str(plan), "--env", str(plan.parent / ".env"), "--prompts", str(prompts)]
    args += ["--prompt-ids", "A1", "--langs", "en", "--run-id", "override", "--samples", "1"]
    args += ["--data-dir", str(plan.parent), "--max-tokens", "2048", "--interventions", "high_temp"]
    assert main(["sample", *args]) == 0
    assert len(bodies) == 2
    assert all(b["max_tokens"] == 2048 and b["temperature"] == 1.4 for b in bodies)
    assert all("reasoning_effort" not in b for b in bodies)
    assert next(b for b in bodies if b["model"] == "chat-id")["enable_thinking"] is False
