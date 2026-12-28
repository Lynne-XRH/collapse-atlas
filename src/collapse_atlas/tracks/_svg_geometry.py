"""Bounded SVG paths and grayscale supersampling. Coordinates use x + y*j."""

from __future__ import annotations

import cmath
import math
import re
from itertools import pairwise

import numpy as np

NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?"
_ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "T": 2, "C": 6, "S": 4, "A": 7}
_TOKEN = re.compile(NUMBER + r"|[MmLlHhVvQqTtCcSsAaZz]")
SIDE = 128
_STEP = 120 / SIDE
_GRID = (np.arange(SIDE) + 0.5) * _STEP


class InvalidSVG(ValueError):
    """Only constant reason codes may become public failure counts."""


def number(raw: str) -> float:
    if len(raw) > 32 or not re.fullmatch(NUMBER, raw):
        raise InvalidSVG("number")
    value = float(raw)
    if not abs(value) <= 2048 or (value != 0 and abs(value) < 1e-6):
        raise InvalidSVG("range")
    return value


def _tokens(raw: str, *, path: bool) -> list[str]:
    tokens = []
    end = 0
    for match in _TOKEN.finditer(raw):
        token = match[0]
        gap = raw[end : match.start()]
        if token.isalpha() and not path:
            raise InvalidSVG("coordinates")
        if gap.strip():
            if gap.strip() != "," or not tokens or tokens[-1].isalpha() or token.isalpha():
                raise InvalidSVG("separator")
        elif (
            not gap
            and tokens
            and not tokens[-1].isalpha()
            and not token.isalpha()
            and (not path or token[0] not in "+-.")
        ):
            raise InvalidSVG("separator")
        tokens.append(token)
        end = match.end()
    if raw[end:].strip() or not 1 <= len(tokens) <= 384:
        raise InvalidSVG("coordinates")
    return tokens


def numbers(raw: str) -> list[float]:
    return [number(t) for t in _tokens(raw, path=False)]


def _arc(start: complex, end: complex, args: list[float]) -> list[complex]:
    """SVG endpoint to center conversion in the rotated ellipse's unit frame."""
    rx, ry, angle, large, sweep = args[:5]
    if min(rx, ry) < 0:
        raise InvalidSVG("radius")
    if not rx or not ry or start == end:
        return [end]
    rotation = cmath.rect(1, math.radians(angle))
    delta = (start - end) / (2 * rotation)
    half = complex(delta.real / rx, delta.imag / ry)
    if not abs(half):
        return [end]
    scale = max(1, abs(half))
    half /= scale
    sign = -1 if large == sweep else 1
    offset = sign * 1j * (half / abs(half)) * math.sqrt(max(0, 1 - abs(half) ** 2))
    first = cmath.phase(half - offset)
    span = (cmath.phase(-half - offset) - first) % math.tau
    if not sweep:
        span -= math.tau
    result = []
    steps = max(4, math.ceil(abs(span) * 12))
    for i in range(1, steps):
        p = offset + cmath.rect(1, first + span * i / steps)
        result.append((start + end) / 2 + rotation * scale * complex(rx * p.real, ry * p.imag))
    return result + [end]


def _path(raw: str) -> list[list[complex]]:
    tokens = _tokens(raw, path=True)
    if tokens[0] not in ("M", "m"):
        raise InvalidSVG("path")
    paths = []
    pos = control = 0j
    i = 0
    cmd = prev = ""
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        op = cmd.upper()
        if op == "Z":
            if prev == "Z":
                raise InvalidSVG("path")
            pos = paths[-1][0]
            paths[-1].append(pos)
            prev, cmd = op, ""
            continue
        if op not in _ARITY or i + _ARITY[op] > len(tokens):
            raise InvalidSVG("path")
        raw_args = tokens[i : i + _ARITY[op]]
        args = [number(t) for t in raw_args]
        i += len(args)
        origin = pos if cmd.islower() else 0j
        end = complex(*args[-2:]) + origin
        if op == "M":
            paths.append([end])
            cmd = "l" if cmd == "m" else "L"
        else:
            if prev == "Z":
                paths.append([pos])
            line = paths[-1]
            if op == "H":
                end = complex(end.real, pos.imag)
            if op == "V":
                end = complex(pos.real, args[0] + origin.imag)
            if op in ("Q", "T", "S", "C"):
                kind = "QT" if op in "QT" else "CS"
                reflected = 2 * pos - control if prev in kind else pos
                first = complex(*args[:2]) + origin if op in "QC" else reflected
                control = first if kind == "QT" else complex(*args[-4:-2]) + origin
                for j in range(1, 24):
                    t = j / 24
                    u = 1 - t
                    if kind == "QT":
                        line.append(u * u * pos + 2 * u * t * first + t * t * end)
                    else:
                        line.append(
                            u**3 * pos
                            + 3 * u * u * t * first
                            + 3 * u * t * t * control
                            + t**3 * end
                        )
            elif op == "A":
                if any(flag not in ("0", "1") for flag in raw_args[3:5]):
                    raise InvalidSVG("arc")
                line.extend(_arc(pos, end, args))
            if op != "A":
                line.append(end)
        if abs(end) > 4096 or len(paths[-1]) > 1024:
            raise InvalidSVG("complexity")
        pos, prev = end, op
    return paths


