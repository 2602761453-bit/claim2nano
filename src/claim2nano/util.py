"""Small, dependency-light utilities shared by Claim2Nano.

The module intentionally avoids third-party imports so that document reading,
decomposition and validation still work in a minimal Python runtime.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

SKILL_VERSION = "2.0.0"
SCHEMA_VERSION = "1.1.0"

_ABBREVIATIONS = {
    "al", "approx", "cf", "dr", "e.g", "eq", "fig", "figs", "i.e", "mr", "mrs",
    "ms", "no", "nos", "prof", "ref", "refs", "resp", "sec", "spp", "st", "vs",
}


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp with second precision."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: str | Path) -> Any:
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: str | Path, payload: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def stable_id(prefix: str, text: str, length: int = 10) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]
    return f"{prefix}-{digest}"


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_for_compare(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[\u2010-\u2015]", "-", text)
    text = re.sub(r"[^0-9a-z\u3400-\u9fff%.\- ]+", " ", text)
    return normalize_whitespace(text)


def detect_language(text: str) -> str:
    """Return ``en``, ``zh``, ``mixed`` or ``unknown`` using a simple script ratio."""
    cjk = len(re.findall(r"[\u3400-\u9fff]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    total = cjk + latin
    if total == 0:
        return "unknown"
    cjk_ratio = cjk / total
    if cjk_ratio >= 0.55:
        return "zh"
    if 0.12 <= cjk_ratio < 0.55:
        return "mixed"
    return "en"


_STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "also", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "between",
    "both", "but", "by", "can", "could", "did", "do", "does", "during", "each", "for",
    "from", "further", "had", "has", "have", "having", "here", "how", "however", "if",
    "in", "into", "is", "it", "its", "itself", "may", "more", "most", "no", "not",
    "of", "on", "once", "only", "or", "other", "our", "ours", "out", "over", "own",
    "same", "should", "so", "some", "such", "than", "that", "the", "their", "theirs",
    "them", "then", "there", "these", "they", "this", "those", "through", "to", "under",
    "until", "up", "very", "was", "we", "were", "what", "when", "where", "which",
    "while", "who", "whom", "why", "will", "with", "would", "you", "your", "using",
    "used", "use", "reported", "reports", "study", "results", "result", "significant",
    "significantly", "compared", "comparison", "respectively", "however", "therefore",
    "其中", "以及", "并且", "但是", "因此", "我们", "本文", "研究", "结果", "表明",
    "显著", "可以", "进行", "通过", "对于", "由于", "这种", "这些", "一个", "一种",
}

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9'_-]*|\d+(?:[.,]\d+)*%?|[\u3400-\u9fff]+")


def content_tokens(text: str, keep_stopwords: bool = False) -> list[str]:
    """Tokenize English words/numbers and Chinese character bigrams.

    Chinese has no whitespace token boundaries, so each contiguous CJK run is
    represented by character bigrams (and the whole run when short). This is a
    deterministic retrieval representation, not a linguistic segmentation model.
    """
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(text or ""):
        token = match.group(0).lower()
        if re.fullmatch(r"[\u3400-\u9fff]+", token):
            if len(token) == 1:
                tokens.append(token)
            else:
                tokens.extend(token[i : i + 2] for i in range(len(token) - 1))
            continue
        if not keep_stopwords and token in _STOPWORDS:
            continue
        if len(token) < 2 and not token.isdigit():
            continue
        tokens.append(token)
    return tokens


def token_set(text: str) -> set[str]:
    return set(content_tokens(text))


def token_recall(reference: str, candidate: str) -> float:
    """Fraction of reference content tokens present in the candidate.

    English tokens also accept a six-character prefix match, a deliberately
    small tolerance for derivations such as complexity/complex and
    increased/increase. Chinese bigrams must match exactly.
    """
    ref = token_set(reference)
    if not ref:
        return 0.0
    cand = token_set(candidate)
    if not cand:
        return 0.0
    prefixes = {
        token[:6]
        for token in cand
        if re.fullmatch(r"[a-z0-9%.-]+", token) and len(token) >= 5
    }
    matched = 0
    for token in ref:
        if token in cand:
            matched += 1
        elif re.fullmatch(r"[a-z0-9%.-]+", token) and len(token) >= 5 and token[:6] in prefixes:
            matched += 1
    return matched / len(ref)


def sequence_ratio(left: str, right: str) -> float:
    return SequenceMatcher(None, normalize_for_compare(left), normalize_for_compare(right)).ratio()


def find_ci(text: str, needle: str) -> tuple[int, int] | None:
    """Find a case-insensitive literal substring, returning original offsets."""
    if not needle:
        return None
    index = (text or "").lower().find(needle.lower())
    if index < 0:
        return None
    return index, index + len(needle)


def find_normalized_span(text: str, needle: str) -> tuple[int, int] | None:
    """Locate a quote whose whitespace differs from the source.

    Returns offsets in the original text. Only whitespace and Unicode dash
    differences are normalized, so the returned span still covers exact source
    characters.
    """
    if not needle:
        return None
    exact = find_ci(text, needle)
    if exact:
        return exact
    pattern_parts = [re.escape(part) for part in normalize_whitespace(needle).split(" ")]
    pattern = r"\s+".join(pattern_parts)
    pattern = pattern.replace(r"\u2010", r"[\u2010-\u2015-]")
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if match:
        return match.start(), match.end()
    return None


_NUMBER_RE = re.compile(r"(?<![A-Za-z])(\d+(?:[.,]\d+)?)\s*(%|‰)?")
_STAT_RE = re.compile(r"\b(?:p|P)\s*[<=>]\s*0?\.\d+|\b(?:95\s*%\s*CI|CI)\b")


def extract_numbers(text: str) -> list[str]:
    numbers = []
    for match in _NUMBER_RE.finditer(text or ""):
        value = match.group(1).replace(",", "")
        suffix = match.group(2) or ""
        numbers.append(f"{value}{suffix}")
    return numbers


def number_preservation(claim_text: str, evidence_text: str) -> tuple[float, list[str]]:
    """Return the fraction of claim numbers found in evidence and the missing ones."""
    wanted = extract_numbers(claim_text)
    if not wanted:
        return 1.0, []
    haystack = {number.replace(",", "") for number in extract_numbers(evidence_text)}
    missing = [number for number in wanted if number not in haystack]
    return (len(wanted) - len(missing)) / len(wanted), missing


def split_sentences(text: str, base_offset: int = 0) -> list[dict[str, Any]]:
    """Split prose into sentences while preserving absolute character offsets.

    This is deliberately conservative around abbreviations, decimals, initials
    and citation brackets. It is not a full syntactic parser.
    """
    segments: list[dict[str, Any]] = []
    if not text:
        return segments
    start = 0
    i = 0
    length = len(text)
    while i < length:
        char = text[i]
        boundary = char in ".!?。！？"
        if char == ";" and i > start:
            # Semicolons often separate parallel findings. Keep them as a
            # boundary only when both sides are long enough to be propositions.
            left = text[start:i].strip()
            right = text[i + 1 :].strip()
            if len(left) >= 25 and len(right) >= 25:
                boundary = True
        if not boundary:
            i += 1
            continue
        if char == ".":
            before = text[max(0, i - 12) : i].lower()
            after = text[i + 1 : i + 2]
            if after and not after.isspace() and after not in "\"'”’)]":
                i += 1
                continue
            word_match = re.search(r"([A-Za-z.]+)$", text[start:i])
            word = word_match.group(1).lower().strip(".") if word_match else ""
            if word in _ABBREVIATIONS:
                i += 1
                continue
            # Initials such as "J. Smith" and list markers such as "1."
            if re.fullmatch(r"[A-Z]", text[i - 1 : i]) and after and after.isupper():
                i += 1
                continue
            if i > 0 and text[i - 1].isdigit() and after and after.isdigit():
                i += 1
                continue
        end = i + 1
        # Include closing quotes/brackets immediately after punctuation.
        while end < length and text[end] in "\"'”’)]":
            end += 1
        raw = text[start:end]
        stripped = raw.strip()
        if len(stripped) >= 15:
            leading = len(raw) - len(raw.lstrip())
            trailing = len(raw) - len(raw.rstrip())
            segments.append(
                {
                    "text": stripped,
                    "start": base_offset + start + leading,
                    "end": base_offset + end - trailing,
                }
            )
        start = end
        i = end
    tail = text[start:]
    if len(tail.strip()) >= 15:
        leading = len(tail) - len(tail.lstrip())
        trailing = len(tail) - len(tail.rstrip())
        segments.append(
            {
                "text": tail.strip(),
                "start": base_offset + start + leading,
                "end": base_offset + start + len(tail) - trailing,
            }
        )
    return segments


def split_paragraphs(text: str, base_offset: int = 0) -> list[dict[str, Any]]:
    paragraphs: list[dict[str, Any]] = []
    for block_match in re.finditer(r"(?ms)(?:^|\n)[ \t]*([^\n](?:.*?))(?=\n[ \t]*\n|\Z)", text):
        block = block_match.group(1)
        if not block.strip():
            continue
        block_start = block_match.start(1)
        leading = len(block) - len(block.lstrip())
        trailing = len(block) - len(block.rstrip())
        stripped = block.strip()
        paragraphs.append(
            {
                "text": stripped,
                "start": base_offset + block_start + leading,
                "end": base_offset + block_start + len(block) - trailing,
            }
        )
    return paragraphs


def weighted_mean(pairs: Iterable[tuple[float, float]]) -> float:
    pairs = list(pairs)
    total = sum(weight for _, weight in pairs)
    if total <= 0:
        return 0.0
    return sum(value * weight for value, weight in pairs) / total


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def shorten(text: str, limit: int = 180) -> str:
    text = normalize_whitespace(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def relative_path(path: str | Path, root: str | Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(Path(root).resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def safe_slug(text: str, fallback: str = "document", limit: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (slug or fallback)[:limit].strip("-")


def md_escape_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def is_probably_cjk(text: str) -> bool:
    return detect_language(text) in {"zh", "mixed"}
