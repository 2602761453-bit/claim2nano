"""Evidence retrieval, minimum-sufficient span selection and alignment.

The aligner never fabricates evidence. Every evidence record is an exact slice of
the source document, and every offset is verified before export. If the supplied
quote cannot be located, the record is marked unlocated instead of silently
attached to the claim.
"""

from __future__ import annotations

import re
from typing import Any

from .config import Settings
from .document_reader import locator_for
from .util import (
    clamp,
    content_tokens,
    find_ci,
    find_normalized_span,
    normalize_whitespace,
    number_preservation,
    sequence_ratio,
    sha256_text,
    stable_id,
    token_recall,
)

OPPOSITE = {
    "increases": "decreases",
    "decreases": "increases",
    "causes": "prevents",
    "prevents": "causes",
    "improves": "worsens",
    "worsens": "improves",
    "outperforms": "underperforms",
    "underperforms": "outperforms",
    "reduces_risk_of": "increases_risk_of",
    "increases_risk_of": "reduces_risk_of",
}


def _sentence_contains_relation(text: str, relation_id: str, settings: Settings) -> bool:
    relation = settings.vocabulary.relations.get(relation_id)
    if not relation:
        return False
    for synonym in relation.synonyms:
        pattern = re.compile(rf"(?<![A-Za-z]){re.escape(synonym)}(?![A-Za-z])", re.IGNORECASE)
        if pattern.search(text or ""):
            return True
    return False


def _relation_signal(text: str, claim: dict[str, Any], settings: Settings) -> tuple[bool, bool]:
    """Return (claim_relation_present, opposite_relation_present)."""
    relation_id = claim.get("predicate_id")
    if not relation_id or relation_id == "unclassified_relationship":
        predicate_tokens = content_tokens(claim.get("predicate") or "")
        return bool(predicate_tokens and token_recall(claim.get("predicate") or "", text) >= 0.5), False
    present = _sentence_contains_relation(text, relation_id, settings)
    # Paraphrases such as "easier" for "improves" are not always exact
    # vocabulary synonyms. A strong predicate-token overlap is accepted as
    # surface support, while the untouched relation id remains in the output.
    if not present:
        predicate = claim.get("predicate") or ""
        if content_tokens(predicate) and token_recall(predicate, text) >= 0.5:
            present = True
    opposite = OPPOSITE.get(relation_id)
    opposite_present = bool(opposite and _sentence_contains_relation(text, opposite, settings))
    return present, opposite_present


def _support_flags(
    claim: dict[str, Any],
    evidence_text: str,
    settings: Settings,
) -> dict[str, Any]:
    claim_text = claim.get("text") or ""
    key_text = " ".join(
        part for part in [claim.get("subject") or "", claim.get("predicate") or "", claim.get("object") or ""] if part
    )
    key_coverage = token_recall(key_text, evidence_text)
    text_coverage = token_recall(claim_text, evidence_text)
    present, opposite = _relation_signal(evidence_text, claim, settings)
    numeric_score, missing_numbers = number_preservation(claim_text, evidence_text)
    direction_conflict = bool(opposite and not present and claim.get("direction"))
    # A verbatim or near-verbatim claim is direct evidence even when the
    # heuristic subject/object extraction failed (for example "This result
    # won ..." or a Chinese copular quantitative sentence).
    compact_claim = normalize_whitespace(claim_text).lower()
    compact_evidence = normalize_whitespace(evidence_text).lower()
    verbatim = bool(
        len(compact_claim) >= 30
        and (
            compact_claim in compact_evidence
            or compact_evidence in compact_claim
            or sequence_ratio(claim_text, evidence_text) >= 0.85
        )
    )
    if verbatim:
        key_coverage = max(key_coverage, text_coverage * 0.95)
        present = True
    causal_overreach = bool(
        claim.get("relation", {}).get("causal")
        and not re.search(r"(?i)\b(caus|led to|leads to|resulted in|results in|induced|due to|导致|引起)\w*", evidence_text)
    )
    has_number = bool(re.search(r"\d", claim_text))
    confidence = (
        0.40 * key_coverage
        + 0.20 * text_coverage
        + 0.18 * (1.0 if present else 0.0)
        + 0.12 * numeric_score
        + 0.10 * (0.0 if direction_conflict else 1.0)
    )
    return {
        "key_coverage": round(key_coverage, 4),
        "text_coverage": round(text_coverage, 4),
        "predicate_present": present,
        "opposite_predicate_present": opposite,
        "direction_conflict": direction_conflict,
        "verbatim_match": verbatim,
        "numeric_preservation": round(numeric_score, 4),
        "missing_numbers": missing_numbers,
        "has_number": has_number,
        "causal_overreach": causal_overreach,
        "support_score": round(clamp(confidence), 4),
    }