def _ellipse(x: float, y: float, rx: float, ry: float) -> list[complex]:
    if not rx or not ry:
        return []
    result = [
        complex(x + rx * math.cos(i * math.tau / 80), y + ry * math.sin(i * math.tau / 80))
        for i in range(80)
    ]
    return result + [result[0]]


def shapes(tag: str, attrs: dict[str, str]) -> list[list[complex]]:
    """Validate all shape-specific attributes even if their paint is invisible."""
    if tag == "path":
        return _path(attrs.get("d", ""))
    if tag in ("polygon", "polyline"):
        points = numbers(attrs.get("points", ""))
        if len(points) % 2 or len(points) < (6 if tag == "polygon" else 4):
            raise InvalidSVG("points")
        pts = [complex(x, y) for x, y in zip(points[::2], points[1::2])]
        return [pts + [pts[0]] if tag == "polygon" else pts]
    a = {k: number(v) for k, v in attrs.items()}
    if any(a.get(k, 0) < 0 for k in ("width", "height", "r", "rx", "ry")):
        raise InvalidSVG("size")
    if tag == "line":
        return [[complex(a.get("x1", 0), a.get("y1", 0)), complex(a.get("x2", 0), a.get("y2", 0))]]
    if tag == "rect":
        x, y = a.get("x", 0), a.get("y", 0)
        w, h = a.get("width", 0), a.get("height", 0)
        if not w or not h:
            return []
        rx = min(w / 2, a.get("rx", a.get("ry", 0)))
        ry = min(h / 2, a.get("ry", a.get("rx", 0)))
        if rx and ry:
            pts = []
            for i, (cx, cy) in enumerate(
                (
                    (x + w - rx, y + h - ry),
                    (x + rx, y + h - ry),
                    (x + rx, y + ry),
                    (x + w - rx, y + ry),
                )
            ):
                pts += _ellipse(cx, cy, rx, ry)[20 * i : 20 * i + 21]
        else:
            pts = [complex(x, y), complex(x + w, y), complex(x + w, y + h), complex(x, y + h)]
        return [pts + [pts[0]]]
    x, y = a.get("cx", 0), a.get("cy", 0)
    if tag == "circle":
        return [_ellipse(x, y, a.get("r", 0), a.get("r", 0))]
    return [_ellipse(x, y, a.get("rx", 0), a.get("ry", 0))]


def _inside(paths: list[list[complex]], rule: str) -> np.ndarray:
    """Record signed edge crossings, then prefix-sum along each scan line."""
    changes = np.zeros((SIDE, SIDE + 1), dtype=int)
    for line in paths:
        if len(line) < 3:
            continue
        a = np.array(line)
        b = np.roll(a, -1)
        upper = a.imag[:, None] > _GRID
        edge, row = np.nonzero(upper != np.roll(upper, -1, axis=0))
        delta = b[edge] - a[edge]
        x = a[edge].real + (_GRID[row] - a[edge].imag) * delta.real / delta.imag
        col = np.searchsorted(_GRID, x)
        np.add.at(changes, (row, col), np.sign(delta.imag).astype(int))
    winding = changes[:, :SIDE].cumsum(axis=1)
    return winding % 2 != 0 if rule == "evenodd" else winding != 0


def _stroke(paths: list[list[complex]], width: float, cap: str) -> np.ndarray:
    mask = np.zeros((SIDE, SIDE), dtype=bool)
    radius = width / 2
    for line in paths:
        for i, (a, b) in enumerate(pairwise(line)):
            length = abs(b - a)
            if not length:
                continue
            x0, x1 = np.searchsorted(
                _GRID, [min(a.real, b.real) - width, max(a.real, b.real) + width]
            )
            y0, y1 = np.searchsorted(
                _GRID, [min(a.imag, b.imag) - width, max(a.imag, b.imag) + width]
            )
            if x1 <= x0 or y1 <= y0:
                continue
            p = (_GRID[x0:x1] + 1j * _GRID[y0:y1, None] - a) * ((b - a).conjugate() / length)
            t = p.real
            open_line = line[-1] != line[0]
            lo = open_line and i == 0
            hi = open_line and i == len(line) - 2
            hit = np.abs(p.imag) <= radius
            if lo and cap != "round":
                hit &= t >= (-radius if cap == "square" else 0)
            else:
                hit &= (t >= 0) | (np.abs(p) <= radius)
            if hi and cap != "round":
                hit &= t <= (length + radius if cap == "square" else length)
            else:
                hit &= (t <= length) | (np.abs(p - length) <= radius)
            mask[y0:y1, x0:x1] |= hit
    return mask


def paint(canvas: np.ndarray, paths: list[list[complex]], style: dict) -> None:
    for key in ("fill", "stroke"):
        value = style[key]
        if value is None or (key == "stroke" and not style["stroke-width"]):
            continue
        if key == "fill":
            mask = _inside(paths, style["fill-rule"])
        else:
            mask = _stroke(paths, style["stroke-width"], style["stroke-linecap"])
        canvas[mask] += (value - canvas[mask]) * style[key + "-opacity"]
