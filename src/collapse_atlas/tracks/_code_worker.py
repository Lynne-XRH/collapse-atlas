"""Private one-shot grader. Run as an isolated script, never in the analysis process."""

import ast
import bisect
import builtins
import collections
import dataclasses
import heapq
import itertools
import json
import math
import random
import sys
import types
import typing
import unittest

# Export individual names, never a real module or the host's builtin dictionary.
_EXPORTS = {
    collections: "deque Counter defaultdict OrderedDict",
    heapq: "heapify heappop heappush heapreplace heappushpop merge nlargest nsmallest",
    bisect: "bisect bisect_left bisect_right insort insort_left insort_right",
    math: "inf pi e ceil floor sqrt hypot dist isqrt isfinite isclose fabs log log2 exp gcd isnan isinf",
    itertools: (
        "accumulate chain combinations count cycle groupby islice pairwise permutations "
        "product repeat starmap zip_longest"
    ),
    typing: (
        "Any Callable Counter DefaultDict Deque Dict FrozenSet Generator Iterable Iterator "
        "List Mapping MutableMapping Optional Sequence Set Tuple Union"
    ),
    dataclasses: "dataclass field",
}

_BUILTINS = (  # noqa: SIM905
    "abs all any bool classmethod dict divmod enumerate filter float frozenset int isinstance iter "
    "len list map max min next object pow property range reversed round set slice sorted staticmethod str sum "
    "tuple zip Exception IndexError KeyError StopIteration TypeError ValueError"
).split()
_DENY = set(
    "os sys subprocess socket open eval exec compile input globals locals vars getattr "  # noqa: SIM905
    "setattr delattr dir help breakpoint memoryview format format_map mro importlib "
    "builtins inspect pickle marshal pathlib ctypes gi_frame gi_code gi_yieldfrom "
    "cr_frame ag_frame tb_frame tb_next f_back f_globals f_locals f_builtins".split()
)
_BANS = {"K2": {"OrderedDict", "lru_cache"}, "K4": {"sorted", "sort", "nlargest", "nsmallest"}}
_ENTRY = {"K1": "RateLimiter", "K2": "LRUCache", "K3": "shortest_path", "K4": "top_k"}
_CLASS_METHODS = {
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
}


class Rejected(Exception):
    pass


def _check_name(name, banned):
    if name and (name.startswith("__") or name in _DENY or name in banned):
        raise Rejected


def _class_exceptions(body, banned):
    # Exempt only the exact definition or assignment target, never its descendants.
    for stmt in body:
        if isinstance(stmt, ast.FunctionDef) and stmt.name in _CLASS_METHODS:
            yield stmt
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
        elif isinstance(stmt, ast.AnnAssign):
            target = stmt.target
        else:
            continue
        if not isinstance(target, ast.Name) or target.id != "__slots__":
            continue
        value = stmt.value
        slots = value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]
        for slot in slots:
            if not (
                isinstance(slot, ast.Constant)
                and isinstance(slot.value, str)
                and slot.value.isidentifier()
            ):
                raise Rejected
            _check_name(slot.value, banned)
        yield target