def _relationship_for(flags: dict[str, Any], settings: Settings, located: bool) -> str:
    if not located:
        return "insufficient"
    direct_min = float(settings.rules.thresholds.get("evidence_direct_min", 0.62))
    indirect_min = float(settings.rules.thresholds.get("evidence_indirect_min", 0.42))
    numeric_conflict = flags["has_number"] and flags["missing_numbers"]
    if (flags["direction_conflict"] or numeric_conflict) and (
        flags["predicate_present"] and flags["key_coverage"] >= 0.35
    ):
        return "contradicts"
    if (
        flags["support_score"] >= direct_min
        and flags["predicate_present"]
        and flags["key_coverage"] >= 0.38
    ):
        return "direct_support"
    if flags["support_score"] >= indirect_min and (flags["predicate_present"] or flags["key_coverage"] >= 0.65):
        return "indirect_support"
    if flags["support_score"] >= 0.20:
        return "contextual"
    return "insufficient"


def _sentence_score(claim: dict[str, Any], sentence: str, settings: Settings) -> float:
    flags = _support_flags(claim, sentence, settings)
    length = len(sentence)
    length_factor = 1.0 if 35 <= length <= 520 else 0.8
    return (
        0.55 * flags["key_coverage"]
        + 0.20 * flags["text_coverage"]
        + 0.15 * (1.0 if flags["predicate_present"] else 0.0)
        + 0.10 * flags["numeric_preservation"]
    ) * length_factor


def _scope_sentences(
    document: dict[str, Any],
    start: int,
    end: int,
    claim: dict[str, Any],
) -> list[dict[str, Any]]:
    candidates = [
        sentence
        for sentence in document.get("sentences") or []
        if sentence["start"] < end and sentence["end"] > start
    ]
    if candidates:
        return candidates
    source_sentence = claim.get("source_sentence")
    if source_sentence:
        for sentence in document.get("sentences") or []:
            if normalize_whitespace(sentence["text"]) == normalize_whitespace(source_sentence):
                return [sentence]
    return list(document.get("sentences") or [])


def _choose_window(
    claim: dict[str, Any],
    sentences: list[dict[str, Any]],
    settings: Settings,
) -> dict[str, Any] | None:
    if not sentences:
        return None
    scores = [_sentence_score(claim, sentence["text"], settings) for sentence in sentences]
    best_index = max(range(len(sentences)), key=lambda index: (scores[index], -len(sentences[index]["text"])))
    best = scores[best_index]
    source_sentence = normalize_whitespace(claim.get("source_sentence") or "")
    if source_sentence:
        for index, sentence in enumerate(sentences):
            if normalize_whitespace(sentence["text"]) == source_sentence:
                best_index = index
                best = scores[index] + 0.04
                break
    start_index = end_index = best_index
    current_flags = _support_flags(claim, sentences[best_index]["text"], settings)
    # Expand only when the current sentence loses essential claim content. The
    # objective rewards coverage but penalizes unnecessary context.
    while len(range(start_index, end_index + 1)) < 3:
        if current_flags["key_coverage"] >= 0.82 and current_flags["numeric_preservation"] >= 1.0:
            break
        left_gain = -1.0
        right_gain = -1.0
        if start_index > 0:
            candidate_text = " ".join(item["text"] for item in sentences[start_index - 1 : end_index + 1])
            left_gain = _sentence_score(claim, candidate_text, settings) - (best)
        if end_index + 1 < len(sentences):
            candidate_text = " ".join(item["text"] for item in sentences[start_index : end_index + 2])
            right_gain = _sentence_score(claim, candidate_text, settings) - (best)
        if max(left_gain, right_gain) <= 0.025:
            break
        if left_gain >= right_gain:
            start_index -= 1
        else:
            end_index += 1
        best = _sentence_score(
            claim, " ".join(item["text"] for item in sentences[start_index : end_index + 1]), settings
        )
        current_flags = _support_flags(
            claim, " ".join(item["text"] for item in sentences[start_index : end_index + 1]), settings
        )
    selected = sentences[start_index : end_index + 1]
    return {
        "start": selected[0]["start"],
        "end": selected[-1]["end"],
        "sentences": selected,
        "window_size": len(selected),
        "score": round(best, 4),
    }


