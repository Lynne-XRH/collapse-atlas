"""Track V. Validate before rendering, publish only a reconstructed SVG tree."""

from __future__ import annotations

import cmath
import io
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter

import numpy as np

from ..metrics import _cosine, _vendi, bootstrap_indices, percentile_ci
from ._svg_fixtures import fixtures
from ._svg_geometry import SIDE, InvalidSVG, number, numbers, paint, shapes

__all__ = ["InvalidSVG", "fixtures", "rasterize", "sanitize_svg", "summarize"]

_NS = "http://www.w3.org/2000/svg"
_GEOMETRY = {
    "svg": {"viewBox", "width", "height"},
    "g": set(),
    "circle": {"cx", "cy", "r"},
    "ellipse": {"cx", "cy", "rx", "ry"},
    "rect": {"x", "y", "width", "height", "rx", "ry"},
    "line": {"x1", "y1", "x2", "y2"},
    "polyline": {"points"},
    "polygon": {"points"},
    "path": {"d"},
}
_DEFAULTS = {
    "fill": 1.0,
    "stroke": None,
    "fill-opacity": 1.0,
    "stroke-opacity": 1.0,
    "stroke-width": 1.0,
    "fill-rule": "nonzero",
    "stroke-linecap": "butt",
    "stroke-linejoin": "miter",
}
_CHOICES = {
    "stroke-linecap": {"butt", "square", "round"},
    "stroke-linejoin": {"miter", "round", "bevel"},
    "fill-rule": {"nonzero", "evenodd"},
}
_COLORS = {
    "black": "000000",
    "white": "ffffff",
    "red": "ff0000",
    "blue": "0000ff",
    "green": "008000",
    "gray": "808080",
    "grey": "808080",
    "silver": "c0c0c0",
    "orange": "ffa500",
    "yellow": "ffff00",
    "navy": "000080",
    "teal": "008080",
    "purple": "800080",
    "maroon": "800000",
    "olive": "808000",
    "lime": "00ff00",
    "aqua": "00ffff",
    "cyan": "00ffff",
    "fuchsia": "ff00ff",
    "magenta": "ff00ff",
    "gold": "ffd700",
    "pink": "ffc0cb",
    "brown": "a52a2a",
}


def _ink(raw: str) -> float | None:
    value = raw.lower()
    if value in ("none", "transparent"):
        return None
    if match := re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", value):
        rgb = bytes(int(channel) for channel in match.groups() if int(channel) <= 255)
        if len(rgb) != 3:
            raise InvalidSVG("color")
    else:
        if value in _COLORS:
            code = _COLORS[value]
        elif re.fullmatch(r"#[0-9a-f]{3}(?:[0-9a-f]{3})?", value):
            code = value[1:]
            if len(code) == 3:
                code = "".join(c * 2 for c in code)
        else:
            raise InvalidSVG("color")
        rgb = bytes.fromhex(code)
    r, g, b = rgb
    return 1 - (2126 * r + 7152 * g + 722 * b) / 2550000


def _presentation(key: str, raw: str):
    if key in ("fill", "stroke"):
        return _ink(raw)
    if key in _CHOICES:
        if raw not in _CHOICES[key]:
            raise InvalidSVG("style")
        return raw
    value = number(raw)
    if not 0 <= value <= (240 if key == "stroke-width" else 1):
        raise InvalidSVG("style")
    return value


def _transform(raw: str, scale: complex, offset: complex) -> tuple[complex, complex]:
    """Compose uniform scale/rotation and translation as p -> scale*p + offset."""
    end = 0
    for match in re.finditer(r"(translate|rotate|scale)\(([^()]*)\)", raw):
        if raw[end : match.start()].strip() not in (("", ",") if end else ("",)):
            raise InvalidSVG("transform")
        name, data = match.groups()
        args = numbers(data)
        if name == "translate" and len(args) in (1, 2):
            offset += scale * complex(*args)
        elif name == "rotate" and len(args) in (1, 3):
            center = complex(*args[1:]) if len(args) == 3 else 0j
            rotation = cmath.rect(1.0, math.radians(args[0]))
            offset += scale * center * (1 - rotation)
            scale *= rotation
        elif name == "scale" and len(args) <= 2 and args[0] == args[-1]:
            scale *= args[0]
        else:
            raise InvalidSVG("transform")
        if not 1e-4 <= abs(scale) <= 100 or abs(offset) > 4096:
            raise InvalidSVG("transform")
        end = match.end()
    if not end or raw[end:].strip():
        raise InvalidSVG("transform")
    return scale, offset


def _xml(text: str) -> ET.Element:
    # Reject declarations, processing instructions, entities and non-ASCII encodings
    # before passing bytes to Expat. No expansion, remote fetches or ignored comments.
    if (
        not isinstance(text, str)
        or len(text) > 6000
        or not text.isascii()
        or any(s in text for s in ("\0", "<!", "<?", "&"))
    ):
        raise InvalidSVG("xml")
    try:
        parser = ET.iterparse(io.StringIO(text), events=("start-ns", "start"))
        nodes = 0
        for kind, item in parser:
            if kind == "start-ns":
                if nodes or item != ("", _NS):
                    raise InvalidSVG("namespace")
            else:
                nodes += 1
                if nodes > 25:
                    raise InvalidSVG("complexity")
        return parser.root
    except ET.ParseError:
        raise InvalidSVG("xml") from None


