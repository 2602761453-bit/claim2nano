"""Source metadata validation and provenance-chain construction.

Missing metadata is never filled with guessed values. Each field records its
origin (verified, user-supplied, inferred from the document, missing, invalid)
and the completeness score distinguishes absent data from invalid data.
"""

from __future__ import annotations

import re
from typing import Any

from .config import Settings, get_settings
from .util import SCHEMA_VERSION, SKILL_VERSION, clamp, sha256_text, stable_id, utc_now, weighted_mean

DOI_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Z0-9]+$", re.IGNORECASE)
FIELD_STATUSES = {"verified", "user_supplied", "inferred_from_document", "missing", "invalid"}
STATUS_FACTORS = {
    "verified": 1.0,
    "user_supplied": 0.9,
    "inferred_from_document": 0.75,
    "missing": 0.0,
    "invalid": 0.0,
}
REQUIRED_FIELDS = ["title", "authors", "year", "doi", "venue", "source_file"]


def _as_authors(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        # Only split explicit list separators; do not split family names.
        parts = re.split(r"\s*;\s*|\s+and\s+|,\s*(?=[A-Z][a-z]+\s+[A-Z])", value.strip())
        return [part.strip() for part in parts if part.strip()]
    return []


def _normalize_doi(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    text = re.sub(r"(?i)^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text)
    return text.rstrip(".,;") or None


def build_source_metadata(
    document: dict[str, Any],
    supplied: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    supplied = dict(supplied or {})
    merged = dict(document.get("metadata_input") or {})
    merged.update({key: value for key, value in supplied.items() if value not in (None, "", [])})
    origins = dict(document.get("metadata_origins") or {})
    for key, origin in (supplied.get("_origins") or {}).items():
        origins[key] = str(origin)
    verified_fields = set(supplied.get("verified_fields") or [])
    for field in verified_fields:
        origins[field] = "verified"

    # The local source file and checksum are verified facts about this run.
    if document.get("source_filename"):
        merged["source_file"] = document["source_filename"]
        origins["source_file"] = "verified"
    if document.get("source_sha256"):
        merged["source_sha256"] = document["source_sha256"]
        origins["source_sha256"] = "verified"

    fields: dict[str, Any] = {}
    statuses: dict[str, str] = {}
    invalid_values: dict[str, Any] = {}

    def assign(field: str, value: Any, normalizer=None) -> None:
        if value in (None, "", []):
            fields[field] = [] if field == "authors" else None
            statuses[field] = "missing"
            return
        normalized = normalizer(value) if normalizer else value
        if normalized in (None, "", []):
            fields[field] = [] if field == "authors" else None
            statuses[field] = "invalid"
            invalid_values[field] = value
            return
        fields[field] = normalized
        origin = origins.get(field, "user_supplied")
        statuses[field] = origin if origin in FIELD_STATUSES else "user_supplied"

    title = merged.get("title")
    assign("title", str(title).strip() if title else None)
    assign("authors", _as_authors(merged.get("authors")))
    if statuses.get("authors") == "missing" and merged.get("authors"):
        statuses["authors"] = "invalid"
        invalid_values["authors"] = merged.get("authors")

    year_value = merged.get("year")
    year = None
    if year_value not in (None, ""):
        match = re.search(r"\b(1[89]\d{2}|20\d{2}|21\d{2})\b", str(year_value))
        if match:
            year = int(match.group(1))
            minimum = int(settings.rules.metadata.get("valid_year_min", 1800))
            maximum = int(settings.rules.metadata.get("valid_year_max", 2100))
            if not minimum <= year <= maximum:
                year = None
    assign("year", year)

    doi = _normalize_doi(merged.get("doi"))
    if doi and not DOI_RE.match(doi):
        fields["doi"] = None
        statuses["doi"] = "invalid"
        invalid_values["doi"] = merged.get("doi")
    else:
        assign("doi", doi)

    assign("pmid", str(merged.get("pmid")).strip() if merged.get("pmid") else None)
    assign("venue", str(merged.get("venue")).strip() if merged.get("venue") else None)
    assign("publisher", str(merged.get("publisher")).strip() if merged.get("publisher") else None)
    assign("version", str(merged.get("version")).strip() if merged.get("version") else None)
    assign("publication_date", str(merged.get("publication_date")).strip() if merged.get("publication_date") else None)

    url = merged.get("url")
    if url and not re.match(r"^https?://", str(url)):
        url = None
        statuses["url"] = "invalid"
        invalid_values["url"] = merged.get("url")
    assign("url", str(url).strip() if url else None)
    assign("source_file", str(merged.get("source_file")).strip() if merged.get("source_file") else None)
    assign("source_sha256", str(merged.get("source_sha256")).strip() if merged.get("source_sha256") else None)
    assign(
        "retrieval_timestamp",
        str(merged.get("retrieval_timestamp")).strip() if merged.get("retrieval_timestamp") else None,
    )

    weights = settings.rules.weights.get("provenance_completeness") or {}
    components: list[dict[str, Any]] = []
    for field, weight in weights.items():
        status = statuses.get(field, "missing")
        factor = STATUS_FACTORS.get(status, 0.0)
        components.append(
            {
                "field": field,
                "weight": float(weight),
                "status": status,
                "factor": factor,
                "value": fields.get(field),
            }
        )
    score = weighted_mean((component["factor"], component["weight"]) for component in components)
    missing = [field for field, status in statuses.items() if status == "missing" and field in weights]
    invalid = [field for field, status in statuses.items() if status == "invalid"]
    identifiers = [field for field in ("doi", "pmid", "url", "source_sha256") if fields.get(field)]
    if not identifiers:
        score = min(score, 0.45)
    band = "high" if score >= 0.8 else "moderate" if score >= 0.55 else "low" if score >= 0.3 else "very_low"
    origins_present = {statuses.get(field) for field in statuses}
    if "verified" in origins_present:
        metadata_origin = "mixed_or_partially_verified" if len(origins_present) > 1 else "verified"
    elif "user_supplied" in origins_present:
        metadata_origin = "mixed_or_partially_supplied" if "inferred_from_document" in origins_present else "user_supplied"
    elif "inferred_from_document" in origins_present:
        metadata_origin = "inferred_from_document"
    else:
        metadata_origin = "missing"

    return {
        "document_id": document.get("document_id"),
        "fields": fields,
        "field_status": statuses,
        "field_origins": {key: statuses.get(key, "missing") for key in fields},
        "invalid_values": invalid_values,
        "metadata_origin": metadata_origin,
        "identifiers_present": identifiers,
        "completeness": {
            "score": round(score, 4),
            "band": band,
            "method": "weighted field status factors; inferred metadata discounted to 0.75; invalid/missing 0",
            "components": components,
            "missing_fields": missing,
            "invalid_fields": invalid,
        },
    }


def _source_uri(source: dict[str, Any]) -> str:
    fields = source.get("fields") or {}
    doi = fields.get("doi")
    if doi:
        return "https://doi.org/" + doi
    sha = fields.get("source_sha256")
    if sha:
        return f"urn:sha256:{sha}"
    return f"urn:claim2nano:document:{source.get('document_id')}"


def build_provenance(
    document: dict[str, Any],
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    settings: Settings | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    source = build_source_metadata(document, settings=settings)
    generated_at = generated_at or utc_now()
    evidence_by_id = {item["evidence_id"]: item for item in evidence}
    chains: list[dict[str, Any]] = []
    for claim in claims:
        claim_evidence = [evidence_by_id[item] for item in claim.get("evidence_ids", []) if item in evidence_by_id]
        chains.append(
            {
                "chain_id": stable_id("chain", claim["claim_id"], 10),
                "claim_id": claim["claim_id"],
                "source_document": source["document_id"],
                "source_uri": _source_uri(source),
                "claim_text_sha256": sha256_text(claim.get("text") or ""),
                "evidence": [
                    {
                        "evidence_id": item["evidence_id"],
                        "relationship": item["relationship"],
                        "quote_sha256": item["quote_sha256"],
                        "page": item["page"],
                        "section": item["section"],
                        "char_start": item["char_start"],
                        "char_end": item["char_end"],
                        "locator_verified": item["locator_verified"],
                    }
                    for item in claim_evidence
                ],
                "extraction_method": claim.get("derivation", {}).get("method"),
                "validated_by": f"claim2nano {settings.rules.thresholds.get('schema_version', '')}".strip(),
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "document_id": document.get("document_id"),
        "source": source,
        "source_uri": _source_uri(source),
        "chains": chains,
        "generation": {
            "generated_at": generated_at,
            "skill": "Claim2Nano",
            "skill_version": SKILL_VERSION,
            "agent": "claim2nano deterministic pipeline",
            "method": "agent-assisted or heuristic candidate generation; exact-span evidence alignment; controlled-vocabulary validation",
            "source_retrieval": "local_file" if document.get("source_filename") else "identifier_only_no_retrieval",
        },
        "rights": {
            "source_text": "Source text remains subject to the original publication's rights.",
            "generated_metadata": "Generated claim and provenance metadata may be reused with attribution.",
            "license": None,
            "license_status": "not_reported",
        },
    }
