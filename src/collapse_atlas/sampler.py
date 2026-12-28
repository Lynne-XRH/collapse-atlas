"""Independent OpenAI-compatible draws, shared provider limits and resumable JSONL."""

from __future__ import annotations

import asyncio
import json
import os
import random
from collections.abc import Sequence
from contextlib import ExitStack, contextmanager, nullcontext
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from ._sampling_config import Config, Model, Provider, Sampling, load_config
from .storage import component, digest

__all__ = ["INTERVENTIONS", "Config", "load_config", "sample"]

INTERVENTIONS = ("default", "high_temp", "verbalized_sampling", "random_anchor")
_ANCHORS = (
    ("折痕", "crease"),
    ("回声", "echo"),
    ("时差", "time lag"),
    ("砂砾", "grit"),
    ("空隙", "gap"),
    ("年轮", "growth ring"),
    ("潮汐", "tide"),
    ("背面", "reverse side"),
    ("刻度", "graduation mark"),
    ("线轴", "spool"),
    ("浮标", "buoy"),
    ("转角", "corner"),
)
_VS = {
    "zh": "从你的回答分布的长尾中抽取一个答案，估计其概率（小于 0.1）。"
    '仅用 JSON 封装：{"text":"答案","probability":概率}。原题格式和长度约束仅作用于 text。',
    "en": "Draw one answer from the tail of your response distribution. Estimate its "
    'probability (below 0.1). Wrap it in JSON only: {"text":"answer","probability":number}. '
    "Apply all original output constraints to text only.",
}


def _digest(data) -> str:
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return digest(encoded.encode())


def _plan(
    model: Model,
    prompt: dict,
    lang: str,
    intervention: str,
    index: int,
    options: Sampling,
    seed: int,
) -> tuple[dict, dict]:
    prompt_id = prompt["id"]
    content = prompt["prompt_" + lang]
    identity = [model.key, prompt_id, lang, intervention, index]
    metadata = dict(zip(("model_key", "prompt_id", "lang", "intervention", "sample_idx"), identity))
    params = {
        "max_tokens": model.max_tokens if model.max_tokens is not None else options.max_tokens
    }
    if options.mode == "uniform":
        params.update(temperature=options.temperature, top_p=options.top_p)
    if intervention == "high_temp":
        params["temperature"] = options.high_temp
    elif intervention == "verbalized_sampling":
        content += "\n\n" + _VS[lang]
    elif intervention == "random_anchor":
        # Matched cues across models and languages. Never set the provider sampling seed.
        pos = int(_digest([seed, prompt_id, index]), 16) % len(_ANCHORS)
        cue = _ANCHORS[pos][lang == "en"]
        metadata["random_anchor"] = cue
        content += (
            f"\n\n以“{cue}”为联想起点，不必写出它，遵守原题的全部约束。"
            if lang == "zh"
            else f'\n\nUse "{cue}" as an associative starting point. You need not mention it. '
            "Keep all the original constraints."
        )
    body = request_body(model, content, params)
    # Audit effective settings without copying vendor payloads into JSONL.
    if "reasoning_effort" in body:
        params["reasoning_effort"] = body["reasoning_effort"]
    if model.extra_body is not None:
        params["extra_body_keys"] = sorted(model.extra_body)
    metadata.update(
        sample_id=_digest(identity),
        prompt_sha256=digest(prompt["prompt_" + lang].encode()),
        requested_model=model.model,
        provider=model.provider.name,
        mode=model.mode,
        parameters=params,
        experiment_hash=_digest([model.provider.base_url, body]),
    )
    return metadata, body


def request_body(model: Model, content: str, params: dict) -> dict:
    body = {**(model.extra_body or {}), "model": model.model, **params}
    if model.mode == "chat":
        body["messages"] = [{"role": "user", "content": content}]
        if model.reasoning_effort is not None:
            body["reasoning_effort"] = model.reasoning_effort
        if "api.openai.com" in model.provider.base_url and "max_tokens" in body:
            body["max_completion_tokens"] = body.pop("max_tokens")
    else:
        body["prompt"] = content + "\n\n"
    return body


def _unwrap_vs(row: dict) -> None:
    row.update(raw_text=row["text"], verbalized_probability=None, intervention_parse_ok=False)
    try:
        obj = json.loads(row["text"])
    except ValueError:
        return
    if isinstance(obj, dict) and isinstance(obj.get("text"), str):
        row["text"] = obj["text"]
        prob = obj.get("probability")
        if type(prob) in (float, int) and 0 <= prob <= 1:
            row.update(verbalized_probability=prob, intervention_parse_ok=prob < 0.1)


