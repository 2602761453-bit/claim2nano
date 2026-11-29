"""Claim identity, duplicate detection and contradiction signalling.

Near-duplicates are flagged, never silently merged. Claims with different
conditions, populations, comparison groups or time scopes are kept separate even
when their wording is similar. Conflicts are recorded for human adjudication.
"""

from __future__ import annotations

import re
from typing import Any

from .config import Settings
from .util import normalize_for_compare, normalize_whitespace, sequence_ratio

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
NO_EFFECT = "no_effect_on"


def _signature(claim: dict[str, Any], fields: list[str]) -> str:
    values: list[str] = []
    for field in fields:
        value = claim.get(field)
        if isinstance(value, list):
            value = "|".join(sorted(normalize_whitespace(str(item)).lower() for item in value))
        values.append(normalize_for_compare(str(value or "")))
    return "::".join(values)


def _conditions_key(claim: dict[str, Any]) -> str:
    conditions = claim.get("conditions") or []
    return "|".join(sorted(normalize_for_compare(str(item)) for item in conditions))


_NON_CONDITION_WORDS = {
    "the", "a", "an", "earlier", "previous", "prior", "separate", "experiment",
    "study", "analysis", "report", "reported", "according",
}


def _conditions_tokens(claim: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()
    for condition in claim.get("conditions") or []:
        tokens.update(
            token
            for token in normalize_for_compare(str(condition)).split()
            if token not in _NON_CONDITION_WORDS
        )
    return tokens


def _conditions_comparable(previous: dict[str, Any], claim: dict[str, Any]) -> tuple[bool, bool]:
    """Return (comparable, identical) for two condition sets."""
    previous_key = _conditions_key(previous)
    key = _conditions_key(claim)
    if previous_key == key:
        return True, True
    previous_tokens = _conditions_tokens(previous)
    tokens = _conditions_tokens(claim)
    if not previous_tokens or not tokens:
        return False, False
    union = previous_tokens | tokens
    overlap = len(previous_tokens & tokens) / len(union) if union else 0.0
    # Only strongly overlapping conditions are treated as comparable. This
    # keeps nitrogen-limited and nitrogen-rich experiments separate.
    return overlap >= 0.8, False


def detect_duplicates(
    claims: list[dict[str, Any]],
    settings: Settings,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    seen: dict[str, str] = {}
    threshold = float(settings.rules.thresholds.get("near_duplicate_min", 0.92))
    for index, claim in enumerate(claims):
        text_key = normalize_for_compare(claim.get("text") or "")
        context_key = _conditions_key(claim) + "::" + _signature(claim, ["population"])
        exact_key = text_key + "::" + context_key
        if exact_key in seen:
            primary = seen[exact_key]
            claim["duplicate"] = {"status": "exact_duplicate", "duplicate_of": primary, "similarity": 1.0}
            claim["review_required"] = True
            claim["review_reasons"].append("duplicate_claim")
            issues.append(
                {
                    "code": "exact_duplicate_claim",
                    "severity": "warning",
                    "message": f"{claim['claim_id']} duplicates {primary} with the same context.",
                    "claim_ids": [primary, claim["claim_id"]],
                    "evidence_ids": [],
                    "action": "Keep one assertion or explicitly document why both occurrences are needed.",
                }
            )
            continue
        seen[exact_key] = claim["claim_id"]

        # Near duplicates are compared only within the same experimental context.
        for previous in claims[:index]:
            if _conditions_key(previous) != _conditions_key(claim):
                continue
            if _signature(previous, ["population"]) != _signature(claim, ["population"]):
                continue
            similarity = sequence_ratio(previous.get("text") or "", claim.get("text") or "")
            if similarity >= threshold:
                claim["duplicate"] = {
                    "status": "near_duplicate",
                    "duplicate_of": previous["claim_id"],
                    "similarity": round(similarity, 4),
                }
                claim["review_required"] = True
                claim["review_reasons"].append("near_duplicate_claim")
                issues.append(
                    {
                        "code": "near_duplicate_claim",
                        "severity": "info",
                        "message": f"{claim['claim_id']} is {similarity:.2f} similar to {previous['claim_id']} in the same context.",
                        "claim_ids": [previous["claim_id"], claim["claim_id"]],
                        "evidence_ids": [],
                        "action": "Review whether the difference in wording changes the assertion.",
                    }
                )
                break
    return claims, issues


def detect_contradictions(
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    settings: Settings,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    evidence_by_id = {item["evidence_id"]: item for item in evidence}
    for index, claim in enumerate(claims):
        for previous in claims[:index]:
            if (
                previous.get("duplicate", {}).get("status") == "exact_duplicate"
                or claim.get("duplicate", {}).get("status") == "exact_duplicate"
            ):
                continue
            if _signature(previous, ["subject", "object"]) != _signature(claim, ["subject", "object"]):
                continue
            comparable, identical_conditions = _conditions_comparable(previous, claim)
            if not comparable:
                continue
            previous_relation = previous.get("predicate_id")
            relation = claim.get("predicate_id")
            conflict_type = None
            if OPPOSITE.get(previous_relation) == relation or OPPOSITE.get(relation) == previous_relation:
                conflict_type = "opposite_relationship"
            elif previous_relation == NO_EFFECT and relation not in {NO_EFFECT, "unclassified_relationship"}:
                conflict_type = "no_effect_vs_effect"
            elif relation == NO_EFFECT and previous_relation not in {NO_EFFECT, "unclassified_relationship"}:
                conflict_type = "no_effect_vs_effect"
            elif previous.get("polarity") != claim.get("polarity") and previous_relation == relation:
                conflict_type = "opposite_polarity"
            elif previous.get("relation", {}).get("causal") != claim.get("relation", {}).get("causal"):
                if {previous_relation, relation} & {"associated_with", "causes"}:
                    conflict_type = "causal_vs_correlational"
            if conflict_type:
                claim["conflicts_with"].append(
                    {"claim_id": previous["claim_id"], "type": conflict_type}
                )
                claim["review_required"] = True
                claim["review_reasons"].append("contradictory_claims")
                previous["conflicts_with"].append({"claim_id": claim["claim_id"], "type": conflict_type})
                previous["review_required"] = True
                previous["review_reasons"].append("contradictory_claims")
                issues.append(
                    {
                        "code": "contradictory_claims",
                        "severity": "error",
                        "message": (
                            f"{claim['claim_id']} and {previous['claim_id']} conflict ({conflict_type}) "
                            + (
                                "under the same recorded conditions."
                                if identical_conditions
                                else "under related but not identical recorded conditions; context must be checked."
                            )
                        ),
                        "claim_ids": [previous["claim_id"], claim["claim_id"]],
                        "evidence_ids": previous.get("evidence_ids", []) + claim.get("evidence_ids", []),
                        "action": "Inspect both source passages and adjudicate; do not silently choose one.",
                        "details": {
                            "conditions_identical": identical_conditions,
                            "previous_conditions": previous.get("conditions"),
                            "claim_conditions": claim.get("conditions"),
                        },
                    }
                )
            # Numeric disagreement for the same subject/object and conditions.
            if (
                claim.get("value") is not None
                and previous.get("value") is not None
                and claim.get("unit")
                and claim.get("unit") == previous.get("unit")
                and claim.get("measurement")
                and previous.get("measurement")
                and normalize_for_compare(claim.get("measurement") or "") == normalize_for_compare(previous.get("measurement") or "")
                and abs(float(claim["value"]) - float(previous["value"])) > 1e-9
            ):
                issues.append(
                    {
                        "code": "conflicting_quantitative_values",
                        "severity": "warning",
                        "message": f"{claim['claim_id']} and {previous['claim_id']} report different values for the same measurement and conditions.",
                        "claim_ids": [previous["claim_id"], claim["claim_id"]],
                        "evidence_ids": previous.get("evidence_ids", []) + claim.get("evidence_ids", []),
                        "action": "Check whether the values refer to different subgroups or time points.",
                    }
                )
        for evidence_id in claim.get("evidence_ids", []):
            item = evidence_by_id.get(evidence_id)
            if item and item.get("relationship") == "contradicts":
                claim["review_required"] = True
                claim["review_reasons"].append("evidence_contradicts_claim")
                issues.append(
                    {
                        "code": "claim_evidence_conflict",
                        "severity": "error",
                        "message": f"Evidence {evidence_id} contradicts {claim['claim_id']} (direction or quantitative mismatch).",
                        "claim_ids": [claim["claim_id"]],
                        "evidence_ids": [evidence_id],
                        "action": "Re-read the passage; revise the claim or record the disagreement as a conflict.",
                    }
                )
    for claim in claims:
        claim["review_reasons"] = list(dict.fromkeys(claim.get("review_reasons") or []))
    return claims, issues
