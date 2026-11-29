from __future__ import annotations

from pathlib import Path

from rdflib import Dataset

from claim2nano.claim_normalizer import build_claim
from claim2nano.claim_validator import validate_claims
from claim2nano.config import get_settings
from claim2nano.deduplicator import detect_contradictions, detect_duplicates
from claim2nano.document_reader import read_document
from claim2nano.evidence_aligner import align_claim
from claim2nano.nanopub_exporter import export_nanopublications, validate_trig
from claim2nano.provenance_builder import build_provenance, build_source_metadata


def _provenance(tmp_path: Path, text: str) -> tuple[list, list, dict, object]:
    path = tmp_path / "edge.md"
    path.write_text(text, encoding="utf-8")
    metadata = {
        "title": "Edge fixture",
        "authors": ["A. Author"],
        "year": 2025,
        "venue": "Test Journal",
        "doi": "10.1234/edge.2025.1",
    }
    document = read_document(path, metadata=metadata)
    settings = get_settings()
    claims: list = []
    evidence: list = []
    raws = [
        sentence["text"]
        for sentence in document["sentences"]
        if not sentence["text"].startswith("#") and len(sentence["text"]) > 20
    ]
    for index, text_value in enumerate(raws):
        claim = build_claim({"text": text_value}, document, settings, index)
        claim_evidence, _ = align_claim(claim, document, settings)
        claims.append(claim)
        evidence.extend(claim_evidence)
    provenance = build_provenance(document, claims, evidence, settings)
    return claims, evidence, provenance, settings


def test_duplicates_and_contradictions_are_flagged_without_merging(tmp_path: Path) -> None:
    claims, evidence, _provenance_data, settings = _provenance(
        tmp_path,
        "Treatment X increased biomass by 12% under nitrogen-limited conditions. "
        "Treatment X did not significantly affect root length under nitrogen-limited conditions. "
        "An earlier experiment reported that Treatment X decreased biomass by 8% under nitrogen-limited conditions. "
        "Treatment X increased biomass by 20% under nitrogen-rich conditions. "
        "Treatment X increased biomass by 12% under nitrogen-limited conditions.",
    )
    claims, duplicate_issues = detect_duplicates(claims, settings)
    claims, conflict_issues = detect_contradictions(claims, evidence, settings)
    assert any(claim["duplicate"]["status"] == "exact_duplicate" for claim in claims)
    assert any(issue["code"] == "exact_duplicate_claim" for issue in duplicate_issues)
    assert any(issue["code"] == "contradictory_claims" for issue in conflict_issues)
    nitrogen_limited = [
        claim for claim in claims if "nitrogen-limited" in claim["text"] and "earlier" not in claim["text"]
    ]
    nitrogen_rich = [claim for claim in claims if "nitrogen-rich" in claim["text"]]
    assert len(nitrogen_limited) >= 1 and len(nitrogen_rich) == 1
    assert not any(
        other["claim_id"] == nitrogen_rich[0]["claim_id"] for other in nitrogen_limited[0]["conflicts_with"]
    ), "different nitrogen conditions must not be silently merged or treated as the same experiment"


def test_validation_states_and_review_queue(tmp_path: Path) -> None:
    claims, evidence, provenance, settings = _provenance(
        tmp_path,
        "Treatment X increased biomass by 12% under nitrogen-limited conditions.",
    )
    claims, duplicate_issues = detect_duplicates(claims, settings)
    claims, conflict_issues = detect_contradictions(claims, evidence, settings)
    validation = validate_claims(
        {}, claims, evidence, provenance, settings, additional_issues=duplicate_issues + conflict_issues
    )
    assert validation["status"] in {"valid", "valid_with_warnings"}
    assert validation["counts"]["claims_total"] == 1
    assert claims[0]["validation"]["status"] in {"valid", "valid_with_warnings"}


def test_missing_and_invalid_metadata_are_distinct(tmp_path: Path) -> None:
    path = tmp_path / "missing.md"
    path.write_text("A result without metadata.", encoding="utf-8")
    document = read_document(path)
    settings = get_settings()
    missing = build_source_metadata(document, settings=settings)
    assert missing["field_status"]["authors"] == "missing"
    assert missing["fields"]["authors"] == []
    assert missing["completeness"]["score"] < 0.55

    invalid = build_source_metadata(document, supplied={"doi": "not-a-doi"}, settings=settings)
    assert invalid["field_status"]["doi"] == "invalid"
    assert invalid["fields"]["doi"] is None
    assert "doi" in invalid["completeness"]["invalid_fields"]


def test_provenance_never_invents_authors_or_year(tmp_path: Path) -> None:
    path = tmp_path / "plain.md"
    path.write_text("Some observations were made.", encoding="utf-8")
    document = read_document(path)
    provenance = build_provenance(document, [], [], get_settings())
    assert provenance["source"]["fields"]["authors"] == []
    assert provenance["source"]["fields"]["year"] is None
    assert provenance["generation"]["skill"] == "Claim2Nano"


def _claim_and_evidence(tmp_path: Path):
    path = tmp_path / "paper.md"
    path.write_text(
        "## Results\n\nTreatment A increased removal efficiency by 18% under the tested conditions.",
        encoding="utf-8",
    )
    document = read_document(path)
    settings = get_settings()
    claim = build_claim(
        {"text": "Treatment A increased removal efficiency by 18% under the tested conditions."},
        document,
        settings,
        0,
    )
    evidence, _ = align_claim(claim, document, settings)
    provenance = build_provenance(document, [claim], evidence, settings)
    return claim, evidence, provenance, settings


def test_trig_has_four_named_graphs_and_parses(tmp_path: Path) -> None:
    claim, evidence, provenance, settings = _claim_and_evidence(tmp_path)
    result = export_nanopublications([claim], evidence, provenance, settings, tmp_path / "nanopubs")
    assert result["generated_count"] == 1
    record = result["generated"][0]
    assert record["validation"]["status"] == "valid"
    assert record["validation"]["graph_count"] == 4
    assert record["validation"]["rdf_parse_ok"] is True
    trig = (tmp_path / "nanopubs" / record["file"]).read_text(encoding="utf-8")
    assert "np:hasAssertion" in trig and "np:hasProvenance" in trig and "np:hasPublicationInfo" in trig
    dataset = Dataset()
    dataset.parse(data=trig, format="trig")
    assert len([graph for graph in dataset.graphs() if len(graph)]) == 4


def test_invalid_trig_is_rejected() -> None:
    result = validate_trig("this is not RDF")
    assert result["status"] == "invalid"
    assert result["rdf_parse_ok"] is False


def test_unsupported_claim_is_not_exported(tmp_path: Path) -> None:
    path = tmp_path / "paper.md"
    path.write_text("## Results\n\nA completely unrelated observation about soil colour.", encoding="utf-8")
    document = read_document(path)
    settings = get_settings()
    claim = build_claim(
        {"text": "Treatment Z eliminated all mortality in every population."},
        document,
        settings,
        0,
    )
    evidence, _ = align_claim(claim, document, settings)
    claim["validation"] = {"status": "insufficient_evidence"}
    provenance = build_provenance(document, [claim], evidence, settings)
    result = export_nanopublications([claim], evidence, provenance, settings, tmp_path / "nanopubs")
    assert result["generated_count"] == 0
    assert result["skipped"][0]["reason"].startswith("no_direct_or_indirect")