def _validate(tree, modules, banned):
    for statement in tree.body:
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
            continue
        if not isinstance(
            statement,
            (ast.ClassDef, ast.FunctionDef, ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign),
        ):
            raise Rejected
    # Collect declared data fields from user classes (annotations and __slots__)
    # so helper dataclasses/nodes (e.g. bucket.count += 1) are not falsely blocked.
    user_fields = {"prev", "next", "left", "right", "key", "val", "value"}
    for stmt in ast.walk(tree):
        if isinstance(stmt, ast.ClassDef):
            for member in stmt.body:
                if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name):
                    if not member.target.id.startswith("__"):
                        user_fields.add(member.target.id)
                elif (
                    isinstance(member, ast.Assign)
                    and len(member.targets) == 1
                    and isinstance(member.targets[0], ast.Name)
                    and member.targets[0].id == "__slots__"
                ):
                    val = member.value
                    elts = val.elts if isinstance(val, (ast.List, ast.Tuple)) else [val]
                    for el in elts:
                        if isinstance(el, ast.Constant) and isinstance(el.value, str):
                            user_fields.add(el.value)
    # Keep source parsing and feature extraction comfortably below recursion limits.
    class_exceptions = set()
    queue = collections.deque([(tree, 0)])
    count = 0
    while queue:
        node, depth = queue.popleft()
        count += 1
        if count > 2200 or depth > 100:
            raise Rejected
        queue.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
        if isinstance(
            node, (ast.Global, ast.AsyncFunctionDef, ast.Await, ast.With, ast.AsyncWith, ast.Match)
        ):
            raise Rejected
        # Allow cache eviction with del, never deletion of attributes.
        if isinstance(node, ast.Delete) and not all(
            isinstance(target, ast.Subscript) for target in node.targets
        ):
            raise Rejected
        if isinstance(node, ast.Import):
            if any(alias.name not in modules for alias in node.names):
                raise Rejected
        elif isinstance(node, ast.ImportFrom):
            if (
                node.level
                or node.module not in modules
                or any(alias.name not in vars(modules[node.module]) for alias in node.names)
            ):
                raise Rejected
        elif isinstance(node, ast.alias):
            _check_name(node.name, banned)
            _check_name(node.asname, banned)
        elif isinstance(node, ast.Name) and node not in class_exceptions:
            _check_name(node.id, banned)
        elif isinstance(node, ast.arg):
            _check_name(node.arg, banned)
        elif isinstance(node, ast.Attribute):
            _check_name(node.attr, banned)
            # Linked-list nodes and helper dataclasses also require attribute writes.
            if (
                isinstance(node.ctx, ast.Store)
                and not (isinstance(node.value, ast.Name) and node.value.id == "self")
                and node.attr not in user_fields
            ):
                raise Rejected
        elif isinstance(node, ast.ClassDef):
            _check_name(node.name, banned)
            class_exceptions.update(_class_exceptions(node.body, banned))
            if node.keywords or any(
                not isinstance(base, ast.Name) or base.id != "object" for base in node.bases
            ):
                raise Rejected
        elif (
            isinstance(node, (ast.FunctionDef, ast.ExceptHandler)) and node not in class_exceptions
        ):
            _check_name(node.name, banned)
        elif isinstance(node, ast.keyword):
            _check_name(node.arg, banned)


def _load(prompt, source):
    banned = _BANS.get(prompt, set())
    modules = {
        module.__name__: types.SimpleNamespace(
            **{name: getattr(module, name) for name in names.split() if name not in banned}
        )
        for module, names in _EXPORTS.items()
    }

    def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if (
            level
            or name not in modules
            or any(field not in vars(modules[name]) for field in (fromlist or ()))
        ):
            raise Rejected
        return modules[name]

    tree = ast.parse(source)
    _validate(tree, modules, banned)
    program = compile(tree, "<response>", "exec", dont_inherit=True)
    allowed = {k: getattr(builtins, k) for k in _BUILTINS if k not in banned}
    allowed.update(__build_class__=__build_class__, __import__=safe_import)
    module = types.ModuleType("response")
    sys.modules[module.__name__] = module  # dataclass annotation resolution
    namespace = vars(module)
    namespace["__builtins__"] = allowed
    sys.addaudithook(_guard)
    exec(program, namespace)  # noqa: S102 — validated code, isolated worker only
    return namespace.get(_ENTRY[prompt])


def _guard(event, args):
    if event in {"open", "import", "sys.addaudithook", "sys.settrace", "sys.setprofile"} or (
        event.startswith(("os.", "socket.", "ctypes.", "subprocess.", "shutil.", "winreg."))
    ):
        raise Rejected


def _limit():
    """The parent enforces wall time on every OS. Add kernel limits where available."""
    try:
        import resource
    except ImportError:
        return
    limits = {"RLIMIT_CPU": 2, "RLIMIT_FSIZE": 0, "RLIMIT_CORE": 0, "RLIMIT_NOFILE": 32}
    if sys.platform.startswith("linux"):
        limits["RLIMIT_AS"] = 256 * 1024 * 1024
    for kind, cap in limits.items():
        if hasattr(resource, kind):
            key = getattr(resource, kind)
            hard = resource.getrlimit(key)[1]
            value = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
            resource.setrlimit(key, (value, value))