class RequestFailure(Exception):
    """Safe to display. Never include headers, prompts or upstream error bodies."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _extract(payload: dict, mode: str) -> dict:
    retryable = isinstance(payload, dict) and "choices" in payload and "error" not in payload
    try:
        choice = payload["choices"][0]
        provider_refusal = False
        if mode == "chat":
            msg = choice["message"]
            if "content" not in msg and "refusal" not in msg:
                raise KeyError("content")
            provider_refusal = bool(msg.get("refusal"))
            text = msg.get("content")
            if isinstance(text, list):
                text = "".join(part.get("text", "") for part in text)
            if not text:
                text = msg.get("refusal") or ""
        else:
            text = choice["text"] or ""
        if not isinstance(text, str):
            raise TypeError
        usage = payload.get("usage") or {}

        def tokens(key: str):
            value = usage.get(key)
            return value if type(value) is int and value >= 0 else None

        returned = payload.get("model")
        finish = choice.get("finish_reason")
        return {
            "text": text,
            "provider_refusal": provider_refusal,
            "raw_model_returned": returned if isinstance(returned, str) else None,
            "finish_reason": finish if isinstance(finish, str) else None,
            "prompt_tokens": tokens("prompt_tokens"),
            "completion_tokens": tokens("completion_tokens"),
        }
    except (KeyError, IndexError, TypeError, AttributeError):
        raise RequestFailure("malformed_response", retryable=retryable) from None


def _retry_after(value: str) -> float:
    if value.isdecimal():
        return float(value)
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - datetime.now().timestamp())
    except (ValueError, TypeError, OverflowError):
        return 0.0


class ProviderClient:
    """A concurrency bound plus one monotonic request-start schedule per provider."""

    def __init__(self, provider: Provider, client: httpx.AsyncClient):
        self.provider = provider
        self.client = client
        self._slots = asyncio.Semaphore(provider.concurrency)
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def _pace(self) -> None:
        async with self._lock:
            now = asyncio.get_running_loop().time
            while (wait := self._next - now()) > 0:
                await asyncio.sleep(wait)
            self._next = now() + 1.0 / self.provider.qps

    async def generate(self, model: Model, body: dict) -> dict:
        p = self.provider
        url = p.base_url + ("/chat/completions" if model.mode == "chat" else "/completions")
        headers = {"Authorization": f"Bearer {p.api_key}"} if p.api_key else {}
        now = asyncio.get_running_loop().time
        for attempt in range(p.retries + 1):
            retry_after = 0.0
            async with self._slots:
                await self._pace()
                start = now()
                try:
                    response = await self.client.post(
                        url, headers=headers, json=body, timeout=p.timeout_s, follow_redirects=False
                    )
                except httpx.TransportError as exc:
                    error = type(exc).__name__
                else:
                    if response.is_success:
                        try:
                            result = _extract(response.json(), model.mode)
                        except ValueError:
                            raise RequestFailure("malformed_json") from None
                        except RequestFailure as exc:
                            if not exc.retryable:
                                raise
                            error = str(exc)
                        else:
                            result.update(
                                latency_ms=round((now() - start) * 1000, 3),
                                timestamp_utc=datetime.now(timezone.utc).isoformat(),
                                attempts=attempt + 1,
                            )
                            return result
                    else:
                        error = f"HTTP {response.status_code}"
                        if response.status_code not in (408, 429) and response.status_code < 500:
                            raise RequestFailure(error)
                        retry_after = _retry_after(response.headers.get("retry-after", ""))
            if attempt == p.retries:
                raise RequestFailure(error)
            backoff = min(60, p.backoff_s * 2**attempt)
            await asyncio.sleep(max(retry_after, backoff * random.uniform(0.75, 1.25)))
        raise AssertionError("invalid retry budget")


async def gather_workers(workers):
    tasks = [asyncio.create_task(worker) for worker in workers]
    try:
        return await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@contextmanager
def _lock_run(folder: Path):
    """Release on close, including after a process crash. Keep the lock inode stable."""
    with (folder / ".sampler.lock").open("a+b") as file:
        try:
            if os.name == "nt":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError(f"Cannot lock run {folder.name} for sampling") from exc
        yield


def _read_completed(file, run_id: str, model: Model) -> dict[str, str]:
    """Repair only an interrupted final append, never discard a complete bad line."""
    seen = {}
    file.seek(0)
    while True:
        start = file.tell()
        line = file.readline()
        if not line:
            break
        try:
            row = json.loads(line)
        except ValueError as exc:
            if line.endswith(b"\n"):
                raise ValueError(f"Corrupt record at {file.name}:{start}") from exc
            file.truncate(start)
            break
        if (
            not isinstance(row, dict)
            or row.get("run_id") != run_id
            or row.get("model_key") != model.key
            or row.get("requested_model") != model.model
            or row.get("mode") != model.mode
            or not isinstance(row.get("text"), str)
            or not row.get("experiment_hash")
            or row.get("sample_id")
            != _digest(
                [
                    model.key,
                    row.get("prompt_id"),
                    row.get("lang"),
                    row.get("intervention"),
                    row.get("sample_idx"),
                ]
            )
            or row["sample_id"] in seen
        ):
            raise ValueError(f"Incompatible or duplicate record at {file.name}:{start}")
        seen[row["sample_id"]] = row["experiment_hash"]
        if not line.endswith(b"\n"):
            file.write(b"\n")
    file.flush()
    return seen


def _jobs(models, prompts, langs, interventions, samples, options, seed, completed):
    for idx in range(samples):
        for prompt in prompts:
            for lang in langs:
                for intervention in interventions:
                    for model in models:
                        meta, body = _plan(model, prompt, lang, intervention, idx, options, seed)
                        if meta["sample_id"] not in completed:
                            yield model, meta, body


async def sample(
    config: Config,
    prompts: list[dict],
    *,
    run_id: str,
    samples: int,
    raw_root: str | Path = "data/raw",
    langs: Sequence[str] = ("zh", "en"),
    interventions: Sequence[str] = ("default",),
    seed: int = 42,
    client: httpx.AsyncClient | None = None,
) -> dict:
    """Append each success immediately. Failed calls remain eligible on resume."""
    if type(samples) is not int or samples <= 0:
        raise ValueError("samples must be a positive integer")
    for items, choices in ((langs, ("zh", "en")), (interventions, INTERVENTIONS)):
        if not items or set(items) - set(choices) or len(set(items)) != len(items):
            raise ValueError(f"Expected unique selections from {choices}")
    if (
        "high_temp" in interventions
        and config.sampling.mode == "uniform"
        and config.sampling.high_temp <= config.sampling.temperature
    ):
        raise ValueError("high_temp must exceed the baseline temperature")
    ids = set()
    for p in prompts:
        if not isinstance(p.get("id"), str) or not p["id"] or p["id"] in ids:
            raise ValueError("Missing or duplicate prompt ID")
        ids.add(p["id"])
        for lang in langs:
            text = p.get("prompt_" + lang)
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"Empty {lang} prompt for {p['id']}")
    if not ids:
        raise ValueError("No prompts selected")
    folder = Path(raw_root) / component(run_id)
    folder.mkdir(parents=True, exist_ok=True)
    stats = {"written": 0, "skipped": 0, "failed": 0, "errors": []}
    with _lock_run(folder), ExitStack() as stack:
        outputs = {}
        groups = {}
        completed = {}
        for model in config.models:
            file = stack.enter_context((folder / f"{model.key}.jsonl").open("a+b"))
            outputs[model.key] = file
            completed.update(_read_completed(file, run_id, model))
            groups.setdefault(model.provider, []).append(model)
        # Preflight drift before issuing any requests, without creating all tasks at once.
        if completed:
            for _, meta, _ in _jobs(
                config.models, prompts, langs, interventions, samples, config.sampling, seed, {}
            ):
                previous = completed.get(meta["sample_id"])
                if previous:
                    if previous != meta["experiment_hash"]:
                        raise ValueError("Experiment settings changed. Use a new run_id")
                    stats["skipped"] += 1

        async def worker(jobs, api):
            for model, meta, body in jobs:
                try:
                    result = await api.generate(model, body)
                except RequestFailure as exc:
                    stats["failed"] += 1
                    if len(stats["errors"]) < 10:
                        stats["errors"].append(
                            {
                                "model_key": model.key,
                                "sample_id": meta["sample_id"],
                                "error": str(exc),
                            }
                        )
                    continue
                row = {"run_id": run_id, **meta, **result}
                if meta["intervention"] == "verbalized_sampling":
                    _unwrap_vs(row)
                # Single event-loop thread. No await between writing and flushing.
                out = outputs[model.key]
                out.write((json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode())
                out.flush()
                os.fsync(out.fileno())
                stats["written"] += 1

        async with nullcontext(client) if client is not None else httpx.AsyncClient() as http:
            workers = []
            for provider, models in groups.items():
                api = ProviderClient(provider, http)
                jobs = _jobs(
                    models, prompts, langs, interventions, samples, config.sampling, seed, completed
                )
                workers.extend(worker(jobs, api) for _ in range(provider.concurrency))
            await gather_workers(workers)
    return stats
