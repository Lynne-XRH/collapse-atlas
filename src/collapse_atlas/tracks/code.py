"""Conditional algorithmic diversity. Only the isolated worker executes responses."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from threading import Timer

import numpy as np

from ..metrics import bootstrap_indices, percentile_ci, vendi_score
from ._code_fixtures import fixtures

__all__ = ["evaluate", "fixtures", "summarize"]

_WORKER = Path(__file__).with_name("_code_worker.py").resolve()
_STARTUP_LIMIT = 15.0
_TIMEOUT = 2.0
_STATUSES = {b"passed", b"syntax", b"blocked", b"runtime", b"interface", b"incorrect"}
_PROMPTS = {"K1", "K2", "K3", "K4"}


def evaluate(prompt_id: str, source: str) -> str:
    """Grade one exact response. No markdown repair, generated files or retries."""
    if prompt_id not in _PROMPTS:
        raise ValueError(f"Unknown code prompt: {prompt_id}")
    if not isinstance(source, str) or not source.strip() or len(source) > 6000:
        return "format"
    # Windows may need SystemRoot for DLL discovery. Never inherit API keys, proxies,
    # home paths, the parent PYTHONPATH or the project's working directory.
    env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
    with (
        tempfile.TemporaryDirectory(prefix="atlas-grader-") as cwd,
        subprocess.Popen(
            [sys.executable, "-I", "-B", "-S", str(_WORKER)],
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        ) as process,
    ):
        # No response bytes enter the worker until trusted interpreter setup
        # finishes. Slow imports must not consume the submitted program's budget.
        watchdog = Timer(_STARTUP_LIMIT, process.kill)
        watchdog.start()
        try:
            ready = process.stdout.readline(32)
        finally:
            watchdog.cancel()
            watchdog.join()
        if ready != b"READY\n":
            process.kill()
            return "worker_failure"
        try:
            output, _ = process.communicate(
                json.dumps([prompt_id, source]).encode("ascii"), timeout=_TIMEOUT
            )
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            return "timeout"
    status = output.strip()
    if process.returncode or status not in _STATUSES:
        return "worker_failure"
    return status.decode("ascii")


def _callee(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _family(prompt: str, tree: ast.Module) -> tuple[str, list[str]]:
    """Classify observed operations, ignoring comments and unused import statements."""
    nodes = list(ast.walk(tree))
    aliases = {n.asname: n.name for n in nodes if isinstance(n, ast.alias) and n.asname}
    names = [_callee(n.func) for n in nodes if isinstance(n, ast.Call)]
    calls = Counter(aliases.get(name, name) for name in names)
    attrs = {n.attr for n in nodes if isinstance(n, ast.Attribute)}
    ops = {type(n) for n in nodes}
    functions = [n for n in nodes if isinstance(n, ast.FunctionDef)]
    recursive = any(
        isinstance(n, ast.Call) and _callee(n.func) == f.name
        for f in functions
        for n in ast.walk(f)
    )
    tags = []
    if calls.keys() & {"heappop", "heappush", "heapify", "heappushpop", "heapreplace"}:
        tags.append("heapq")
    if calls.keys() & {"deque", "popleft", "appendleft"}:
        tags.append("deque")
    if calls.keys() & {
        "insort",
        "insort_left",
        "insort_right",
        "bisect",
        "bisect_left",
        "bisect_right",
    }:
        tags.append("bisect")
    if recursive:
        tags.append("recursive")

    if prompt == "K1":
        if ast.Mod in ops and ast.Subscript in ops:
            tags.insert(0, "ring_buffer")
        fallback = "timestamp_list"
    elif prompt == "K2":
        if {"prev", "next"} <= attrs or {"left", "right"} <= attrs:
            tags.insert(0, "linked_list")
        elif "iter" in calls and "next" in calls:
            tags.insert(0, "dict_order")
        elif calls.keys() & {"min", "max"} and "heapq" not in tags:
            tags.insert(0, "timestamp_scan")
        fallback = "list_order"
    elif prompt == "K3":
        entry = next((f for f in functions if f.name == "shortest_path"), None)
        params = [] if entry is None else [a.arg for a in entry.args.posonlyargs + entry.args.args]
        # Look for two seeded search frontiers, one per endpoint. A search
        # with two deque instances need not use conventional variable names.
        seeds = {
            elt.id
            for n in nodes
            if isinstance(n, (ast.Set, ast.List))
            for elt in n.elts
            if isinstance(elt, ast.Name)
        }
        if calls["deque"] >= 2 or (
            len(params) >= 3 and set(params[1:3]) <= seeds and "heapq" not in tags
        ):
            tags.insert(0, "bidirectional")
        elif "heapq" in tags:
            heuristic = calls.keys() & {"abs", "hypot", "dist", "heuristic", "manhattan"}
            tags.insert(0, "astar" if heuristic else "dijkstra")
        elif "deque" in tags:
            tags.insert(0, "bfs")
        elif ast.While in ops and "get" in calls and ast.For in ops and "pop" not in calls:
            tags.insert(0, "relaxation")
        fallback = "grid_traversal"
    else:  # K4
        if "Counter" in calls or any(
            isinstance(n, ast.AugAssign)
            and isinstance(n.target, ast.Subscript)
            and isinstance(n.op, ast.Add)
            for n in nodes
        ):
            tags.insert(0, "counting")
        elif "partition" in calls or (
            recursive
            and ops & {ast.Lt, ast.LtE}
            and ops & {ast.Gt, ast.GtE}
            and (ast.ListComp in ops or ast.While in ops)
        ):
            tags.insert(0, "quickselect")
        elif not tags and "max" in calls and "remove" in calls:
            tags.append("repeated_max")
        fallback = "comparison"
    return (tags[0], tags) if tags else (fallback, [fallback])


def _structure(tree: ast.AST) -> Counter:
    """Preorder control/structure n-grams independent of identifier spellings."""
    tokens = []

    def visit(node):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.expr_context)):
            return
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return
        tokens.append(type(node).__name__)
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return Counter(
        tuple(tokens[i : i + width]) for width in (2, 3, 4) for i in range(len(tokens) - width + 1)
    )


def _features(passed: list[tuple[str, Counter]]) -> np.ndarray:
    # L2-normalize the two blocks separately. Their concatenation gives equal
    # weight to family identity and structural similarity in a cosine kernel.
    columns = {key: i for i, key in enumerate(sorted({k for _, row in passed for k in row}))}
    families = {key: i for i, key in enumerate(sorted({f for f, _ in passed}))}
    matrix = np.zeros((len(passed), len(columns) + len(families)))
    for i, (family, row) in enumerate(passed):
        for key, count in row.items():
            matrix[i, columns[key]] = count
        matrix[i] /= np.linalg.norm(matrix[i])
        matrix[i, len(columns) + families[family]] = 1
    return matrix


def summarize(prompt_id: str, texts: list[str], *, n_boot: int = 200, seed: int = 42) -> dict:
    """Pass@1 over attempts, structural Vendi and family counts over all successes."""
    if prompt_id not in _PROMPTS or not texts:
        raise ValueError("Expected K1–K4 and a nonempty response group")
    failures = Counter()
    representatives = {}
    accepted = []
    outcomes = {}
    passed = np.zeros(len(texts), dtype=bool)
    for i, source in enumerate(texts):
        # One grading run per unique response in this group. Multiplicities are
        # retained for pass@1, the spectrum, the histogram and both intervals.
        if source not in outcomes:
            status = evaluate(prompt_id, source)
            if status == "passed":
                tree = ast.parse(source)
                family, tags = _family(prompt_id, tree)
                representatives.setdefault(
                    family,
                    {
                        "family": family,
                        "tags": tags,
                        "code": source,
                        "sample_index": i,
                    },
                )
                outcomes[source] = (family, _structure(tree))
            else:
                outcomes[source] = status
        item = outcomes[source]
        if isinstance(item, str):
            failures[item] += 1
        else:
            passed[i] = True
            accepted.append(item)
    n_valid = len(accepted)
    pass_rate = float(passed.mean())
    ci = {}
    if n_boot:
        ci["pass_at_1"] = percentile_ci(
            [float(passed[idx].mean()) for idx in bootstrap_indices(len(texts), n_boot, seed)]
        )
    score = ratio = None
    if n_valid:
        features = _features(accepted)
        score = vendi_score(features)
        ratio = (score - 1) / (n_valid - 1) if n_valid > 1 else 0.0
        if n_boot:
            ci["algorithmic_vendi_score"] = percentile_ci(
                [vendi_score(features[idx]) for idx in bootstrap_indices(n_valid, n_boot, seed)]
            )
    return {
        "n_valid": n_valid,
        "pass_at_1": pass_rate,
        "algorithmic_vendi_score": score,
        "algorithmic_vs_ratio": ratio,
        "distinct_families": len(representatives),
        "family_distribution": dict(Counter(family for family, _ in accepted)),
        "representatives": list(representatives.values()),
        "failures": dict(failures),
        "ci95": ci,
    }
