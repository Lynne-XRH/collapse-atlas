"""Deterministic geometric studies for the synthetic wall and offline stress tests."""

from __future__ import annotations

import math

_INK = "#14181f"
_BLUE = "#164dda"
_GRAY = "#a2aab8"


def _dot(x, y, r, color=_INK):
    return f'<circle cx="{x:g}" cy="{y:g}" r="{r:g}" fill="{color}"/>'


def _block(x, y, width, height, color=_INK):
    return f'<rect x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}" fill="{color}"/>'


def _poly(*coords, color=_INK):
    points = " ".join(f"{n:.2f}" for n in coords)
    return f'<polygon points="{points}" fill="{color}"/>'


def _trace(d, width=2, color=_INK):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"/>'


def _balance(k, j):
    x = 44 + 8 * j
    r = 12 + j
    if k == 0:
        yield _poly(x - 17, 100, x + 17, 100, x, 64)
        yield _block(13, 59, 94, 5)
        yield _dot(88 - 6 * j, 59 - r, r, _BLUE)
        yield _block(15, 56 - 4 * j, 14, 3 + 4 * j)
    elif k == 1:
        yield _dot(x, 79, 21)
        yield _block(21 + j * 4, 44, 55, 14, _BLUE)
        yield _poly(45 + 5 * j, 44, 90, 44, 90, 13)
    elif k == 2:
        yield _block(x - 4, 49, 8, 56)
        yield _poly(13, 36 + j * 2, 108, 58, 108, 62, 13, 40 + j * 2, color=_BLUE)
        yield _dot(31, 25 + j, 14)
        yield _trace("M14 105H106", 1)
    elif k == 3:
        yield _trace(f"M{x} 11 V34 M19 62 L{x} 34 L101 62", 1.5)
        yield _block(17, 61, 86, 3)
        yield _dot(30, 64 + r, r, _BLUE)
        for i in range(j + 1):
            yield _block(84, 65 + 6 * i, 13, 4)
    elif k == 4:
        yield _trace(f"M15 100 Q28 {12 + j * 5} 106 34", 6)
        yield _dot(90, 23, 10, _BLUE)
        yield _block(10, 99, 55, 4)
        yield _dot(55, 89, 10)
    else:
        yield _block(20, 92, 80, 5)
        for i in range(3 + j):
            yield _block(40 + (i % 2) * 18 - 3 * j, 82 - 10 * i, 40, 9)
        yield _dot(69 - 4 * j, 49 - 10 * j + 3, 10, _BLUE)


