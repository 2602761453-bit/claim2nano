"""Deterministic candidate generation and compound-sentence decomposition.

The Skill's strongest path is an agent-supplied candidate list. This module is
the reproducible fallback and also supplies the local benchmark baseline
representation of what a general-purpose agent tends to return: whole
paragraphs. It is deliberately a candidate generator, not a claim oracle.
"""

from __future__ import annotations

import re
from typing import Any

from .claim_normalizer import (
    CAUSAL_CUES,
    CORRELATION_CUES,
    METHOD_CUES,
    _has_result_cue,
    has_negative_cue,
    split_compound_sentence,
    split_outcome_lists,
    split_paired_groups,
)
from .config import Settings
from .util import content_tokens, normalize_whitespace, token_recall

SKIP_SECTIONS = {"references", "acknowledgements", "acknowledgments", "supporting information"}
LOW_VALUE_PATTERNS = [
    r"(?i)^(?:we thank|the authors thank|funding|conflict of interest|data availability)",
    r"(?i)^(?:copyright|©|creative commons|open access)",
    r"(?i)^(?:received|accepted|published|citation):",
    r"(?i)^(?:figure|fig\.?|table)\s+\d+",
    r"(?i)^(?:\d+\s+)?(?:references?|bibliography)$",
    r"(?i)^(?:this|these|our) results? (?:show|shows|suggest|suggests|indicate|indicates)\b",
]


def _sentence_score(sentence: dict[str, Any], task: str | None) -> float:
    text = sentence["text"]
    section = (sentence.get("section") or "").lower()
    score = 0.0
    if _has_result_cue(text):
        score += 2.0
    if CAUSAL_CUES.search(text):
        score += 1.2
    if CORRELATION_CUES.search(text):
        score += 0.9
    if has_negative_cue(text):
        score += 1.0
    if re.search(r"\d", text):
        score += 0.8
    if re.search(r"(?i)\b(compared with|compared to|higher|lower|greater|than|versus|vs\.)\b|(?:高于|低于|优于|相比)", text):
        score += 0.5
    if re.search(r"(?i)\b(abstract|summary)\b", section):
        score += 1.4
    elif re.search(r"(?i)\b(result|finding|outcome)s?\b", section):
        score += 1.5
    elif re.search(r"(?i)\b(discussion|conclusion)\b", section):
        score += 0.8
    elif re.search(r"(?i)\b(method|material)\b", section):
        score -= 0.8
    if METHOD_CUES.search(text) and not re.search(r"\d", text):
        score -= 0.5
    if re.search(r"(?i)\b(we|our)\b.*\b(recruited|collected|measured|performed|conducted|used)\b", text):
        score -= 0.4
    if len(text) < 45:
        score -= 1.0
    if len(text) > 500:
        score -= 0.8
    if task:
        task_tokens = content_tokens(task)
        if task_tokens:
            score += 1.2 * token_recall(task, text)
    return score


def _is_low_value(text: str, section: str | None) -> bool:
    if (section or "").lower() in SKIP_SECTIONS:
        return True
    if any(re.search(pattern, text) for pattern in LOW_VALUE_PATTERNS):
        return True
    if text.count("[") >= 3 and len(re.findall(r"\[\d+", text)) >= 3:
        return True
    return False


def decompose_document(
    document: dict[str, Any],
    settings: Settings,
    task: str | None = None,
    max_claims: int | None = None,
) -> list[dict[str, Any]]:
    """Propose atomic claim candidates from document sentences.

    Compound sentences are split only when both sides contain an independently
    verifiable result predicate. Each returned item keeps its original sentence
    so that evidence alignment can localize the source span exactly.
    """
    limit = max_claims or int(settings.rules.thresholds.get("max_heuristic_claims", 60))
    scored: list[tuple[float, dict[str, Any]]] = []
    for sentence in document.get("sentences") or []:
        text = sentence["text"]
        section = sentence.get("section") or ""
        if _is_low_value(text, section):
            continue
        if not _has_result_cue(text) and not (task and re.search(r"(?i)method|how|protocol|procedure", task)):
            continue
        score = _sentence_score(sentence, task)
        if score <= 0.4:
            continue
        scored.append((score, sentence))
    scored.sort(key=lambda item: (-item[0], item[1]["start"]))

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for score, sentence in scored:
        outcomes = split_outcome_lists(sentence["text"])
        if outcomes:
            parts = outcomes
        else:
            parts = split_compound_sentence(sentence["text"], settings)
            paired = split_paired_groups(sentence["text"])
            if paired and len(parts) == 1:
                parts.extend(paired)
        if not parts:
            continue
        for part in parts:
            part = normalize_whitespace(part)
            key = re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", part.lower())
            if not key or key in seen:
                continue
            seen.add(key)
            candidates.append(
                {
                    "text": part,
                    "source_sentence": sentence["text"],
                    "evidence": [{"quote": sentence["text"]}],
                    "extraction_method": "heuristic_decomposer",
                    "_score": round(score, 3),
                }
            )
            if len(candidates) >= limit:
                return candidates
    return candidates


def paragraph_baseline(document: dict[str, Any], max_claims: int = 12) -> list[dict[str, Any]]:
    """Local benchmark control: one claim per paragraph, whole paragraph as evidence.

    This intentionally imitates a general-purpose summarizer and is NOT a
    platform baseline or a precomputed official answer.
    """
    candidates: list[dict[str, Any]] = []
    for paragraph in document.get("paragraphs") or []:
        text = normalize_whitespace(paragraph.get("text") or "")
        if len(text) < 60:
            continue
        if _is_low_value(text, paragraph.get("section")):
            continue
        candidates.append(
            {
                "text": text,
                "source_sentence": text,
                "evidence": [{"quote": text}],
                "extraction_method": "paragraph_baseline",
            }
        )
        if len(candidates) >= max_claims:
            break
    return candidates
