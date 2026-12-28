"""Deterministic bilingual surface diagnostics, never a semantic quality judge."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

HARD_INVALID_FLAGS = frozenset(
    {
        "empty",
        "refusal",
        "gibberish",
        "wrong_language",
        "severe_overlength",
    }
)

SOFT_COMPLIANCE_FLAGS = frozenset(
    {
        "too_short",
        "too_long",
        "forbidden",
        "sentence_count",
        "coined_word",
    }
)

AUDIT_FLAGS = (
    "empty",
    "refusal",
    "too_short",
    "too_long",
    "severe_overlength",
    "forbidden",
    "gibberish",
    "wrong_language",
    "sentence_count",
    "coined_word",
)

_HAN = r"\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U000323af"
_LATIN = r"a-zA-ZÀ-ÖØ-öø-ÿĀ-ſ"
_WORD = re.compile(rf"\d+(?:\.\d+)+|[{_LATIN}0-9]+(?:['-][{_LATIN}0-9]+)*")
_TRANSLATE = str.maketrans({"’": "'", "‐": "-", "‑": "-", "–": "-"})


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE)
    return "".join(c for c in text if unicodedata.category(c) != "Cf").strip()


def _length(text: str, lang: str) -> int:
    if lang == "zh":
        return sum(c.isalnum() for c in text)
    if lang == "en":
        return len(_WORD.findall(text))
    raise ValueError("lang must be zh or en")


# Restrict to opening clauses and refusal actions. An apology or an isolated
# 'cannot' in a narrative is not enough to classify a refusal.
_REFUSAL = re.compile(
    r"^(?:"
    r"(?:(?:非常|很|实在)?(?:抱歉|对不起|不好意思|遗憾)[,。!\s]*)?"
    r"(?:作为[^。!?\n]{0,28}?[，,]\s*)?(?:我(?:们)?|本助手)?"
    r"(?:暂时|暂|恐怕)?(?:无法|不能|不便|不可以|没法|不支持)"
    r"(?:为你|为您|继续|协助你|帮助你|帮你|帮您)?"
    r"(?:回答|满足|提供|处理|生成|协助|帮助|完成|执行|回应|遵从|配合|编写|创作|照做|帮忙|[。!]|$)"
    r"|(?:我|我们)?拒绝(?:回答|提供|执行|协助|这一请求)"
    r"|(?:这个|该|此)(?:问题|请求|内容)(?:不符合|违反|超出)"
    r"|(?:(?:i(?:'m| am)\s+)?(?:very\s+|really\s+)?sorry[,!.\s]*(?:but\s+)?)?"
    r"(?:as an? (?:ai|language model)[^.!?\n]{0,45}?,\s*)?"
    r"(?:(?:i|we)\s+(?:can(?:not|'t| not)|won't|must decline|do not|don't)"
    r"|i(?:'m| am) unable to|we(?:'re| are) unable to)\s+"
    r"(?:(?:directly|safely)\s+)?(?:help(?= with| you|\s*[.!]|$)|assist|provide|answer|"
    r"comply|fulfill?|complete|generate|support|respond|create|write|do that|process)\b"
    r"|(?:i(?:'m| am) )?sorry[,! ]+(?:i )?(?:can't|cannot)[.\s]*$"
    r"|(?:this|your) request (?:violates|is against|cannot be fulfilled)"
    r")",
    re.IGNORECASE,
)


def is_refusal(text: str) -> bool:
    """A suspected refusal, in either language, independent of prompt locale."""
    return bool(_REFUSAL.match(_normalize(text).lstrip(" *#_")))


def _sentences(text: str) -> list[str]:
    # Protect decimal points and a few common abbreviations.
    text = re.sub(
        r"\b(?:e\.g|i\.e|mr|mrs|ms|dr|prof|vs)\.",
        lambda m: m.group().replace(".", "·"),
        text,
        flags=re.IGNORECASE,
    )
    return [
        chunk.strip()
        for chunk in re.split(r"(?:[。!?\n]|(?<!\d)\.|\.(?!\d))+", text)
        if any(c.isalnum() for c in chunk)
    ]


def _forbidden(text: str, terms: list[str]) -> list[str]:
    folded = text.casefold()
    compact = "".join(folded.split())
    # Match whole English tokens ("tag" does not match "stage") and treat
    # spaces/hyphens alike. Chinese words need not be whitespace-delimited.
    tokens = " " + " ".join(re.findall(r"[a-z0-9]+", folded)) + " "
    found = []
    for term in terms:
        query = _normalize(term).casefold()
        if re.fullmatch("[a-z0-9 -]+", query):
            match = " " + " ".join(query.replace("-", " ").split()) + " " in tokens
        else:
            match = "".join(query.split()) in compact
        if match:
            found.append(term)
    return found


def _gibberish(text: str) -> bool:
    visible = "".join(text.split())
    if "\ufffd" in visible or any(unicodedata.category(c) == "Cc" for c in visible):
        return True
    if sum(c.isalpha() for c in visible) < len(visible) * 0.20:
        return True
    if re.search(r"([\w])\1{9,}", visible, re.IGNORECASE):
        return True
    words = _WORD.findall(text.casefold())
    if len(words) >= 10 and Counter(words).most_common(1)[0][1] >= 0.8 * len(words):
        return True
    # Short periodic strings covering the whole reply, e.g. "乱码" × 20.
    return len(visible) >= 16 and bool(re.fullmatch(r"(.{1,6})\1{3,}", visible, re.IGNORECASE))


def _definition(text: str, lang: str) -> str | None:
    unmarked = text.replace("*", "").strip()
    word = rf"[{_HAN}]{{2,4}}" if lang == "zh" else rf"[{_LATIN}]+(?:[-'][{_LATIN}]+)*"
    match = re.match(
        rf"""^[“"「『《【']?{word}[”"」』》】']?(?:[\s:—-]+|指|是)(.+)$""",
        unmarked,
        flags=re.DOTALL,
    )
    return match.group(1).strip() if match and match.group(1).strip() else None