def _solitude(k, j):
    if k == 0:
        yield _dot(24 + j * 8, 77 - j * 12, 5, _BLUE)
        for i in range(4 + j):
            yield _block(75 + 4 * i, 15 + i * 6, 2, 90 - i * 6)
    elif k == 1:
        yield _block(14, 81 - j * 8, 92, 19 + j * 8)
        yield _dot(84 - j * 12, 32 - j * 3, 4 + j, _BLUE)
    elif k == 2:
        for i in range(4 + j):
            yield _trace(f"M{16 + 4 * i} 96 V{16 + 4 * i} H103", 1.5)
        yield _dot(91 - j * 5, 84, 6, _BLUE)
    elif k == 3:
        yield _dot(60, 60, 44)
        yield _dot(60, 60, 41, "white")
        yield _block(49 + j * 4, 74 - j * 12, 7, 10, _BLUE)
    elif k == 4:
        yield _poly(10, 10, 10, 73 + j * 8, 61 + j * 8, 10)
        yield _poly(110, 47 - j * 8, 59 - j * 8, 110, 110, 110)
        yield _dot(44 + j * 8, 76 - j * 8, 5, _BLUE)
    else:
        for i in range(8):
            yield _dot(22 + (i % 4) * 12, 83 + (i // 4) * 12, 5)
        yield _dot(94 - j * 10, 18 + j * 6, 5, _BLUE)


def _shatter(k, j):
    if k == 0:
        yield _poly(16, 17, 78, 17, 16, 79)
        yield _poly(20, 84, 82, 22, 66, 70, color=_BLUE)
        for i in range(4 + j):
            x, y = 43 + (i * 23 + j * 7) % 53, 82 + (i * 11) % 21
            yield _poly(x, y, x + 12 - i, y - 8, x + 6, y + 5)
    elif k == 1:
        for i in range(10):
            x = 13 + (i % 4) * 21
            y = 14 + (i // 4) * 22 + (i % 4) ** 2 * (2 + j)
            yield _block(x, y, 19 - i, 19 - i, _BLUE if i % 4 == 3 else _INK)
    elif k == 2:
        for i in range(6 + j):
            a = i * math.tau / (6 + j) + j / 2
            r = 34 + 5 * (i % 4)
            x, y = math.cos(a), math.sin(a)
            yield _poly(
                60 + x * 10,
                60 + y * 10,
                60 + x * r,
                60 + y * r,
                60 + 24 * x - 12 * y,
                60 + 24 * y + 12 * x,
                color=_BLUE if i % 3 == 0 else _INK,
            )
    elif k == 3:
        yield _dot(36, 38, 22)
        for i in range(9):
            yield _dot(
                49 + 7 * i, 25 + ((i * 17 + j * 11) % 30) + 6 * i, 10 - i, _BLUE if i % 3 else _INK
            )
    elif k == 4:
        for i in range(5 + j):
            x = 12 + i * 10
            yield _poly(
                x,
                17 + i * i,
                x + 8,
                17 + i * i,
                x + 16,
                80 + 3 * i,
                x + 9,
                80 + 3 * i,
                color=_INK if i < 3 else _BLUE,
            )
    else:
        for i in range(4 + j):
            x, y = 20 + i * 8, 82 - i * 7
            yield _trace(f"M{x} {y} l16 -25 21 15", 6 - i / 2, _BLUE if i == j else _INK)


def _time(k, j):
    n = 6 + j
    for i in range(n):
        t = i / (n - 1)
        color = _BLUE if i == (j + 1) % n else _INK
        if k == 0:
            yield _block(14 + t * 87, 18 + t * 53, 8 - 6 * t, 84 - 62 * t, color)
        elif k == 1:
            yield _dot(22 + t * 79, 78 - 38 * math.sin(math.pi * t), 12 - 10 * t, color)
        elif k == 2:
            y = 95 - round(t * 70)
            yield _trace(f"M15 {y} q30 {-i * 6} 45 0 t45 0", 1 + t * 2, color)
        elif k == 3:
            yield _block(14 + 25 * t, 14 + 88 * t, 93 - 74 * t * t, 2 + i * 0.7, color)
        elif k == 4:
            yield _trace(f"M{15 + i * 9} 101 L{35 + i * 8} {15 + i * i}", 3 + 2 * t, color)
        else:
            x = round(16 + 68 * t)
            yield _trace(f"M{x} 96 Q{x + 51} 60 {x} 24", 4 - 2 * t, _GRAY if i < j else color)


def fixtures(prompt_id: str, kind: str) -> list[str]:
    """30 paintings per set. 'noisy' inserts five rejected responses."""
    artist = {"V1": _balance, "V2": _solitude, "V3": _shatter, "V4": _time}[prompt_id]
    if kind not in ("repeat", "diverse", "noisy"):
        raise ValueError("Unknown SVG fixture family")
    rows = []
    for i in range(30):
        k, j = (0, 0) if kind == "repeat" else ((i * 5 + i // 6) % 6, i // 6)
        body = "".join(artist(k, j))
        if kind == "noisy" and i % 6 == 5:
            body = ["", "<text/>", "<script/>", "<foreignObject/>", '<rect onclick=""/>'][j]
        rows.append(f'<svg viewBox="0 0 120 120">{body}</svg>')
    return rows