class HiddenCases(unittest.TestCase):
    """Independent oracles with fixed, reproducible boundary and stress cases."""

    def exact(self, actual, expected):
        self.assertIs(type(actual), type(expected))
        self.assertEqual(actual, expected)

    def test_K1(self):
        rng = random.Random(117)
        for cap, window in [(1, 1.0), (0, 2.0), (2, 0.5), (7, 4.0)]:
            limiter = self.entry(cap, window)
            accepted = []
            now = 0
            for step in [0, 0, 0.125, window - 0.125, 0, window, 9] + [
                rng.choice([0, 0.125, 0.25, 0.5, 1]) for _ in range(90)
            ]:
                now += step
                expected = sum(t > now - window for t in accepted) < cap
                self.exact(limiter.allow(now), expected)
                if expected:
                    accepted.append(now)

    def test_K2(self):
        rng = random.Random(312)
        for cap in (0, 1, 2, 5):
            cache = self.entry(cap)
            oracle = collections.OrderedDict()
            ops = [
                (0,),
                (1, "a"),
                (2, 0),
                (1,),
                (3, 5),
                (2,),
                (3, 6),
                (1, 7),
                (0, "a"),
                (1,),
                (3,),
                (0,),
                ("s", -5),
                ("s",),
            ]
            for _ in range(90):
                key = rng.choice([0, 1, 2, 3, "a", "b", 7])
                ops.append((key,) if rng.random() < 0.5 else (key, rng.randrange(-10, 10)))
            for op in ops:
                key = op[0]
                if len(op) == 1:
                    self.exact(cache.get(key), oracle.get(key, -1))
                    if key in oracle:
                        oracle.move_to_end(key)
                else:
                    cache.put(*op)
                    oracle[key] = op[1]
                    oracle.move_to_end(key)
                    if len(oracle) > cap:
                        oracle.popitem(last=False)

    def test_K3(self):
        rng = random.Random(275)
        cases = [
            ([[0]], (0, 0), (0, 0)),
            ([[1]], (0, 0), (0, 0)),
            ([[1, 0]], (0, 0), (0, 1)),
            ([[0, 1]], (0, 0), (0, 1)),
            ([[0], [0], [0]], (2, 0), (0, 0)),
            ([[0, 1], [1, 0]], (0, 0), (1, 1)),
            ([[0, 1, 0], [0, 1, 0], [0, 0, 0]], (0, 0), (0, 2)),
        ]
        for rows, cols in [(3, 5), (6, 4), (8, 9)]:
            for _ in range(6):
                grid = [[int(rng.random() < 0.28) for _ in range(cols)] for _ in range(rows)]
                start, goal = (rng.randrange(rows), 0), (rng.randrange(rows), cols - 1)
                grid[start[0]][0] = grid[goal[0]][-1] = 0
                cases.append((grid, start, goal))
        for grid, start, goal in cases:
            cells = {(r, c) for r, row in enumerate(grid) for c, val in enumerate(row) if not val}
            distance = {start: 0} if start in cells else {}
            queue = list(distance)
            for r, c in queue:
                for p in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                    if p in cells and p not in distance:
                        distance[p] = distance[r, c] + 1
                        queue.append(p)
            self.exact(self.entry(grid, start, goal), distance.get(goal, -1))

    def test_K4(self):
        rng = random.Random(831)
        inputs = [[], [5], [0, 0, -1, 2, 2], [-5, -6, -2], [701, -999, 4, 2]]
        inputs.extend([rng.randrange(-32, 32) for _ in range(n)] for n in (8, 13, 45, 97))
        for items in inputs:
            for k in (-1, 0, 1, 2, len(items) // 2, len(items), len(items) + 2):
                expected = sorted(items, reverse=True)[: max(0, k)]
                actual = self.entry(items.copy(), k)
                self.assertIs(type(actual), list)
                self.assertEqual(len(actual), len(expected))
                for x, y in zip(actual, expected):
                    self.exact(x, y)


class SilentResult(unittest.TestResult):
    # Do not format submitted objects or load tracebacks from disk.
    def addError(self, test, err):
        self.errors.append((test, ""))

    def addFailure(self, test, err):
        self.failures.append((test, ""))


def main():
    _limit()
    sys.stdout.buffer.write(b"READY\n")
    sys.stdout.buffer.flush()
    prompt, source = json.loads(sys.stdin.buffer.read())
    try:
        entry = _load(prompt, source)
    except Rejected:
        return "blocked"
    except SyntaxError:
        return "syntax"
    except Exception:  # noqa: BLE001 — any response error fails this one-shot worker
        return "runtime"
    required = type if prompt in ("K1", "K2") else types.FunctionType
    if type(entry) is not required:
        return "interface"
    case = HiddenCases("test_" + prompt)
    case.entry = entry
    result = SilentResult()
    case.run(result)
    if result.errors:
        return "runtime"
    return "passed" if result.wasSuccessful() and result.testsRun == 1 else "incorrect"


if __name__ == "__main__":
    print(main())
