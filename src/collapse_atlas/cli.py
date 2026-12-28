"""Stage-oriented command line entry point. All paths are relative to the caller."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import replace
from pathlib import Path

import yaml
from dotenv import load_dotenv

from . import BACKENDS, PROJECTIONS, __version__
from .sampler import INTERVENTIONS, load_config, sample
from .storage import component, load_prompts, write_json
from .track_pipeline import BANKS, prompt_file, raw_root
from .verifier import format_report, verify


def _parser():
    parser = argparse.ArgumentParser(prog="collapse-atlas")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify_p = commands.add_parser("verify", help="Send three paid probes per selected model")
    sample_p = commands.add_parser("sample", help="Append independent model completions")
    synthetic = commands.add_parser("synthetic", help="Write offline stress fixtures for B2")
    analyze_p = commands.add_parser("analyze", help="Audit, embed and score saved responses")
    export = commands.add_parser("export-web", help="Project saved vectors and build a blind pool")
    tracks = commands.add_parser("analyze-tracks", help="Score stored non-language samples")
    fixtures = commands.add_parser("synthetic-tracks", help="Generate and score offline fixtures")
    cross = commands.add_parser("cross-check", help="Compare two embedding analyses of one run")
    cross.add_argument("--metrics-a", type=Path, help="Defaults to the current run metrics")
    other = cross.add_mutually_exclusive_group(required=True)
    other.add_argument("--metrics-b", type=Path)
    other.add_argument("--demo", action="store_true", help="Offline character TF-IDF comparison")
    for cmd in (tracks, fixtures):
        cmd.add_argument("--bootstrap", type=int, default=200)
        cmd.add_argument("--track", choices=tuple(BANKS))
    sample_p.add_argument("--track", choices=("language", *BANKS), default="language")
    sample_p.add_argument(
        "--max-tokens", type=int, help="Override all model and global token limits"
    )
    analyze_p.add_argument("--snapshot", help="Write to analysis/<run>/snapshots/<name>")
    for cmd in (sample_p, verify_p, analyze_p):
        cmd.add_argument("--config", type=Path, default=Path("config/models.yaml"))
        cmd.add_argument("--env", type=Path, default=Path(".env"))
    for cmd in (sample_p, synthetic, analyze_p, export, tracks, fixtures, cross):
        cmd.add_argument("--run-id", required=True)
        cmd.add_argument("--data-dir", type=Path, default=Path("data"))
    for cmd in (sample_p, analyze_p, synthetic, tracks, fixtures):
        cmd.add_argument("--prompts", type=Path)
    for cmd in (sample_p, verify_p):
        cmd.add_argument("--models", nargs="+", metavar="KEY")
    for cmd in (sample_p, analyze_p, tracks, fixtures):
        cmd.add_argument("--seed", type=int, default=42)
    verify_p.add_argument("--report", type=Path, help="Save JSON in addition to the table")
    sample_p.add_argument(
        "--samples", type=int, required=True, help="Total per cell, including resumed rows"
    )
    sample_p.add_argument("--prompt-ids", nargs="+")
    sample_p.add_argument("--langs", nargs="+", choices=("zh", "en"), default=["zh", "en"])
    sample_p.add_argument("--interventions", nargs="+", choices=INTERVENTIONS, default=["default"])
    analyze_p.add_argument(
        "--backend", choices=BACKENDS, help="TF-IDF backends are for offline testing only"
    )
    analyze_p.add_argument("--bootstrap", type=int, default=1000)
    analyze_p.add_argument("--threshold", type=float, default=0.2)
    analyze_p.add_argument("--thresholds", type=float, nargs="+", default=[0.1, 0.2, 0.3])
    analyze_p.add_argument("--tokenizer", choices=("builtin", "jieba"), default="builtin")
    export.add_argument("--projection", choices=PROJECTIONS, default="auto")
    return parser


def _run(args):
    if hasattr(args, "run_id"):
        component(args.run_id)
    if args.command in ("sample", "synthetic", "analyze") and not args.prompts:
        args.prompts = prompt_file(getattr(args, "track", "language"))
    if hasattr(args, "env"):
        load_dotenv(args.env, override=False, interpolate=False)
    if args.command in ("verify", "sample"):
        config = load_config(args.config, args.models)
        if args.command == "verify":
            rows = asyncio.run(verify(config))
            print(format_report(rows))
            if args.report:
                write_json(args.report, rows)
            return int(any(row["failed"] for row in rows))
        if args.max_tokens is not None:
            if args.max_tokens <= 0:
                raise ValueError("max-tokens must be positive")
            config = replace(
                config,
                sampling=replace(config.sampling, max_tokens=args.max_tokens),
                models=tuple(replace(m, max_tokens=None) for m in config.models),
            )
        prompts = load_prompts(args.prompts)
        if args.prompt_ids:
            missing = set(args.prompt_ids) - {p["id"] for p in prompts}
            if missing:
                raise ValueError(f"Unknown prompts: {sorted(missing)}")
            prompts = [p for p in prompts if p["id"] in args.prompt_ids]
        result = asyncio.run(
            sample(
                config,
                prompts,
                run_id=args.run_id,
                samples=args.samples,
                raw_root=raw_root(args.data_dir, args.track),
                langs=args.langs,
                interventions=args.interventions,
                seed=args.seed,
            )
        )
    elif args.command in ("synthetic-tracks", "analyze-tracks"):
        from .track_pipeline import analyze_tracks

        result = analyze_tracks(
            args.data_dir,
            args.run_id,
            track=args.track,
            n_boot=args.bootstrap,
            synthetic=args.command == "synthetic-tracks",
            seed=args.seed,
            prompts_path=args.prompts,
        )
    elif args.command == "cross-check":
        from .crosscheck import cross_check

        result = cross_check(
            args.data_dir, args.run_id, args.metrics_a, args.metrics_b, demo=args.demo
        )
    elif args.command == "synthetic":
        from .synthetic import generate

        result = generate(args.data_dir, args.run_id, args.prompts)
    elif args.command == "analyze":
        from .analyzer import analyze

        if args.backend in ("tfidf-svd", "tfidf-char"):
            cfg = {"backend": args.backend}
        else:
            config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
            if not isinstance(config, dict) or not isinstance(config.get("embedding"), dict):
                raise ValueError("Expected embedding configuration")
            cfg = config["embedding"]
            if args.backend:
                cfg["backend"] = args.backend
        report = analyze(
            args.run_id,
            cfg,
            data_dir=args.data_dir,
            prompts_path=args.prompts,
            threshold=args.threshold,
            thresholds=args.thresholds,
            n_boot=args.bootstrap,
            seed=args.seed,
            tokenizer=args.tokenizer,
            snapshot=args.snapshot,
        )
        folder = args.data_dir / "analysis" / args.run_id
        if args.snapshot is not None:
            folder = folder / "snapshots" / args.snapshot
        result = {
            "metrics": str(folder / "metrics.json"),
            "groups": len(report["groups"]),
            "comparisons": len(report["gaps"]),
            **report["metadata"],
        }
    else:
        from .export_web import export_web

        result = export_web(args.run_id, data_dir=args.data_dir, method=args.projection)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return int(bool(result.get("failed")))


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        return _run(args)
    except yaml.YAMLError:
        print("error: invalid YAML configuration", file=sys.stderr)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        print("Interrupted. Resume sampling with the same run ID.", file=sys.stderr)
        return 130
    return 2


if __name__ == "__main__":
    sys.exit(main())
