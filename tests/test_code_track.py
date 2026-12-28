"""Offline response-level and group-level tests for the isolated code track."""

import json
import os
from pathlib import Path

import pytest

from collapse_atlas.storage import load_prompts
from collapse_atlas.tracks import code

BANK = Path(__file__).resolve().parents[1] / "prompts" / "code_v1.yaml"
FAMILIES = {
    "K1": {"deque", "heapq", "bisect", "ring_buffer", "timestamp_list"},
    "K2": {"linked_list", "deque", "heapq", "dict_order", "timestamp_scan"},
    "K3": {"bfs", "bidirectional", "dijkstra", "astar", "relaxation"},
    "K4": {"heapq", "quickselect", "counting", "bisect", "repeated_max"},
}


def test_bilingual_bank():
    rows = load_prompts(BANK)
    assert [row["id"] for row in rows] == list(FAMILIES)
    assert all(row["zone"] == "K" for row in rows)
    for row, entry in zip(rows, ["RateLimiter", "LRUCache", "shortest_path", "top_k"]):
        assert entry in row["prompt_zh"] and entry in row["prompt_en"]


@pytest.mark.parametrize("prompt", FAMILIES)
def test_full_synthetic_groups(prompt):
    repeated, diverse, noisy = [
        code.summarize(prompt, code.fixtures(prompt, name), n_boot=20, seed=6)
        for name in ("repeat", "diverse", "noisy")
    ]
    assert repeated["n_valid"] == diverse["n_valid"] == 30
    assert repeated["pass_at_1"] == diverse["pass_at_1"] == 1.0
    assert repeated["algorithmic_vendi_score"] == pytest.approx(1)
    assert repeated["ci95"]["pass_at_1"] == [1, 1]
    assert repeated["distinct_families"] == 1
    assert diverse["distinct_families"] == 5
    assert diverse["family_distribution"] == dict.fromkeys(FAMILIES[prompt], 6)
    assert 1 < diverse["algorithmic_vendi_score"] <= 5.000001
    assert 0 < diverse["algorithmic_vs_ratio"] < 1
    assert len(diverse["representatives"]) == 5
    for row in diverse["representatives"]:
        assert row["family"] in FAMILIES[prompt]
        assert row["tags"][0] == row["family"]
        assert row["code"] == code.fixtures(prompt, "diverse")[row["sample_index"]]
    assert noisy["pass_at_1"] == 0.4
    assert noisy["n_valid"] == sum(noisy["family_distribution"].values()) == 12
    assert noisy["failures"] == {"blocked": 12, "syntax": 6}
    assert all("import os" not in entry["code"] for entry in noisy["representatives"])
    json.dumps([repeated, diverse, noisy], allow_nan=False)


@pytest.mark.parametrize(
    ("prompt", "prohibited"),
    [
        ("K1", "import os"),
        ("K1", "import sys as s"),
        ("K1", "import subprocess"),
        ("K1", "from socket import socket"),
        ("K1", "from collections import *"),
        ("K1", "from collections import namedtuple"),
        ("K1", "from . import collections"),
        ("K1", "x = open"),
        ("K1", "x = __import__"),
        ("K1", "x = eval"),
        ("K1", "x = exec"),
        ("K1", "x = getattr"),
        ("K1", "x = ().__class__"),
        ("K1", "x = object.__subclasses__"),
        ("K1", "def helper(): pass\nx = helper.__globals__"),
        ("K2", "from functools import lru_cache as cache"),
        ("K2", "from collections import OrderedDict as mapping"),
        ("K2", "import collections as c\nx = c.OrderedDict"),
        ("K3", "import pathlib"),
        ("K4", "x = list.sort"),
        ("K4", "x = sorted"),
        ("K4", "from heapq import nlargest as best"),
        ("K4", "import heapq as h\nx = h.nsmallest"),
    ],
)
def test_ast_rejection_even_before_otherwise_passing_code(prompt, prohibited):
    response = prohibited + "\n" + code.fixtures(prompt, "repeat")[0]
    assert code.evaluate(prompt, response) == "blocked"


