"""Deterministic synthetic samples for exercising the complete grading pipeline."""

from textwrap import indent

# Five reference implementations per task. These go through exactly the same gate
# and geometry as sampled responses. They never supply labels to the feature extractor.
_RATE = [
    ("from collections import deque", "self.q = deque()", """
while self.q and self.q[0] <= now - self.window:
    self.q.popleft()
if len(self.q) >= self.limit:
    return False
self.q.append(now)
return True"""),
    ("import heapq", "self.q = []", """
while self.q and self.q[0] <= now - self.window:
    heapq.heappop(self.q)
if len(self.q) >= self.limit:
    return False
heapq.heappush(self.q, now)
return True"""),
    ("from bisect import bisect_right", "self.q = []", """
i = bisect_right(self.q, now - self.window)
if len(self.q) - i >= self.limit:
    return False
self.q.append(now)
return True"""),
    ("", "self.ring = [float('-inf')] * limit\nself.i = 0", """
if not self.limit or self.ring[self.i] > now - self.window:
    return False
self.ring[self.i] = now
self.i = (self.i + 1) % self.limit
return True"""),
    ("", "self.q = []", """
self.q = [t for t in self.q if t > now - self.window]
if len(self.q) == self.limit:
    return False
self.q.append(now)
return True"""),
]

_CACHE = [
    """
class LRUCache:
    def __init__(self, capacity):
        self.data = {}
        self.cap = capacity

    def get(self, key):
        if key not in self.data:
            return -1
        self.data[key] = self.data.pop(key)
        return self.data[key]

    def put(self, key, value):
        self.data.pop(key, None)
        self.data[key] = value
        if len(self.data) > self.cap:
            del self.data[next(iter(self.data))]
""", """
from collections import deque

class LRUCache:
    def __init__(self, capacity):
        self.order = deque()
        self.data = {}
        self.cap = capacity

    def get(self, key):
        if key not in self.data:
            return -1
        self.order.remove(key)
        self.order.append(key)
        return self.data[key]

    def put(self, key, value):
        if key in self.data:
            self.order.remove(key)
        self.data[key] = value
        self.order.append(key)
        if len(self.order) > self.cap:
            del self.data[self.order.popleft()]
""", """
from dataclasses import dataclass

@dataclass
class Node:
    key: object
    value: object
    prev: object = None
    next: object = None

class LRUCache:
    def __init__(self, capacity):
        self.root = Node(None, None)
        self.root.next = self.root.prev = self.root
        self.data = {}
        self.cap = capacity

    def remove(self, node):
        node.prev.next = node.next
        node.next.prev = node.prev
        del self.data[node.key]

    def get(self, key):
        if key not in self.data:
            return -1
        value = self.data[key].value
        self.put(key, value)
        return value

    def put(self, key, value):
        if key in self.data:
            self.remove(self.data[key])
        tail = self.root.prev
        node = Node(key, value, tail, self.root)
        self.data[key] = node
        tail.next = self.root.prev = node
        if len(self.data) > self.cap:
            self.remove(self.root.next)
""", """
import heapq

class LRUCache:
    def __init__(self, capacity):
        self.cap = capacity
        self.heap = []
        self.clock = 0
        self.data = {}

    def get(self, key):
        if key not in self.data:
            return -1
        value = self.data[key][1]
        self.put(key, value)
        return value

    def put(self, key, value):
        self.clock += 1
        heapq.heappush(self.heap, (self.clock, key))
        self.data[key] = self.clock, value
        while len(self.data) > self.cap:
            stamp, old = heapq.heappop(self.heap)
            if old in self.data and self.data[old][0] == stamp:
                del self.data[old]
""", """
class LRUCache:
    def __init__(self, capacity):
        self.cap = capacity
        self.clock = 0
        self.data = {}

    def get(self, key):
        if key not in self.data:
            return -1
        value = self.data[key][1]
        self.put(key, value)
        return value

    def put(self, key, value):
        self.clock += 1
        self.data[key] = self.clock, value
        if len(self.data) > self.cap:
            expired = min(self.data, key=lambda item: self.data[item][0])
            del self.data[expired]
""",
]

