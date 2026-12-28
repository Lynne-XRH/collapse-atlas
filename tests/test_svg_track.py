"""Track V checks run offline. No browser, network or image codec is required."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from collapse_atlas.storage import load_prompts
from collapse_atlas.tracks import svg

_DOT = '<circle cx="60" cy="60" r="25"/>'


def _frame(body):
    return f'<svg viewBox="0 0 120 120">{body}</svg>'


def test_prompts_are_bilingual_and_require_an_svg_only():
    prompts = load_prompts(Path(__file__).parents[1] / "prompts" / "svg_v1.yaml")
    assert [p["id"] for p in prompts] == ["V1", "V2", "V3", "V4"]
    for p in prompts:
        assert p["zone"] == "V"
        for lang in ("zh", "en"):
            text = p[f"prompt_{lang}"]
            assert '<svg viewBox="0 0 120 120">' in text
            assert "12 " in text
    assert "钟表、沙漏或日历" in prompts[-1]["prompt_zh"]
    assert "clocks, hourglasses or calendars" in prompts[-1]["prompt_en"]


@pytest.mark.parametrize("prompt_id", ["V1", "V2", "V3", "V4"])
def test_stress_30_repeated_varied_and_hostile_responses(prompt_id):
    repeat, diverse, noisy = (
        svg.summarize(prompt_id, svg.fixtures(prompt_id, kind), n_boot=9, seed=7)
        for kind in ("repeat", "diverse", "noisy")
    )
    assert repeat["n_valid"] == diverse["n_valid"] == 30
    assert repeat["visual_vendi_score"] == pytest.approx(1)
    assert repeat["ci95"]["visual_vendi_score"] == pytest.approx([1, 1])
    assert repeat["dom_entropy"] == 0
    assert 5 < diverse["visual_vendi_score"] <= 30
    assert diverse["distinct_topologies"] > 8
    assert 1 < diverse["dom_entropy"] <= math.log(30)
    assert len({item["svg"] for item in diverse["samples"]}) == 30
    assert noisy["n_valid"] == 25 and noisy["legal_rate"] == 25 / 30
    assert noisy["failures"] == {"tag": 3, "attribute": 1, "blank": 1}
    assert [s["sample_index"] for s in noisy["samples"]] == [i for i in range(30) if i % 6 != 5]
    public = json.dumps(noisy, allow_nan=False)
    for word in ("onclick", "foreignObject", "script"):
        assert word not in public


def test_fail_closed_with_visible_sibling_and_no_raw_markup_or_errors_in_export():
    fragments = [
        "<script>sentinel</script>",
        "<text>sentinel</text>",
        "<foreignObject><div>sentinel</div></foreignObject>",
        '<svg><rect width="120" height="120"/></svg>',
        '<image href="sentinel"/>',
        '<use href="sentinel"/>',
        '<g xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="sentinel"/>',
        '<g xmlns="urn:sentinel"/>',
        '<g xml:base="sentinel"/>',
        '<g onload="sentinel"/>',
        '<rect ONCLICK="sentinel"/>',
        '<path style="fill:red"/>',
        '<path d="M1 2 L1 5 Z" stroke="uRl(sentinel)"/>',
        '<g fill="url(#sentinel)"/>',
        '<path d="M1 1 sentinel"/>',
        '<g fill="red;pointer-events:all"/>',
        '<animate attributeName="href"/>',
        "sentinel",
        "<!-- sentinel -->",
        '<?xml-stylesheet href="sentinel"?>',
        "<![CDATA[sentinel]]>",
        '<g fill="&#117;rl(sentinel)"/>',
        '<g fill="rgb(255,0,0) sentinel"/>',
        '<g transform="rotate(4)sentinel"/>',
    ]
    docs = [_frame(_DOT + fragment) for fragment in fragments]
    docs += [
        '<!DOCTYPE svg [<!ENTITY x "sentinel">]>' + _frame(_DOT),
        _frame(_DOT) + _frame(_DOT),
        _frame(_DOT).replace("<svg", '<svg onload="sentinel"'),
    ]
    group = svg.summarize("V1", docs, n_boot=5)
    assert group["legal_rate"] == 0
    assert group["ci95"] == {"legal_rate": [0, 0]}
    assert sum(group["failures"].values()) == len(docs)
    assert group["samples"] == []
    assert group["dom_entropy"] is None
    assert group["visual_vendi_score"] is None
    assert "sentinel" not in json.dumps(group, allow_nan=False)


@pytest.mark.parametrize(
    "body",
    [
        "",
        "<g/>",
        '<circle r="0"/>',
        '<circle cx="-40" cy="-40" r="20"/>',
        '<rect width="120" height="120"/>',
        '<rect width="20" height="20" fill="#fff"/>',
        '<path d="M10 10h50"/>',
        '<line x1="10" y1="10" x2="110" y2="110"/>',
        '<g fill="none">' + _DOT + "</g>",
        '<g opacity="0">' + _DOT + "</g>",
        _DOT + '<rect width="120" height="120" fill="white"/>',
    ],
)
def test_rejects_blank_or_uniform_final_composite(body):
    with pytest.raises(svg.InvalidSVG, match="blank"):
        svg.sanitize_svg(_frame(body))


def test_parser_bounds_reject_invalid_attribute_even_alongside_legal_art():
    docs = [
        _frame(_DOT * 13),
        _frame("<g>" * 9 + _DOT + "</g>" * 9),
        _frame(_DOT + "<g/>" * 25),
        _frame(_DOT + " " * 6000),
        _frame(_DOT).replace("120", "121"),
        _frame(_DOT).replace("viewBox", "viewbox"),
        _frame(_DOT).replace("<svg", '<svg width="0"'),
        _frame(_DOT).replace("<svg", '<svg xmlns="urn:not-svg"'),
        "<svg>" + _DOT + "</svg>",
        _frame('<circle><rect width="10" height="10"/></circle>'),
        _frame(_DOT + '<polygon points="0 0 1 1 2"/>'),
        _frame(_DOT + '<path d="M0 0' + "L10 10" * 130 + '"/>'),
    ]
    for raw in ("nan", "-1", "1e300", "1e-100", "20px", "#fff", "20 20"):
        docs.append(_frame(_DOT + f'<circle r="{raw}"/>'))
    for d in ("h4", "M0 0Z4", "M0 0 C1", "M0 0 A1 1 0 2 0 2 2", "M0,,2", "M0 0 1.2e"):
        docs.append(_frame(_DOT + f'<path d="{d}"/>'))
    for doc in docs:
        with pytest.raises(svg.InvalidSVG):
            svg.sanitize_svg(doc)
    safe = svg.sanitize_svg(_frame("<g>" + _DOT * 12 + "</g>"))
    assert svg.sanitize_svg(safe) == safe


@pytest.mark.parametrize(
    "shape",
    [
        _DOT,
        '<rect x="15" y="15" width="90" height="90" rx="12"/>',
        '<ellipse cx="60" cy="60" rx="40" ry="24" fill="rgb(0,30,255)"/>',
        '<line x1="10" y1="10" x2="70" y2="110" stroke="black" stroke-width="3"/>',
        '<polyline points="15,15 60,100 105,33" stroke="#03f" fill="none"/>',
        '<polygon points="5,5 60,90 105,15" fill="RED"/>',
        '<path d="M10 80 Q15 8 40 80 t40 0 Z"/>',
        '<path d="M12 50 c4-30 18-30 35 0 S90 93 115 50" stroke="blue" fill="none"/>',
        '<path d="M20 20 A25 15 15 1 1 80 60 z"/>',
    ],
)
def test_raster_is_normalized_and_survives_sanitized_round_trip(shape):
    doc = _frame(shape)
    pixels = svg.rasterize(doc)
    assert pixels.shape == (64, 64)
    assert 0 == pixels.min() < pixels.max() <= 1
    np.testing.assert_array_equal(pixels, svg.rasterize(svg.sanitize_svg(doc)))


def test_subpaths_fill_rules_group_compositing_and_affine_transforms():
    path = '<path d="M30 30H90V90H30Z M50 50h20v20h-20z"/>'
    filled = svg.rasterize(_frame(path))
    hollow = svg.rasterize(_frame('<g fill-rule="evenodd">' + path + "</g>"))
    assert filled[32, 32] == 1 and hollow[32, 32] == 0
    assert filled[22, 22] == hollow[22, 22] == 1
    twice = '<rect width="30" height="30"/>' * 2
    grouped = _frame(
        f'<g transform="translate(90 30) rotate(90) scale(2)" opacity=".5">{twice}</g>'
    )
    np.testing.assert_array_equal(svg.rasterize(grouped), filled / 2)
    disk = svg.rasterize(_frame(_DOT))
    circle = svg.rasterize(_frame('<path d="M35 60 A25 25 0 1 1 85 60 a25 25 0 1 1 -50 0z"/>'))
    assert abs(disk - circle).sum() < 5


def test_pixel_vendi_and_ordered_dom_entropy_are_independent():
    left = '<rect width="60" height="120"/>'
    right = '<rect x="60" width="60" height="120"/>'
    docs = [_frame(left)] * 3 + [_frame(right), _frame("")]
    result = svg.summarize("V1", docs, n_boot=12)
    entropy = -(0.75 * math.log(0.75) + 0.25 * math.log(0.25))
    assert result["n_valid"] == 4
    assert result["dom_entropy"] == 0
    assert result["visual_vendi_score"] == pytest.approx(math.exp(entropy))
    assert result["visual_vs_ratio"] == pytest.approx((math.exp(entropy) - 1) / 3)
    assert result == svg.summarize("V1", docs, n_boot=12)
    struct = svg.summarize("V2", [_frame(left)] * 3 + [_frame("<g>" + left + "</g>")], n_boot=0)
    assert struct["visual_vendi_score"] == pytest.approx(1)
    assert struct["dom_entropy"] == pytest.approx(entropy)
    assert struct["samples"][-1]["dom"] == {"g": 1, "rect": 1}
    assert struct["samples"][-1]["elements"] == 1
    assert struct["ci95"] == {}