def _render(text: str) -> tuple[dict, np.ndarray, str]:
    root = _xml(text)
    box = numbers(root.get("viewBox", ""))
    if root.tag not in ("svg", f"{{{_NS}}}svg") or box != [0, 0, 120, 120]:
        raise InvalidSVG("viewBox")
    dom: Counter[str] = Counter()
    elements = vertices = 0
    canvas = np.zeros((SIDE, SIDE))
    skeleton = []

    def visit(node, surface, inherited, scale, offset, depth):
        nonlocal elements, vertices
        tag = node.tag.removeprefix(f"{{{_NS}}}")
        if tag not in _GEOMETRY or (tag == "svg") != (depth == 0):
            raise InvalidSVG("tag")
        if depth > 8 or (len(node) and tag not in ("svg", "g")):
            raise InvalidSVG("nesting")
        if (node.text or "").strip() or (node.tail or "").strip():
            raise InvalidSVG("text")
        style = inherited.copy()
        geometry = {}
        opacity = 1
        clean = ET.Element(tag)
        if tag == "svg":
            clean.attrib.update(xmlns=_NS, viewBox="0 0 120 120")
        else:
            dom[tag] += 1
        skeleton.append("(" + tag)
        for key, raw in node.items():
            raw = raw.strip()
            if key in _GEOMETRY[tag]:
                if tag == "svg":
                    if key != "viewBox" and number(raw) != 120:
                        raise InvalidSVG("viewport")
                    continue
                geometry[key] = raw
            elif key in _DEFAULTS:
                style[key] = _presentation(key, raw)
            elif key == "opacity":
                opacity = _presentation(key, raw)
            elif key == "transform" and tag != "svg":
                scale, offset = _transform(raw, scale, offset)
            else:
                raise InvalidSVG("attribute")
            clean.set(key, raw)

        layer = surface.copy() if opacity != 1 else surface
        if tag in ("svg", "g"):
            for child in node:
                clean.append(visit(child, layer, style, scale, offset, depth + 1))
        else:
            elements += 1
            if elements > 12:
                raise InvalidSVG("element_limit")
            paths = shapes(tag, geometry)
            vertices += sum(map(len, paths))
            if vertices > 1536:
                raise InvalidSVG("complexity")
            paths = [[scale * p + offset for p in path] for path in paths]
            if any(abs(p) > 16384 for path in paths for p in path):
                raise InvalidSVG("range")
            style["stroke-width"] *= abs(scale)
            if tag == "line":
                style["fill"] = None
            paint(layer, paths, style)
        if opacity != 1:
            surface += (layer - surface) * opacity
        skeleton.append(")")
        return clean

    safe = visit(root, canvas, _DEFAULTS, 1 + 0j, 0j, 0)
    pixels = canvas.reshape(64, 2, 64, 2).mean(axis=(1, 3))
    if np.ptp(pixels) < 1 / 255:
        raise InvalidSVG("blank")
    xml = ET.tostring(safe, encoding="unicode")
    if len(xml) > 6000:
        raise InvalidSVG("complexity")
    return {"svg": xml, "dom": dict(dom), "elements": elements}, pixels, "".join(skeleton)


def sanitize_svg(text: str) -> str:
    """Reject any unsupported document in full. No unvalidated fragments survive."""
    return _render(text)[0]["svg"]


def rasterize(text: str) -> np.ndarray:
    """Return 64 × 64 ink levels in [0, 1], measured on white paper."""
    return _render(text)[1]


def _diversity(kernel: np.ndarray, codes: np.ndarray, counts: np.ndarray) -> dict:
    scores = _vendi(kernel, counts)
    w = np.bincount(codes, weights=counts)
    p = w[w > 0] / w.sum()
    return {
        "visual_vendi_score": scores["vendi_score"],
        "visual_vs_ratio": scores["vs_ratio"],
        "dom_entropy": float(-(p @ np.log(p))) or 0.0,
    }


def summarize(prompt_id: str, texts: list[str], *, n_boot: int = 200, seed: int = 42) -> dict:
    """Resample all rows for legality, legal rows only for conditional diversity."""
    if prompt_id not in ("V1", "V2", "V3", "V4") or not texts:
        raise ValueError("Expected V1–V4 and at least one response")
    samples, rows, trees = [], [], []
    failures: Counter[str] = Counter()
    legal = np.zeros(len(texts), dtype=bool)
    cache = {}
    for index, text in enumerate(texts):
        try:
            if text not in cache:
                cache[text] = _render(text)
            sample, pixels, topology = cache[text]
        except InvalidSVG as exc:
            failures[str(exc)] += 1
            continue
        legal[index] = True
        samples.append({"sample_index": index, **sample})
        rows.append(pixels.ravel())
        trees.append(topology)
    n = len(samples)
    result = {
        "n_valid": n,
        "legal_rate": n / len(texts),
        "failures": dict(failures),
        "samples": samples,
        "distinct_topologies": len(set(trees)),
        "visual_vendi_score": None,
        "visual_vs_ratio": None,
        "dom_entropy": None,
    }
    draws = [float(legal[idx].mean()) for idx in bootstrap_indices(len(texts), n_boot, seed)]
    ci = {"legal_rate": percentile_ci(draws)} if draws else {}
    if n:
        kernel = _cosine(rows)
        _, codes = np.unique(trees, return_inverse=True)
        point = _diversity(kernel, codes, np.ones(n, dtype=int))
        result.update(point)
        if n_boot:
            replicates = [
                _diversity(kernel, codes, np.bincount(idx, minlength=n))
                for idx in bootstrap_indices(n, n_boot, seed)
            ]
            ci.update({key: percentile_ci([r[key] for r in replicates]) for key in point})
    return {**result, "ci95": ci}