def _best_fuzzy_sentence(
    quote: str,
    document: dict[str, Any],
    settings: Settings,
) -> dict[str, Any] | None:
    min_ratio = float(settings.rules.thresholds.get("fuzzy_match_min", 0.82))
    best: tuple[float, dict[str, Any]] | None = None
    for sentence in document.get("sentences") or []:
        ratio = sequence_ratio(quote, sentence["text"])
        if ratio >= min_ratio and (best is None or ratio > best[0]):
            best = (ratio, sentence)
    return best[1] if best else None


def _make_evidence(
    claim: dict[str, Any],
    document: dict[str, Any],
    start: int,
    end: int,
    settings: Settings,
    extraction_method: str,
    provided_quote_found: bool | None = None,
    supplied_quote: str | None = None,
    valid_slice: bool = True,
) -> dict[str, Any]:
    text = document["text"][start:end] if valid_slice else ""
    locator = locator_for(document, start, end)
    flags = _support_flags(claim, text, settings) if text else {
        "key_coverage": 0.0,
        "text_coverage": 0.0,
        "predicate_present": False,
        "opposite_predicate_present": False,
        "direction_conflict": False,
        "numeric_preservation": 0.0,
        "missing_numbers": [],
        "has_number": bool(re.search(r"\d", claim.get("text") or "")),
        "causal_overreach": False,
        "support_score": 0.0,
    }
    relationship = _relationship_for(flags, settings, bool(text))
    if provided_quote_found is False:
        relationship = "insufficient"
    evidence_id = stable_id("ev", f"{document.get('document_id')}|{start}|{end}|{claim.get('claim_id')}", 12)
    return {
        "evidence_id": evidence_id,
        "claim_ids": [claim.get("claim_id")],
        "text": text,
        "document_id": document.get("document_id"),
        "page": locator.get("page"),
        "section": locator.get("section"),
        "paragraph_id": locator.get("paragraph_id"),
        "char_start": start,
        "char_end": end,
        "bbox": locator.get("bbox"),
        "figure_table": _figure_table_label(text),
        "evidence_type": "figure_or_table_caption" if _figure_table_label(text) else "text",
        "relationship": relationship,
        "support": flags,
        "confidence": round(clamp(flags["support_score"]), 4),
        "extraction_method": extraction_method,
        "supplied_quote": supplied_quote,
        "provided_quote_found": provided_quote_found,
        "quote_sha256": sha256_text(text) if text else None,
        "locator_verified": valid_slice and document.get("text", "")[start:end] == text,
        "document_char_count": len(document.get("text", "")),
        "note": _evidence_note(relationship, flags),
    }


def _figure_table_label(text: str) -> str | None:
    match = re.match(r"(?i)^\s*(figure|fig\.?|table)\s*(\d+[A-Za-z]?)", text or "")
    if not match:
        return None
    return f"{match.group(1).rstrip('.').title()} {match.group(2)}"


def _evidence_note(relationship: str, flags: dict[str, Any]) -> str:
    if relationship == "contradicts":
        if flags["direction_conflict"]:
            return "Evidence contains the opposite direction of effect; requires human adjudication."
        if flags["missing_numbers"]:
            return "A quantitative value in the claim is absent from the evidence span."
    if relationship == "direct_support":
        return "Exact source span meets direct-support thresholds."
    if relationship == "indirect_support":
        return "Source span supports the claim but omits some wording or qualifiers."
    if relationship == "contextual":
        return "Source span is topically related but insufficient to verify the claim."
    return "No sufficient supporting span was found; claim must remain unresolved."


def _trim_paragraph_quote(
    claim: dict[str, Any],
    document: dict[str, Any],
    quote: str,
    quote_start: int,
    quote_end: int,
    settings: Settings,
) -> tuple[int, int, str]:
    scope = _scope_sentences(document, quote_start, quote_end, claim)
    if len(scope) <= 1:
        return quote_start, quote_end, "provided_quote_exact"
    window = _choose_window(claim, scope, settings)
    if not window:
        return quote_start, quote_end, "provided_quote_exact"
    # The reduced window is always a source slice, including the original
    # whitespace between the selected sentences.
    return window["start"], window["end"], "provided_quote_reduced_to_minimum_window"