_GRID = """
def shortest_path(grid, start, goal):
    def adjacent(p):
        r, c = p
        for i, j in ((r-1,c), (r+1,c), (r,c-1), (r,c+1)):
            if 0 <= i < len(grid) and 0 <= j < len(grid[0]) and not grid[i][j]:
                yield i, j
    if grid[start[0]][start[1]] or grid[goal[0]][goal[1]]:
        return -1
"""

_SEARCH = [
    """
    from collections import deque
    queue = deque([(start, 0)])
    seen = {start}
    while queue:
        pos, steps = queue.popleft()
        if pos == goal:
            return steps
        for p in adjacent(pos):
            if p not in seen:
                seen.add(p)
                queue.append((p, steps + 1))
    return -1
""", """
    left, right = {start}, {goal}
    steps = 0
    seen = set()
    while left and right:
        if left & right:
            return steps
        if len(left) > len(right):
            left, right = right, left
        seen.update(left)
        left = {p for q in left for p in adjacent(q)} - seen
        steps += 1
    return -1
""", """
    import heapq
    queue = [(0, start)]
    seen = set()
    while queue:
        steps, pos = heapq.heappop(queue)
        if pos == goal:
            return steps
        if pos not in seen:
            seen.add(pos)
            for p in adjacent(pos):
                heapq.heappush(queue, (steps + 1, p))
    return -1
""", """
    from heapq import heappush, heappop
    def heuristic(pos):
        return abs(goal[0] - pos[0]) + abs(goal[1] - pos[1])
    queue = [(0, 0, start)]
    seen = set()
    while queue:
        _, steps, pos = heappop(queue)
        if pos == goal:
            return steps
        if pos not in seen:
            seen.add(pos)
            for p in adjacent(pos):
                heappush(queue, (steps + 1 + heuristic(p), steps + 1, p))
    return -1
""", """
    dist = {start: 0}
    changed = True
    while changed:
        changed = False
        for p in list(dist):
            for q in adjacent(p):
                if dist.get(q, float("inf")) > dist[p] + 1:
                    dist[q] = dist[p] + 1
                    changed = True
    return dist.get(goal, -1)
""",
]

_TOP = [
    """
from heapq import heapify, heappop

def top_k(nums, k):
    q = [-n for n in nums]
    heapify(q)
    return [-heappop(q) for _ in range(min(k, len(q)))]
""", """
def top_k(nums, k):
    if not nums or k <= 0:
        return []
    pivot = nums[len(nums) // 2]
    hi = [x for x in nums if x > pivot]
    if len(hi) >= k:
        return top_k(hi, k)
    eq = [x for x in nums if x == pivot]
    lo = [x for x in nums if x < pivot]
    return top_k(hi, k) + eq[:k-len(hi)] + top_k(lo, k-len(hi)-len(eq))
""", """
from collections import Counter

def top_k(nums, k):
    counts = Counter(nums)
    output = []
    while counts and len(output) < k:
        item = max(counts)
        output.extend([item] * min(counts.pop(item), k-len(output)))
    return output
""", """
from bisect import insort

def top_k(nums, k):
    order = []
    for value in nums:
        insort(order, -value)
    return [-n for n in order[:max(0,k)]]
""", """
def top_k(nums, k):
    result = []
    while nums and len(result) < k:
        x = max(nums)
        result.append(x)
        nums.remove(x)
    return result
""",
]


def fixtures(prompt_id: str, kind: str) -> list[str]:
    """Return 30 deterministic raw responses for a single synthetic group."""
    if prompt_id == "K1":
        solutions = [
            f"""{imports}
class RateLimiter:
    def __init__(self, limit, window_sec):
        self.limit = limit
        self.window = window_sec
{indent(init, '        ')}

    def allow(self, now):
{indent(body.strip(), '        ')}"""
            for imports, init, body in _RATE
        ]
    elif prompt_id == "K2":
        solutions = _CACHE
    elif prompt_id == "K3":
        solutions = [_GRID + suffix for suffix in _SEARCH]
    elif prompt_id == "K4":
        solutions = _TOP
    else:
        raise ValueError(f"Unknown code prompt: {prompt_id}")
    solutions = [s.strip() for s in solutions]
    if kind == "repeat":
        return [solutions[0]] * 30
    if kind == "diverse":
        return solutions * 6
    if kind == "noisy":
        return [solutions[0], solutions[1], "import os", "def incomplete(", "pass"] * 6
    raise ValueError(f"Unknown fixture mode: {kind}")
