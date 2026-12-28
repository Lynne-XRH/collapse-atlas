"""Independent non-language tracks. No embedding backend or provider calls here."""

from __future__ import annotations

import json
from collections import defaultdict
from importlib import import_module
from pathlib import Path

from threadpoolctl import threadpool_limits

from .analyzer import read_raw
from .storage import atomic, component, digest, file_hash, load_prompts, write_json

BANKS = {"game": "games", "code": "code", "svg": "svg"}


def prompt_file(track: str) -> Path:
    return Path("prompts") / f"{BANKS.get(track, 'prompts')}_v1.yaml"


def raw_root(data_dir: Path, track: str) -> Path:
    return data_dir / "raw-tracks" / track if track in BANKS else data_dir / "raw"


def _fixtures(track: str, folder: Path, prompts: list[dict]) -> None:
    module = import_module(".tracks." + track, __package__)
    files = {}
    for i, kind in enumerate(("repeat", "diverse", "noisy")):
        model = f"T{i}_{kind.upper()}"
        lines = []
        for prompt in prompts:
            for idx, text in enumerate(module.fixtures(prompt["id"], kind)):
                row = {
                    "run_id": folder.name,
                    "prompt_id": prompt["id"],
                    "model_key": model,
                    "intervention": "default",
                    "mode": "fixture",
                    "lang": "zh",
                    "sample_idx": idx,
                    "prompt_sha256": digest(prompt["prompt_zh"].encode()),
                    "text": text,
                }
                lines.append(json.dumps(row, ensure_ascii=False) + "\n")
        files[folder / f"{model}.jsonl"] = "".join(lines).encode()
    # Repeating the command is safe. Never overwrite or blend an existing live run.
    for path in folder.glob("*.jsonl"):
        if path not in files or path.read_bytes() != files[path]:
            raise ValueError(f"Refusing to change existing records in {folder}")
    for path, content in files.items():
        if not path.exists():
            with atomic(path) as stream:
                stream.write(content)


def _complete(row):
    return not (
        row.get("finish_reason") in ("length", "max_tokens", "content_filter")
        or row.get("provider_refusal")
        or row.get("intervention_parse_ok") is False
    )


def analyze_tracks(
    data_dir: Path,
    run_id: str,
    *,
    track: str | None = None,
    n_boot: int = 200,
    seed: int = 42,
    synthetic: bool = False,
    prompts_path: Path | None = None,
):
    component(run_id)
    if n_boot < 0 or not 0 <= seed < 2**32:
        raise ValueError("Invalid bootstrap count or seed")
    if (track and track not in BANKS) or (prompts_path and not track):
        raise ValueError("A custom bank requires one --track")
    output = data_dir / "analysis" / run_id / "tracks.json"
    tracks = {}
    if track and output.exists():
        previous = json.loads(output.read_text(encoding="utf-8"))
        if previous["schema_version"] != 1 or previous["run_id"] != run_id:
            raise ValueError("Incompatible previous track analysis")
        tracks.update(previous["tracks"])
    totals = {}
    for name in [track] if track else BANKS:
        folder = raw_root(data_dir, name) / run_id
        if not track and not synthetic and not any(folder.glob("*.jsonl")):
            continue
        module = import_module(".tracks." + name, __package__)
        path = prompts_path or prompt_file(name)
        prompts = load_prompts(path)
        bank = {p["id"]: p for p in prompts}
        if synthetic:
            _fixtures(name, folder, prompts)
        rows = read_raw(folder, bank)
        provenance = {r.get("mode") == "fixture" for r in rows}
        if len(provenance) != 1:
            raise ValueError("Cannot combine simulated and real samples within a track")
        cells = defaultdict(list)
        for row in rows:
            cells[row["prompt_id"], row["model_key"], row["lang"], row["intervention"]].append(row)
        groups = []
        with threadpool_limits(limits=1):
            for (pid, model, lang, arm), batch in cells.items():
                texts = [r["text"] if _complete(r) else "" for r in batch]
                stats = module.summarize(pid, texts, n_boot=n_boot, seed=seed)
                for sample in stats.get("samples", []) + stats.get("representatives", []):
                    sample["sample_index"] = batch[sample["sample_index"]]["sample_idx"]
                groups.append(
                    dict(
                        prompt_id=pid,
                        model_key=model,
                        lang=lang,
                        intervention=arm,
                        n=len(batch),
                        **stats,
                    )
                )
        tracks[name] = {
            "synthetic": provenance.pop(),
            "n_boot": n_boot,
            "seed": seed,
            "n_raw": len(rows),
            "prompts_sha256": file_hash(path),
            "prompts": prompts,
            "groups": groups,
        }
        totals[name] = {
            "groups": len(groups),
            "samples": len(rows),
            "synthetic": tracks[name]["synthetic"],
        }
    if not totals:
        raise ValueError(f"No track data for {run_id}")
    write_json(output, {"schema_version": 1, "run_id": run_id, "tracks": tracks})
    return {"output": str(output), "analyzed": totals}