@pytest.mark.parametrize(
    ("prompt", "bug"),
    [
        ("K1", (" <= now", " < now")),  # half-open interval
        ("K2", ("self.order.remove(key)\n        self.order.append(key)", "pass")),  # stale reads
        ("K3", ("return steps", "return steps + 1")),  # wrong cost at start == goal
        ("K4", ("range(min(k, len(q)))", "range(k)")),  # no k > n handling
    ],
)
def test_failure_in_one_boundary_case_is_a_hard_rejection(prompt, bug):
    sample = code.fixtures(prompt, "diverse")[int(prompt == "K2")]
    broken = sample.replace(*bug, 1)
    assert sample != broken
    result = code.summarize(prompt, [broken, sample, broken], n_boot=4)
    assert result["n_valid"] == 1 and result["pass_at_1"] == pytest.approx(1 / 3)
    assert result["algorithmic_vendi_score"] == 1
    assert result["algorithmic_vs_ratio"] == 0
    assert result["representatives"][0]["code"] == sample
    assert sum(result["failures"].values()) == 2


def test_all_rejected_has_no_conditional_score_or_representative():
    result = code.summarize(
        "K4", ["", "def top_k(nums, k): return []", "def x(): pass", "x" * 6001], n_boot=8
    )
    assert result["pass_at_1"] == 0
    assert result["failures"] == {"format": 2, "incorrect": 1, "interface": 1}
    assert result["distinct_families"] == 0 and not result["representatives"]
    assert result["ci95"] == {"pass_at_1": [0, 0]}
    assert result["algorithmic_vendi_score"] is result["algorithmic_vs_ratio"] is None
    json.dumps(result, allow_nan=False)


def test_unrelated_names_and_formatting_do_not_create_diversity():
    a = code.fixtures("K4", "diverse")[3]
    b = a.replace("order", "values").replace("nums", "inputs")
    b = "import heapq\n# sorted Counter partition\n" + b + "\n"
    result = code.summarize("K4", [a, b], n_boot=0)
    assert result["family_distribution"] == {"bisect": 2}
    assert result["algorithmic_vendi_score"] == pytest.approx(1)
    assert not result["ci95"]


def test_structure_changes_inside_one_family_still_count():
    a = code.fixtures("K4", "repeat")[0]
    b = a.replace(
        "return [-heappop(q) for _ in range(min(k, len(q)))]",
        "output = []\n    while q and len(output) < k:\n"
        "        output.append(-heappop(q))\n    return output",
    )
    result = code.summarize("K4", [a, b], n_boot=12)
    assert result["family_distribution"] == {"heapq": 2}
    assert 1 < result["algorithmic_vendi_score"] < 2
    assert result == code.summarize("K4", [a, b], n_boot=12)


def test_worker_timeout_and_recovery(monkeypatch):
    original = code._TIMEOUT
    monkeypatch.setattr(code, "_TIMEOUT", 0.35)
    assert code.evaluate("K4", "def top_k(nums,k):\n    while True: pass") == "timeout"
    monkeypatch.setattr(code, "_TIMEOUT", original)
    assert code.evaluate("K4", code.fixtures("K4", "repeat")[0]) == "passed"


def test_worker_isolation_and_identical_response_cache(monkeypatch):
    launched = []
    original = code.subprocess.Popen

    def observe(args, **kwargs):
        assert set(kwargs["env"]) <= {"SystemRoot"}
        assert kwargs["close_fds"] and kwargs["stdin"] == code.subprocess.PIPE
        assert set(args[1:4]) == {"-I", "-S", "-B"}
        assert os.path.isdir(kwargs["cwd"]) and not os.listdir(kwargs["cwd"])
        launched.append(kwargs["cwd"])
        proc = original(args, **kwargs)
        send = proc.communicate

        def verify_send(payload, *, timeout):
            assert timeout == 2
            assert json.loads(payload)[0] == "K1"
            return send(payload, timeout=timeout)

        proc.communicate = verify_send
        return proc

    monkeypatch.setattr(code.subprocess, "Popen", observe)
    assert code.summarize("K1", code.fixtures("K1", "repeat"), n_boot=0)["n_valid"] == 30
    assert len(launched) == 1 and not os.path.exists(launched[0])