def align_claim(
    claim: dict[str, Any],
    document: dict[str, Any],
    settings: Settings,
    alignment_mode: str = "minimum_sufficient",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return evidence records plus an alignment trace for one claim."""
    requests = claim.get("_evidence_requests") or []
    source_sentence = normalize_whitespace(claim.get("source_sentence") or "")
    evidence: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    if not document.get("text"):
        return evidence, {"status": "no_source_text", "requests": len(requests)}

    if not requests:
        requests = [{}]
    for request in requests:
        supplied_quote = normalize_whitespace(str(request.get("quote") or request.get("text") or ""))
        if not supplied_quote and source_sentence:
            supplied_quote = source_sentence
        quote_found: bool | None = None
        record: dict[str, Any] | None = None

        if supplied_quote:
            span = find_ci(document["text"], supplied_quote)
            method = "provided_quote_exact"
            if span is None:
                span = find_normalized_span(document["text"], supplied_quote)
                method = "provided_quote_normalized" if span else method
            if span is not None:
                start, end = span
                quote_found = True
                if alignment_mode == "minimum_sufficient":
                    start, end, reduction = _trim_paragraph_quote(
                        claim, document, supplied_quote, start, end, settings
                    )
                    if reduction != "provided_quote_exact":
                        method = reduction
                record = _make_evidence(
                    claim,
                    document,
                    start,
                    end,
                    settings,
                    method,
                    provided_quote_found=True,
                    supplied_quote=supplied_quote,
                )
            else:
                fuzzy = _best_fuzzy_sentence(supplied_quote, document, settings)
                if fuzzy:
                    quote_found = False
                    start, end = fuzzy["start"], fuzzy["end"]
                    record = _make_evidence(
                        claim,
                        document,
                        start,
                        end,
                        settings,
                        "fuzzy_sentence_match",
                        provided_quote_found=False,
                        supplied_quote=supplied_quote,
                    )
                else:
                    quote_found = False

        if record is None:
            source_matches = [
                sentence
                for sentence in document.get("sentences") or []
                if source_sentence and normalize_whitespace(sentence["text"]) == source_sentence
            ]
            scope = source_matches or list(document.get("sentences") or [])
            if not scope:
                trace.append({"provided_quote_found": quote_found, "selected": None, "reason": "no_sentences"})
                continue
            if alignment_mode == "as_supplied" and source_matches:
                window = {
                    "start": source_matches[0]["start"],
                    "end": source_matches[0]["end"],
                    "window_size": 1,
                    "score": 1.0,
                }
            else:
                window = _choose_window(claim, scope, settings)
            if not window:
                trace.append({"provided_quote_found": quote_found, "selected": None, "reason": "no_window"})
                continue
            method = "sentence_search" if quote_found is None else "provided_quote_not_found_best_sentence"
            record = _make_evidence(
                claim,
                document,
                window["start"],
                window["end"],
                settings,
                method,
                provided_quote_found=quote_found,
                supplied_quote=supplied_quote or None,
            )
        if record:
            record["claim_ids"] = [claim.get("claim_id")]
            evidence.append(record)
            trace.append(
                {
                    "provided_quote_found": quote_found,
                    "selected": {
                        "char_start": record["char_start"],
                        "char_end": record["char_end"],
                        "relationship": record["relationship"],
                        "extraction_method": record["extraction_method"],
                        "chars": record["char_end"] - record["char_start"],
                    },
                    "window_size": record["support"].get("window_size", 1),
                }
            )

    # Deduplicate identical spans per claim, keep strongest relationship.
    strength = {"direct_support": 5, "indirect_support": 4, "contextual": 3, "contradicts": 2, "insufficient": 1}
    unique: dict[tuple[int, int], dict[str, Any]] = {}
    for item in evidence:
        key = (item["char_start"], item["char_end"])
        if key not in unique or strength.get(item["relationship"], 0) > strength.get(unique[key]["relationship"], 0):
            unique[key] = item
    evidence = list(unique.values())
    claim["evidence_ids"] = [item["evidence_id"] for item in evidence]
    best_relationship = max(
        (item["relationship"] for item in evidence),
        key=lambda value: strength.get(value, 0),
        default="insufficient",
    )
    return evidence, {
        "status": "aligned" if evidence else "unresolved",
        "best_relationship": best_relationship,
        "evidence_count": len(evidence),
        "traces": trace,
    }
