"""Claim quality control, validation states, confidence scoring and review queue."""

from __future__ import annotations

import re
from typing import Any

from .config import Settings
from .util import SCHEMA_VERSION, clamp, normalize_whitespace, weighted_mean

RELATIONSHIP_STRENGTH = {
    "direct_support": 5,
    "indirect_support": 4,
    "contextual": 3,
    "contradicts": 2,
    "insufficient": 1,
}


def _issue(
    code: str,
    severity: str,
    message: str,
    claim: dict[str, Any] | None = None,
    evidence_ids: list[str] | None = None,
    action: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "claim_ids": [claim["claim_id"]] if claim else [],
        "evidence_ids": evidence_ids or [],
        "action": action,
        "details": details or {},
    }


def _localization_score(evidence: list[dict[str, Any]]) -> float:
    if not evidence:
        return 0.0
    best = 0.0
    for item in evidence:
        if not item.get("locator_verified"):
            score = 0.2
        elif item.get("extraction_method", "").startswith("provided_quote_exact"):
            score = 1.0
        elif item.get("extraction_method", "").startswith("provided_quote"):
            score = 0.92
        elif item.get("extraction_method") == "sentence_search":
            score = 0.85
        elif item.get("extraction_method") == "fuzzy_sentence_match":
            score = 0.65
        else:
            score = 0.55
        if item["relationship"] in {"direct_support", "indirect_support"}:
            score += 0.03
        best = max(best, score)
    return clamp(best)


def assess_confidence(
    claim: dict[str, Any],
    evidence: list[dict[str, Any]],
    provenance: dict[str, Any],
    settings: Settings,
) -> dict[str, Any]:
    factors = dict(claim.get("confidence", {}).get("factors") or {})
    extraction = float(factors.get("extraction", {}).get("score", 0.5))
    atomicity = float(claim.get("atomicity", {}).get("score", 0.0))
    best = max(
        evidence,
        key=lambda item: RELATIONSHIP_STRENGTH.get(item.get("relationship"), 0),
        default=None,
    )
    if best:
        relevance = float(best.get("support", {}).get("key_coverage", 0.0))
        numeric = float(best.get("support", {}).get("numeric_preservation", 0.0))
        predicate = 1.0 if best.get("support", {}).get("predicate_present") else 0.0
        evidence_completeness = 0.5 * relevance + 0.3 * numeric + 0.2 * predicate
        relationship = float(factors.get("relationship", {}).get("score", 0.5))
        if best.get("relationship") == "contradicts":
            relationship = min(relationship, 0.3)
    else:
        relevance = 0.0
        evidence_completeness = 0.0
        relationship = min(float(factors.get("relationship", {}).get("score", 0.5)), 0.35)
    localization = _localization_score(evidence)
    provenance_score = float((provenance.get("source", {}).get("completeness") or {}).get("score", 0.0))
    values = {
        "extraction": clamp(extraction),
        "atomicity": clamp(atomicity),
        "evidence_relevance": clamp(relevance),
        "evidence_completeness": clamp(evidence_completeness),
        "localization": clamp(localization),
        "relationship": clamp(relationship),
        "provenance": clamp(provenance_score),
    }
    weights = settings.rules.weights.get("confidence") or {}
    overall = weighted_mean(
        (values[field], float(weights.get(field, 0.0)))
        for field in values
        if field in weights
    )
    if best and best.get("relationship") in {"contextual", "insufficient"}:
        overall = min(overall, 0.45)
    if not evidence:
        overall = min(overall, 0.35)
    if best and best.get("relationship") == "contradicts":
        overall = min(overall, 0.25)
    return {
        "overall": round(clamp(overall), 4),
        "interpretation": "heuristic_quality_score_not_calibrated_probability",
        "formula": "weighted mean of extraction, atomicity, evidence relevance/completeness, localization, relationship and provenance factors",
        "weights": {field: float(weights.get(field, 0.0)) for field in values},
        "factors": {
            "extraction": {"score": round(values["extraction"], 4), "basis": "candidate source and field completeness"},
            "atomicity": {"score": round(values["atomicity"], 4), "basis": "automated atomicity heuristic"},
            "evidence_relevance": {
                "score": round(values["evidence_relevance"], 4),
                "basis": "claim-key token coverage in selected span",
            },
            "evidence_completeness": {
                "score": round(values["evidence_completeness"], 4),
                "basis": "coverage, numeric preservation and predicate presence",
            },
            "localization": {
                "score": round(values["localization"], 4),
                "basis": "offset verification and extraction method",
            },
            "relationship": {
                "score": round(values["relationship"], 4),
                "basis": "controlled-vocabulary mapping and conflict status",
            },
            "provenance": {
                "score": round(values["provenance"], 4),
                "basis": "weighted source metadata completeness",
            },
        },
        "calibration": "none",
    }


