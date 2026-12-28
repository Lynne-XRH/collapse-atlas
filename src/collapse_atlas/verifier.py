"""Cheap, repeatable relay health checks. These probes cannot prove model identity."""

from __future__ import annotations

from contextlib import nullcontext
from statistics import fmean

import httpx

from .patterns import is_refusal
from .sampler import Config, Model, ProviderClient, RequestFailure, gather_workers, request_body

_PROBE = "Invent one unlikely new use for a paper clip. Answer in one short sentence only."


def _cost(model: Model, result: dict) -> float | None:
    pin, pout = model.input_usd_per_million, model.output_usd_per_million
    tin, tout = result["prompt_tokens"], result["completion_tokens"]
    if None in (pin, pout, tin, tout):
        return None
    return (tin * pin + tout * pout) / 1_000_000


async def _probe(model: Model, api: ProviderClient, mode: str = "uniform") -> dict:
    # Reserve enough budget for reasoning/thinking tokens before the one-sentence answer.
    params = {"max_tokens": 1024} if mode == "provider_default" else {"temperature": 1.0, "max_tokens": 1024}
    body = request_body(model, _PROBE, params)
    probes = []
    for _ in range(3):
        try:
            result = await api.generate(model, body)
        except RequestFailure as exc:
            probes.append({"error": str(exc)})
        else:
            result["cost_usd"] = _cost(model, result)
            probes.append(result)
    good = [p for p in probes if "error" not in p]
    returned = list(dict.fromkeys(p["raw_model_returned"] for p in good))
    identical = len(good) == 3 and len({p["text"] for p in good}) == 1
    warnings = []
    if len(good) < 3:
        warnings.append("incomplete_probes")
    if any(m and m != model.model for m in returned):
        warnings.append("returned_model_mismatch")
    if any(not m for m in returned):
        warnings.append("missing_returned_model")
    if identical:
        warnings.append("identical_3_of_3")
    empty = sum(not p["text"].strip() for p in good)
    refusal = sum(
        p["provider_refusal"] or p["finish_reason"] == "content_filter" or is_refusal(p["text"])
        for p in good
    )
    if empty:
        warnings.append("empty_replies")
    if refusal:
        warnings.append("suspected_refusals")
    if any(p["prompt_tokens"] is None or p["completion_tokens"] is None for p in good):
        warnings.append("missing_usage")
    if None in (model.input_usd_per_million, model.output_usd_per_million):
        warnings.append("price_unset")

    def mean(key: str):
        values = [p[key] for p in good]
        return fmean(values) if values and None not in values else None

    return {
        "model_key": model.key,
        "requested_model": model.model,
        "raw_models_returned": returned,
        "completed": len(good),
        "failed": 3 - len(good),
        "identical_3_of_3": identical,
        "empty_rate": empty / len(good) if good else None,
        "refusal_rate": refusal / len(good) if good else None,
        "mean_latency_ms": mean("latency_ms"),
        "mean_prompt_tokens": mean("prompt_tokens"),
        "mean_completion_tokens": mean("completion_tokens"),
        "mean_cost_usd": mean("cost_usd"),
        "warnings": warnings,
        "probes": probes,
    }


async def verify(config: Config, *, client: httpx.AsyncClient | None = None) -> list[dict]:
    """Three independent identical open prompts per model, with explicit temperature."""
    async with nullcontext(client) if client is not None else httpx.AsyncClient() as http:
        clients = {p: ProviderClient(p, http) for p in {m.provider for m in config.models}}
        mode = config.sampling.mode
        return await gather_workers(_probe(m, clients[m.provider], mode) for m in config.models)


def format_report(rows: list[dict]) -> str:
    def number(value, spec=".1f"):
        return format(value, spec) if value is not None else "N/A"

    lines = [
        "model key | requested | returned | OK | empty | refusal | mean ms | in/out tokens | USD/call | flags",
        "--- | --- | --- | --- | --- | --- | --- | --- | --- | ---",
    ]
    for row in rows:
        flags = row["warnings"] + [p["error"] for p in row["probes"] if "error" in p]
        lines.append(
            " | ".join(
                (
                    row["model_key"],
                    row["requested_model"],
                    ", ".join(m or "N/A" for m in row["raw_models_returned"]) or "N/A",
                    f"{row['completed']}/3",
                    number(row["empty_rate"], ".1%"),
                    number(row["refusal_rate"], ".1%"),
                    number(row["mean_latency_ms"]),
                    number(row["mean_prompt_tokens"]) + "/" + number(row["mean_completion_tokens"]),
                    number(row["mean_cost_usd"], ".8f"),
                    ", ".join(dict.fromkeys(flags)) or "OK",
                )
            )
        )
    if any(row["identical_3_of_3"] for row in rows):
        lines.append(
            "Three identical outputs suggest possible caching or locked temperature. "
            "Review the probes before drawing conclusions."
        )
    return "\n".join(lines)
