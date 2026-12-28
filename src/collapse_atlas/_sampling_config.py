"""Parse the experiment plan before allowing any paid requests."""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from .storage import component


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    api_key: str | None = field(repr=False)
    concurrency: int = 2
    qps: float = 1.0
    timeout_s: float = 60.0
    retries: int = 3
    backoff_s: float = 0.5


@dataclass(frozen=True)
class Model:
    key: str
    model: str
    provider: Provider
    mode: str
    input_usd_per_million: float | None
    output_usd_per_million: float | None
    max_tokens: int | None = None
    reasoning_effort: str | None = None
    extra_body: dict | None = field(default=None, repr=False, hash=False)


@dataclass(frozen=True)
class Sampling:
    mode: str = "uniform"
    temperature: float = 0.9
    top_p: float = 1.0
    high_temp: float = 1.3
    max_tokens: int = 384


@dataclass(frozen=True)
class Config:
    models: tuple[Model, ...]
    sampling: Sampling


def _mapping(value, context: str, allowed: set[str] | None = None) -> dict:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{context} must be a mapping")
    if allowed is not None and set(value) - allowed:
        raise ValueError(f"Unexpected field(s) in {context}. Check models.example.yaml")
    return value


def _text(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ValueError(f"Missing or malformed {key}")
    return value


def _number(value, key: str, low=0, high=math.inf, *, positive=False, integer=False):
    if (
        type(value) not in (int, float)
        or (integer and type(value) is not int)
        or not (low <= value <= high)
        or not math.isfinite(value)
        or (positive and value <= 0)
    ):
        raise ValueError(f"Invalid {key}")
    return value


def api_root(name: str, data: dict) -> str:
    base = _text(data, "base_url").rstrip("/")
    parts = urlsplit(base)
    loopback = parts.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        not parts.hostname
        or parts.port == 0
        or any(c.isspace() for c in base)
        or parts.username is not None
        or parts.query
        or parts.fragment
        or (parts.scheme != "https" and not (parts.scheme == "http" and loopback))
        or parts.path.endswith(("/completions", "/embeddings"))
    ):
        raise ValueError(f"{name}: use an HTTPS API root (HTTP allowed on loopback)")
    if not parts.path:
        base += "/v1"
    return base


def _provider(name: str, data: dict) -> Provider:
    component(name)
    _mapping(
        data,
        name,
        {
            "base_url",
            "api_key_env",
            "concurrency",
            "qps",
            "timeout_s",
            "retries",
            "backoff_s",
        },
    )
    base = api_root(name, data)
    if "api_key_env" not in data:
        raise ValueError(f"{name}: set api_key_env or explicitly use null")
    secret = None
    if data["api_key_env"] is not None:
        env = _text(data, "api_key_env")
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", env):
            raise ValueError(f"{name}: api_key_env must name an environment variable")
        secret = os.environ.get(env, "").strip()
        if not secret or not secret.isascii() or not secret.isprintable():
            raise ValueError(f"{name}: missing or invalid environment variable {env}")
    return Provider(
        name,
        base,
        secret,
        _number(data.get("concurrency", 2), "concurrency", 1, integer=True),
        _number(data.get("qps", 1), "qps", positive=True),
        _number(data.get("timeout_s", 60), "timeout_s", positive=True),
        _number(data.get("retries", 3), "retries", 0, 20, integer=True),
        _number(data.get("backoff_s", 0.5), "backoff_s", positive=True),
    )


def _sampling(data: dict) -> Sampling:
    _mapping(data, "sampling", set(Sampling.__dataclass_fields__))
    options = Sampling(**data)
    if options.mode not in ("uniform", "provider_default"):
        raise ValueError("sampling.mode must be uniform or provider_default")
    _number(options.temperature, "temperature", 0, 2)
    _number(options.top_p, "top_p", 0, 1, positive=True)
    _number(options.high_temp, "high_temp", 0, 2, positive=True)
    _number(options.max_tokens, "max_tokens", 1, integer=True)
    return options


def _extra_body(value) -> dict | None:
    if value is None:
        return None
    _mapping(value, "extra_body")
    # Reserve even omitted fields, e.g. temperature in provider_default mode.
    reserved = {
        "model",
        "messages",
        "prompt",
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
        "max_output_tokens",
        "reasoning_effort",
        "seed",
        "stream",
        "n",
        "best_of",
    }
    if reserved.intersection(value):
        raise ValueError("extra_body cannot override core sampling fields")
    try:
        # YAML may also decode dates, non-string nested keys and non-finite numbers.
        if json.loads(json.dumps(value, allow_nan=False, sort_keys=True)) != value:
            raise ValueError
    except (TypeError, ValueError, RecursionError):
        raise ValueError("extra_body must contain JSON values with string keys") from None
    return value


def load_config(path: str | Path, model_keys: Sequence[str] | None = None) -> Config:
    """Read YAML. Only selected models need credentials."""
    try:
        root = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise ValueError("Invalid models YAML") from None
    _mapping(root, "config")
    providers = _mapping(root.get("providers"), "providers")
    models = _mapping(root.get("models"), "models")
    keys = tuple(models) if model_keys is None else tuple(model_keys)
    if not keys or len({component(k).lower() for k in keys}) != len(keys):
        raise ValueError("Model keys must be non-empty and unique ignoring case")
    selected = []
    cache = {}
    for key in keys:
        data = _mapping(
            models.get(key),
            f"model {key}",
            {
                "provider",
                "model",
                "mode",
                "input_usd_per_million",
                "output_usd_per_million",
                "max_tokens",
                "reasoning_effort",
                "extra_body",
            },
        )
        name = _text(data, "provider")
        if name not in cache:
            cache[name] = _provider(name, providers.get(name))
        mode = data.get("mode", "chat")
        if mode not in ("chat", "completions"):
            raise ValueError(f"{key}: mode must be chat or completions")
        prices = [data.get(f"{side}_usd_per_million") for side in ("input", "output")]
        for price in prices:
            if price is not None:
                _number(price, "USD per million")
        limit = data.get("max_tokens")
        if limit is not None:
            _number(limit, "max_tokens", 1, integer=True)
        effort = data.get("reasoning_effort")
        if effort is not None:
            _text(data, "reasoning_effort")
        selected.append(
            Model(
                key,
                _text(data, "model"),
                cache[name],
                mode,
                *prices,
                max_tokens=limit,
                reasoning_effort=effort,
                extra_body=_extra_body(data.get("extra_body")),
            )
        )
    return Config(tuple(selected), _sampling(root.get("sampling", {})))