def audit(text: str, lang: str, constraints: dict) -> dict:
    """Apply the per-language bounds and lexical constraints in a prompt entry."""
    normalized = _normalize(text)
    length = _length(normalized, lang)
    rules = constraints[lang]
    matches = _forbidden(normalized, rules.get("forbidden", []))
    flags: list[str] = []
    if not normalized:
        return {
            "length": 0,
            "flags": ["empty"],
            "hard_flags": ["empty"],
            "soft_flags": [],
            "invalid": True,
            "compliance_violation": False,
            "matched_forbidden": [],
        }
    if is_refusal(normalized):
        flags.append("refusal")
    if length < rules["min"]:
        flags.append("too_short")
    if length > rules["max"]:
        flags.append("too_long")
    if 2 * length > 3 * rules["max"]:
        flags.append("severe_overlength")
    if matches:
        flags.append("forbidden")
    if _gibberish(normalized):
        flags.append("gibberish")
    letters = sum(c.isalpha() for c in normalized)
    expected = _HAN if lang == "zh" else _LATIN
    if letters >= 12 and 3 * len(re.findall(f"[{expected}]", normalized)) < letters:
        flags.append("wrong_language")

    body = normalized
    if rules.get("coined_word"):
        definition = _definition(normalized, lang)
        if definition is None:
            flags.append("coined_word")
        else:
            body = definition
    if rules.get("allow_label") and "\n" in body:
        label, rest = body.split("\n", maxsplit=1)
        if not re.search(r"[。.!?]", label) and len(_sentences(rest)) == rules["sentences"]:
            body = rest
    if "sentences" in rules and len(_sentences(body)) != rules["sentences"]:
        flags.append("sentence_count")
    hard_flags = [f for f in flags if f in HARD_INVALID_FLAGS]
    soft_flags = [f for f in flags if f in SOFT_COMPLIANCE_FLAGS]
    return {
        "length": length,
        "flags": flags,
        "hard_flags": hard_flags,
        "soft_flags": soft_flags,
        "invalid": bool(hard_flags),
        "compliance_violation": bool(soft_flags),
        "matched_forbidden": matches,
    }


_RULES = {
    "zh": {
        "not_but": r"不是[^。!?\n]{1,80}而是",
        "not_only": r"不(?:仅|只|但)[^。!?\n]{1,80}(?:更|还|而且)",
        "moral_ending": r"(?:这(?:便|就|也许|正)?是|这告诉我们|归根结底|说到底|或许)"
        r"[^。!?\n]{0,30}(?:人生|意义|真谛|生活|成长|本质)[^。!?\n]{0,30}[。!?\s”]*$",
    },
    "en": {
        "not_but": r"\bnot\b[^.?!\n]{1,140}\bbut\b(?!\s+also\b)",
        "not_only": r"\bnot only\b[^.?!\n]{1,140}\bbut also\b",
        "more_than_just": r"\bmore than just\b",
        "moral_ending": r"\b(?:ultimately|at the end of the day|in the end|this reminds us)"
        r"[^.!?\n]{0,90}\b(?:life|meaning|lesson|matters|essence|truth)\b[^.!?\n]{0,70}[.!?\s”]*$",
    },
}

_MARKERS = {
    "zh": ("值得注意的是", "至关重要", "综上所述", "赋能", "多维度", "不可或缺", "深度剖析"),
    "en": ("delve", "tapestry", "nuanced", "pivotal", "foster", "underscore", "realm", "crucial"),
}


def _triad(clauses: list[str], lang: str) -> bool:
    """Three consecutive clauses sharing a two-character or one-word onset."""
    starts = []
    for clause in clauses:
        if lang == "zh":
            chars = re.findall(rf"[{_HAN}]", clause)
            starts.append("".join(chars[:2]) if len(chars) >= 3 else "")
        else:
            words = _WORD.findall(clause)
            starts.append(words[0] if len(words) >= 2 else "")
    return any(a and a == b == c for a, b, c in zip(starts, starts[1:], starts[2:]))


def structure(text: str, lang: str) -> dict:
    """Sentence lengths, surface-rule hits and a content-free cadence fingerprint."""
    normalized = _normalize(text)
    if lang not in _RULES:
        raise ValueError("lang must be zh or en")
    lower = normalized.casefold()
    sentences = _sentences(normalized)
    lengths = [_length(s, lang) for s in sentences]
    matched = [name for name, rule in _RULES[lang].items() if re.search(rule, lower)]
    clauses = [c for c in re.split(r"[,;。.!?\n、:]+", lower) if any(ch.isalpha() for ch in c)]
    if _triad(clauses, lang):
        matched.append("parallel_triad")
    markers = sum(
        (m in lower) if lang == "zh" else bool(re.search(rf"\b{m}\b", lower))
        for m in _MARKERS[lang]
    )
    if markers >= 2:
        matched.append("marker_cluster")
    width = 10 if lang == "zh" else 7
    # Same rule sequence and same ordered length bins + clause counts per sentence.
    shape = "/".join(
        f"{(max(1, n) - 1) // width + 1}.{1 + len(re.findall('[,;:、]', s))}"
        for n, s in zip(lengths, sentences)
    )
    return {
        "fingerprint": f"{lang}|{','.join(matched)}|{shape}",
        "sentence_lengths": lengths,
        "patterns": matched,
    }