def validate_claims(
    document: dict[str, Any],
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    provenance: dict[str, Any],
    settings: Settings,
    additional_issues: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    issues: list[dict[str, Any]] = list(additional_issues or [])
    evidence_by_id = {item["evidence_id"]: item for item in evidence}
    thresholds = settings.rules.thresholds
    claim_statuses: dict[str, str] = {}
    for claim in claims:
        claim_issues: list[dict[str, Any]] = []
        claim_evidence = [evidence_by_id[item] for item in claim.get("evidence_ids", []) if item in evidence_by_id]
        if not claim.get("subject"):
            claim_issues.append(
                _issue("missing_subject", "warning", "Atomic subject could not be identified.", claim, action="Review subject extraction.")
            )
            claim["review_required"] = True
            claim["review_reasons"].append("subject_not_identified")
        if not claim.get("object") or claim.get("object") == "not_reported":
            claim_issues.append(
                _issue("missing_object", "warning", "Atomic object could not be identified.", claim, action="Review object extraction.")
            )
            claim["review_required"] = True
            claim["review_reasons"].append("object_not_identified")
        atomicity = float(claim.get("atomicity", {}).get("score", 0.0))
        if atomicity < float(thresholds.get("atomic_claim_warning", 0.6)):
            claim_issues.append(
                _issue(
                    "non_atomic_claim",
                    "error",
                    f"Atomicity score {atomicity:.2f} is below the error threshold; the claim likely combines multiple findings.",
                    claim,
                    action="Decompose the claim before export.",
                    details={"atomicity": claim.get("atomicity")},
                )
            )
            claim["review_required"] = True
            claim["review_reasons"].append("non_atomic_claim")
        elif atomicity < float(thresholds.get("atomic_claim_valid", 0.8)):
            claim_issues.append(
                _issue(
                    "atomicity_warning",
                    "warning",
                    f"Atomicity score {atomicity:.2f} is below the preferred threshold.",
                    claim,
                    action="Review qualifiers and coordination.",
                )
            )
            claim["review_required"] = True
            claim["review_reasons"].append("atomicity_below_threshold")
        if claim.get("predicate_id") == "unclassified_relationship":
            claim_issues.append(
                _issue(
                    "unmapped_relationship",
                    "warning",
                    "No controlled-vocabulary predicate matched the relationship; the natural-language predicate is preserved.",
                    claim,
                    action="Map manually or add a reviewed synonym to relation_vocabulary.yaml.",
                )
            )
            claim["review_required"] = True
            claim["review_reasons"].append("relationship_not_mapped")
        if claim.get("classification", {}).get("ambiguous"):
            claim_issues.append(
                _issue(
                    "ambiguous_claim_type",
                    "warning",
                    claim.get("classification", {}).get("reason") or "Claim type cues conflict.",
                    claim,
                    action="Human review of claim type is required.",
                )
            )
            claim["review_required"] = True
            claim["review_reasons"].append("claim_type_ambiguous")

        if not claim_evidence:
            claim_issues.append(
                _issue(
                    "missing_evidence",
                    "error",
                    "No source evidence span could be located for this claim.",
                    claim,
                    action="Locate an exact supporting passage or mark the claim unresolved.",
                )
            )
        for item in claim_evidence:
            support = item.get("support") or {}
            if not item.get("locator_verified"):
                claim_issues.append(
                    _issue(
                        "evidence_offset_invalid",
                        "error",
                        f"Evidence {item['evidence_id']} offsets do not reproduce the quoted source text.",
                        claim,
                        [item["evidence_id"]],
                        action="Recompute character offsets from the original source.",
                    )
                )
            if item.get("provided_quote_found") is False:
                claim_issues.append(
                    _issue(
                        "provided_quote_not_found",
                        "warning",
                        "The supplied evidence quote could not be located verbatim; the closest source sentence was recorded instead.",
                        claim,
                        [item["evidence_id"]],
                        action="Verify the quote and source version.",
                    )
                )
            if item.get("relationship") == "contradicts":
                claim_issues.append(
                    _issue(
                        "claim_evidence_conflict",
                        "error",
                        "The evidence span contradicts the claim's direction or quantitative content.",
                        claim,
                        [item["evidence_id"]],
                        action="Do not export as supported; adjudicate the disagreement.",
                    )
                )
            if item.get("relationship") in {"contextual", "insufficient"}:
                claim_issues.append(
                    _issue(
                        "insufficient_evidence",
                        "error",
                        f"Evidence relationship is '{item.get('relationship')}', which is insufficient to verify the claim.",
                        claim,
                        [item["evidence_id"]],
                        action="Find a more direct span or mark the claim unresolved.",
                        details={"support": support},
                    )
                )
            if support.get("missing_numbers"):
                claim_issues.append(
                    _issue(
                        "quantitative_value_mismatch",
                        "error",
                        "Claim numbers are missing from the selected evidence: " + ", ".join(support["missing_numbers"]),
                        claim,
                        [item["evidence_id"]],
                        action="Align the quantitative value with the exact source sentence.",
                    )
                )
            if support.get("direction_conflict"):
                claim_issues.append(
                    _issue(
                        "direction_conflict",
                        "error",
                        "The selected evidence expresses the opposite direction of effect.",
                        claim,
                        [item["evidence_id"]],
                        action="Check subject/object orientation and predicate polarity.",
                    )
                )
            if support.get("causal_overreach"):
                correlation_cue = bool(re.search(r"(?i)\b(associated|correlat|相关|关联)\b", item.get("text") or ""))
                claim_issues.append(
                    _issue(
                        "causal_overreach",
                        "error" if correlation_cue else "warning",
                        "A causal relation was asserted but the selected evidence lacks explicit causal language.",
                        claim,
                        [item["evidence_id"]],
                        action="Downgrade to association or cite an explicit causal passage.",
                    )
                )
                claim["review_required"] = True
                claim["review_reasons"].append("causal_overreach")
            if item.get("char_end", 0) - item.get("char_start", 0) < int(thresholds.get("evidence_quote_min_chars", 30)):
                claim_issues.append(
                    _issue(
                        "evidence_too_short",
                        "warning",
                        "Evidence span is very short and may be ambiguous out of context.",
                        claim,
                        [item["evidence_id"]],
                        action="Expand to a complete clause preserving qualifiers.",
                    )
                )
            if item.get("char_end", 0) - item.get("char_start", 0) > int(thresholds.get("evidence_quote_max_chars", 700)):
                claim_issues.append(
                    _issue(
                        "evidence_span_too_broad",
                        "warning",
                        "Evidence span is broader than the configured minimum-sufficient limit.",
                        claim,
                        [item["evidence_id"]],
                        action="Reduce to the smallest sufficient sentence window.",
                    )
                )

        source_sentence = normalize_whitespace(claim.get("source_sentence") or "")
        source_conditions = claim.get("source_reference", {}).get("source_sentence") or ""
        if source_sentence and re.search(r"(?i)\b(under|at|during|when|compared with|compared to)\b", source_sentence):
            claim_text_lower = (claim.get("text") or "").lower()
            if not any(cond.lower() in claim_text_lower for cond in claim.get("conditions") or []):
                claim_issues.append(
                    _issue(
                        "qualifier_not_preserved",
                        "warning",
                        "The source sentence contains a condition or comparison that is absent from the atomic claim text.",
                        claim,
                        action="Restore the qualifier before export.",
                    )
                )
                claim["review_required"] = True
                claim["review_reasons"].append("qualifier_not_preserved")

        if claim.get("duplicate", {}).get("status") in {"exact_duplicate", "near_duplicate"}:
            claim_issues.append(
                _issue(
                    f"{claim['duplicate']['status']}",
                    "warning" if claim["duplicate"]["status"] == "near_duplicate" else "info",
                    f"Claim is marked as a {claim['duplicate']['status']}.",
                    claim,
                    action="Review whether to retain both records.",
                )
            )

        provenance_score = float((provenance.get("source", {}).get("completeness") or {}).get("score", 0.0))
        if provenance_score < float(thresholds.get("provenance_error", 0.3)):
            claim_issues.append(
                _issue(
                    "provenance_very_incomplete",
                    "error",
                    f"Provenance completeness is {provenance_score:.2f}, below the error threshold.",
                    claim,
                    action="Supply source metadata or mark missing fields explicitly.",
                )
            )
        elif provenance_score < float(thresholds.get("provenance_warning", 0.55)):
            claim_issues.append(
                _issue(
                    "provenance_incomplete",
                    "warning",
                    f"Provenance completeness is {provenance_score:.2f}; source traceability is limited.",
                    claim,
                    action="Add available authors, year, venue and identifier.",
                )
            )

        claim["confidence"] = assess_confidence(claim, claim_evidence, provenance, settings)
        confidence = float(claim["confidence"]["overall"])
        if confidence < float(thresholds.get("confidence_error", 0.3)):
            claim_issues.append(
                _issue("low_confidence", "error", f"Overall heuristic confidence {confidence:.2f} is very low.", claim)
            )
        elif confidence < float(thresholds.get("confidence_warning", 0.5)):
            claim_issues.append(
                _issue("confidence_warning", "warning", f"Overall heuristic confidence {confidence:.2f} is low.", claim)
            )

        errors = [issue for issue in claim_issues if issue["severity"] == "error"]
        warnings = [issue for issue in claim_issues if issue["severity"] == "warning"]
        relationships = {item.get("relationship") for item in claim_evidence}
        supported = bool(relationships & {"direct_support", "indirect_support"})
        if errors:
            status = "invalid"
        elif not supported:
            status = "insufficient_evidence"
        elif claim.get("review_required"):
            status = "needs_human_review"
        elif warnings:
            status = "valid_with_warnings"
        else:
            status = "valid"
        if any(issue["code"] in {"claim_evidence_conflict", "direction_conflict", "quantitative_value_mismatch"} for issue in errors):
            status = "invalid"
        claim["validation"] = {
            "status": status,
            "reasons": [issue["code"] for issue in claim_issues],
            "issues": claim_issues,
        }
        claim["review_reasons"] = list(dict.fromkeys(claim.get("review_reasons") or []))
        claim_statuses[claim["claim_id"]] = status
        issues.extend(claim_issues)

    # Document-level provenance issues.
    provenance_score = float((provenance.get("source", {}).get("completeness") or {}).get("score", 0.0))
    source_fields = provenance.get("source", {}).get("fields") or {}
    if not source_fields.get("title"):
        issues.append(
            _issue(
                "missing_title",
                "warning",
                "Document title is missing; evidence can still be traced by checksum and offsets.",
                action="Supply title metadata if known.",
            )
        )
    if not source_fields.get("authors"):
        issues.append(_issue("missing_authors", "warning", "Author metadata is missing and was not invented."))
    if not source_fields.get("year"):
        issues.append(_issue("missing_year", "warning", "Publication year is missing and was not inferred from unrelated numbers."))
    if provenance.get("source", {}).get("invalid_values"):
        issues.append(
            _issue(
                "invalid_metadata",
                "error",
                "Some supplied metadata values are invalid.",
                details={"invalid": provenance["source"]["invalid_values"]},
                action="Correct or remove invalid values.",
            )
        )
    if provenance_score < float(thresholds.get("provenance_warning", 0.55)):
        issues.append(
            _issue(
                "provenance_completeness_low",
                "warning",
                f"Source provenance completeness is {provenance_score:.2f}.",
                action="Add available metadata; missing values are explicitly recorded.",
            )
        )

    statuses = list(claim_statuses.values())
    if not claims:
        overall = "unable_to_determine"
    elif any(status == "invalid" for status in statuses):
        overall = "invalid"
    elif all(status == "insufficient_evidence" for status in statuses):
        overall = "insufficient_evidence"
    elif any(status == "needs_human_review" for status in statuses):
        overall = "needs_human_review"
    elif any(status in {"invalid", "insufficient_evidence", "valid_with_warnings"} for status in statuses) or any(
        issue["severity"] in {"error", "warning"} for issue in issues
    ):
        overall = "valid_with_warnings"
    else:
        overall = "valid"

    review_queue = [
        {
            "claim_id": claim["claim_id"],
            "text": claim.get("text"),
            "validation_status": claim["validation"]["status"],
            "reasons": claim.get("review_reasons") or [],
            "recommended_action": _review_action(claim),
        }
        for claim in claims
        if claim.get("review_required") or claim["validation"]["status"] in {"invalid", "insufficient_evidence"}
    ]
    counts = {
        "claims_total": len(claims),
        "claims_valid": statuses.count("valid"),
        "claims_valid_with_warnings": statuses.count("valid_with_warnings"),
        "claims_needs_human_review": statuses.count("needs_human_review"),
        "claims_insufficient_evidence": statuses.count("insufficient_evidence"),
        "claims_invalid": statuses.count("invalid"),
        "errors": sum(1 for issue in issues if issue["severity"] == "error"),
        "warnings": sum(1 for issue in issues if issue["severity"] == "warning"),
        "review_queue": len(review_queue),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "status": overall,
        "issues": issues,
        "counts": counts,
        "claim_statuses": claim_statuses,
        "provenance_completeness": round(provenance_score, 4),
        "review_queue": review_queue,
        "method": "automated structural, atomicity, evidence, relationship, metadata and conflict checks; not peer review",
    }


def _review_action(claim: dict[str, Any]) -> str:
    reasons = set(claim.get("review_reasons") or [])
    if "contradictory_claims" in reasons or "evidence_contradicts_claim" in reasons:
        return "Compare both source passages and record a resolution or preserve the disagreement."
    if "non_atomic_claim" in reasons:
        return "Split into independently verifiable propositions and re-align evidence."
    if "relationship_not_mapped" in reasons:
        return "Confirm subject-predicate-object orientation and extend the controlled vocabulary if justified."
    if "insufficient_evidence" in reasons or "missing_evidence" in reasons:
        return "Locate a direct source span or mark the claim unsupported."
    if "qualifier_not_preserved" in reasons:
        return "Restore the experimental condition, population or comparison."
    return "Human review of claim wording, relation and evidence is required."
