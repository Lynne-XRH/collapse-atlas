"""Small, portable file contracts shared by the CLI stages."""

from __future__ import annotations

import hashlib
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml


def component(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[\w][\w.-]{0,127}", value):
        raise ValueError(f"Invalid path component: {value!r}")
    if value.endswith(".") or re.fullmatch(
        r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", value.split(".")[0], re.IGNORECASE
    ):
        raise ValueError(f"Reserved path component: {value!r}")
    return value


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@contextmanager
def atomic(path: Path):
    """Same-directory replacement also works on Windows after closing the handle."""
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False, mode="wb") as temp:
            staged = Path(temp.name)
            yield temp
        os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def write_json(path: Path, obj: object) -> None:
    with atomic(path) as out:
        out.write((json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())


def load_prompts(path: Path) -> list[dict]:
    bank = yaml.safe_load(path.read_text(encoding="utf-8"))
    if (
        not isinstance(bank, dict)
        or bank.get("version") != 1
        or not isinstance(bank.get("prompts"), list)
    ):
        raise ValueError("Expected a version 1 prompt bank")
    seen = set()
    for prompt in bank["prompts"]:
        if not isinstance(prompt, dict) or not prompt:
            raise ValueError("Expected a prompt object")
        pid = component(prompt.get("id"))
        if pid in seen:
            raise ValueError(f"Duplicate prompt: {pid}")
        seen.add(pid)
        for key in ("zone", "title_en", "title_zh", "prompt_en", "prompt_zh", "collapse_target"):
            if not isinstance(prompt.get(key), str) or not prompt[key].strip():
                raise ValueError(f"Invalid {key} for {pid}")
        if not isinstance(prompt.get("constraints"), dict) or not prompt["constraints"]:
            raise ValueError(f"Missing constraints for {pid}")
        for lang in ("zh", "en"):
            bounds = prompt["constraints"].get(lang)
            if (
                not isinstance(bounds, dict)
                or type(bounds.get("min")) is not int
                or type(bounds.get("max")) is not int
                or not 0 <= bounds["min"] <= bounds["max"]
                or not isinstance(bounds.get("forbidden"), list)
                or not all(isinstance(t, str) and t.strip() for t in bounds["forbidden"])
            ):
                raise ValueError(f"Invalid prompt: {pid}/{lang}")
    if not seen:
        raise ValueError("Empty prompt bank")
    return bank["prompts"]