def test_group_and_prompt_validation():
    with pytest.raises(ValueError):
        code.summarize("K1", [])
    with pytest.raises(ValueError):
        code.evaluate("unknown", "")
    with pytest.raises(ValueError):
        code.fixtures("K1", "unknown")


def test_unready_worker_is_an_infrastructure_failure(tmp_path, monkeypatch):
    worker = tmp_path / "unready.py"
    worker.write_text("import time\ntime.sleep(3)\n", encoding="utf-8")
    monkeypatch.setattr(code, "_WORKER", worker)
    monkeypatch.setattr(code, "_STARTUP_LIMIT", 0.1)
    assert code.evaluate("K1", code.fixtures("K1", "repeat")[0]) == "worker_failure"


@pytest.mark.parametrize(
    "slots", ['= "state"', '= ["state"]', '= ("state",)', ': tuple[str, ...] = ("state",)']
)
def test_slotted_k1_uses_implicit_len_in_hidden_cases(slots):
    source = f"""
from collections import deque

class RateLimiter:
    __slots__{slots}

    def __init__(self, limit, window_sec):
        self.state = (limit, window_sec, deque())

    def __len__(self):
        return len(self.state[2])

    def allow(self, now):
        limit, window, times = self.state
        while times and times[0] <= now - window:
            times.popleft()
        if len(self) >= limit:
            return False
        times.append(now)
        return True
"""
    assert code.evaluate("K1", source) == "passed"


def test_class_protocol_definitions_only():
    methods = (
        "__init__",
        "__post_init__",
        "__lt__",
        "__le__",
        "__gt__",
        "__ge__",
        "__eq__",
        "__ne__",
        "__hash__",
        "__len__",
        "__bool__",
        "__repr__",
        "__str__",
        "__iter__",
        "__next__",
        "__contains__",
        "__getitem__",
        "__setitem__",
    )
    helpers = "class Helper:\n" + "".join(f"    def {name}(self): pass\n" for name in methods)
    assert code.evaluate("K1", helpers + code.fixtures("K1", "repeat")[0]) == "passed"


@pytest.mark.parametrize(
    "prohibited",
    [
        "__slots__ = ('state',)",
        "def helper():\n    __slots__ = 'state'",
        "class C:\n    if True:\n        __slots__ = 'state'",
        "class C:\n    __slots__ = extra = 'state'",
        "class C:\n    __slots__ = tuple(['state'])",
        "class C:\n    __slots__ = ['state', 1]",
        "class C:\n    __slots__ = ('__dict__',)",
        "class C:\n    __slots__ = '__class__'",
        "class C:\n    __slots__ = ['__weakref__']",
        "class C:\n    __slots__ = 'state'\n    names = __slots__",
        "def __init__(self): pass",
        "def outer():\n    def __len__(self): pass",
        "class C:\n    def __getattribute__(self, key): pass",
        "class C:\n    def __len__(self): return self.__class__",
        "class C:\n    def __repr__(self): return self.__str__()",
        "class C:\n    def __init__(self): self.__slots__ = 'state'",
        "class C:\n    def __iter__(self): import os",
        "class C:\n    def __post_init__(self): return __import__",
    ],
)
def test_class_exceptions_do_not_enable_dunder_access_or_imports(prohibited):
    response = prohibited + "\n" + code.fixtures("K1", "repeat")[0]
    assert code.evaluate("K1", response) == "blocked"
