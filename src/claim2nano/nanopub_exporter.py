"""Standards-aware Nanopublication export to TriG with structural validation.

Each file contains the four named graphs used by the Nanopublication schema:
Head, assertion, provenance and publication information. This is an RDF
serialization, not JSON relabelled as RDF. If RDFLib is unavailable, the export
fails explicitly instead of emitting an invalid substitute.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .config import NANOPUB_NAMESPACE, VOCAB_NAMESPACE, Settings
from .util import SCHEMA_VERSION, SKILL_VERSION, sha256_text, stable_id, utc_now

NP_NS = "http://www.nanopub.org/nschema#"
NPX_NS = "http://purl.org/nanopub/x/"
PROV_NS = "http://www.w3.org/ns/prov#"
DCT_NS = "http://purl.org/dc/terms/"
RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS_NS = "http://www.w3.org/2000/01/rdf-schema#"
XSD_NS = "http://www.w3.org/2001/XMLSchema#"
PROJECT_URI = "https://github.com/2602761453-bit/claim2nano"


class ExportError(RuntimeError):
    """Raised when a valid RDF export cannot be produced."""


def _rdflib():
    try:
        import rdflib
        from rdflib import Dataset, Graph, Literal, Namespace, URIRef
        from rdflib.namespace import DCTERMS, PROV, RDF, RDFS, XSD
    except ImportError as exc:
        raise ExportError("Nanopublication export requires RDFLib. Install it with 'pip install rdflib'.") from exc
    return rdflib, Dataset, Literal, Namespace, URIRef, DCTERMS, PROV, RDF, RDFS, XSD


def _slug(value: str, limit: int = 48) -> str:
    slug = re.sub(r"[^A-Za-z0-9._~-]+", "-", value or "").strip("-")
    return (slug or hashlib.sha1((value or "").encode("utf-8")).hexdigest()[:10])[:limit]


def _lang_tag(language: str | None) -> str | None:
    return language if language in {"en", "zh", "zh-Hans", "zh-Hant"} else None


def _lit(Literal, value: Any, datatype=None, lang: str | None = None):
    if value is None:
        return None
    if lang:
        return Literal(str(value), lang=lang)
    if datatype is not None:
        return Literal(value, datatype=datatype)
    return Literal(str(value))


def _source_uri(source: dict[str, Any]) -> str:
    fields = source.get("fields") or {}
    if fields.get("doi"):
        return "https://doi.org/" + str(fields["doi"])
    if fields.get("source_sha256"):
        return "urn:sha256:" + str(fields["source_sha256"])
    if fields.get("url"):
        return str(fields["url"])
    return f"urn:claim2nano:document:{source.get('document_id')}"


def _entity_uri(c2n, value: str):
    digest = hashlib.sha1((value or "").strip().lower().encode("utf-8")).hexdigest()[:16]
    return c2n[f"entity-{digest}"]


def build_nanopublication(
    claim: dict[str, Any],
    evidence: list[dict[str, Any]],
    provenance: dict[str, Any],
    settings: Settings,
    created_at: str | None = None,
) -> tuple[str, dict[str, Any], str]:
    """Build one TriG document and its structural validation record."""
    rdflib, Dataset, Literal, Namespace, URIRef, DCTERMS, PROV, RDF, RDFS, XSD = _rdflib()
    created_at = created_at or utc_now()
    c2n = Namespace(VOCAB_NAMESPACE)
    np = Namespace(NP_NS)
    npx = Namespace(NPX_NS)
    prov = Namespace(PROV_NS)
    dct = Namespace(DCT_NS)
    xsd = Namespace(XSD_NS)

    doc_id = provenance.get("document_id") or "document"
    nanopub_id = stable_id("np", f"{doc_id}|{claim['claim_id']}", 12)
    base = f"{NANOPUB_NAMESPACE}{quote(_slug(doc_id))}/{quote(_slug(claim['claim_id']))}/"
    this_uri = URIRef(base.rstrip("/"))
    sub = base + "#"
    head_graph_uri = URIRef(sub + "Head")
    assertion_graph_uri = URIRef(sub + "assertion")
    provenance_graph_uri = URIRef(sub + "provenance")
    pubinfo_graph_uri = URIRef(sub + "pubinfo")
    assertion_node = URIRef(sub + "assertion")
    activity_node = URIRef(sub + "activity")
    software_node = URIRef(PROJECT_URI)
    source_uri = URIRef(_source_uri(provenance.get("source") or {}))
    source = provenance.get("source") or {}
    fields = source.get("fields") or {}

    dataset = Dataset()
    for prefix, namespace in (
        ("np", np),
        ("npx", npx),
        ("prov", prov),
        ("dct", dct),
        ("rdf", RDF),
        ("rdfs", RDFS),
        ("xsd", xsd),
        ("c2n", c2n),
    ):
        dataset.bind(prefix, namespace)

    head = dataset.graph(head_graph_uri)
    head.add((this_uri, RDF.type, np.Nanopublication))
    head.add((this_uri, np.hasAssertion, assertion_graph_uri))
    head.add((this_uri, np.hasProvenance, provenance_graph_uri))
    head.add((this_uri, np.hasPublicationInfo, pubinfo_graph_uri))

    assertion = dataset.graph(assertion_graph_uri)
    lang = _lang_tag(claim.get("original_language"))
    subject_uri = _entity_uri(c2n, claim.get("subject") or "not_reported")
    object_value = claim.get("object") or "not_reported"
    object_uri = _entity_uri(c2n, object_value)
    assertion.add((assertion_node, RDF.type, c2n.ScientificClaim))
    assertion.add((assertion_node, RDF.subject, subject_uri))
    assertion.add((assertion_node, RDF.predicate, c2n[claim.get("predicate_id") or "unclassified_relationship"]))
    assertion.add((assertion_node, RDF.object, object_uri))
    assertion.add((assertion_node, c2n.claimText, _lit(Literal, claim.get("text"), lang=lang)))
    assertion.add((assertion_node, c2n.claimType, c2n[claim.get("claim_type") or "experimental_observation"]))
    assertion.add((assertion_node, c2n.claimId, Literal(claim["claim_id"])))
    assertion.add((subject_uri, RDFS.label, Literal(claim.get("subject") or "not reported")))
    assertion.add((object_uri, RDFS.label, Literal(object_value)))
    assertion.add((assertion_node, c2n.atomicityScore, Literal(float(claim.get("atomicity", {}).get("score", 0)), datatype=xsd.decimal)))
    assertion.add((assertion_node, c2n.polarity, Literal(claim.get("polarity") or "positive")))
    assertion.add((assertion_node, c2n.modality, Literal(claim.get("modality") or "reported")))
    for condition in claim.get("conditions") or []:
        assertion.add((assertion_node, c2n.condition, Literal(condition)))
    if claim.get("population"):
        assertion.add((assertion_node, c2n.population, Literal(claim["population"])))
    if claim.get("direction"):
        assertion.add((assertion_node, c2n.direction, Literal(claim["direction"])))
    if claim.get("measurement"):
        assertion.add((assertion_node, c2n.measurement, Literal(claim["measurement"])))
    if claim.get("value") is not None:
        assertion.add((assertion_node, c2n.value, Literal(claim["value"], datatype=xsd.decimal)))
    if claim.get("unit"):
        assertion.add((assertion_node, c2n.unit, Literal(claim["unit"])))
    assertion.add((assertion_node, c2n.claimValidationStatus, Literal(claim.get("validation", {}).get("status", "unknown"))))
    assertion.add((assertion_node, c2n.confidence, Literal(float(claim.get("confidence", {}).get("overall") or 0), datatype=xsd.decimal)))
    assertion.add((assertion_node, c2n.confidenceInterpretation, Literal("heuristic_quality_score_not_calibrated_probability")))

    for item in evidence:
        evidence_node = URIRef(sub + "evidence-" + quote(item["evidence_id"]))
        assertion.add((assertion_node, c2n.supportedBy, evidence_node))
        assertion.add((evidence_node, RDF.type, c2n.EvidencePassage))
        assertion.add((evidence_node, c2n.evidenceText, _lit(Literal, item.get("text"), lang=lang)))
        assertion.add((evidence_node, c2n.evidenceRelationship, c2n[item.get("relationship") or "insufficient"]))
        assertion.add((evidence_node, c2n.evidenceId, Literal(item["evidence_id"])))
        assertion.add((evidence_node, c2n.quoteSha256, Literal(item.get("quote_sha256") or "")))
        assertion.add((evidence_node, c2n.locatorVerified, Literal(bool(item.get("locator_verified")), datatype=xsd.boolean)))
        if item.get("page") is not None:
            assertion.add((evidence_node, c2n.page, Literal(int(item["page"]), datatype=xsd.integer)))
        if item.get("section"):
            assertion.add((evidence_node, c2n.section, Literal(item["section"])))
        if item.get("paragraph_id"):
            assertion.add((evidence_node, c2n.paragraphId, Literal(item["paragraph_id"])))
        if item.get("char_start") is not None:
            assertion.add((evidence_node, c2n.charStart, Literal(int(item["char_start"]), datatype=xsd.integer)))
            assertion.add((evidence_node, c2n.charEnd, Literal(int(item["char_end"]), datatype=xsd.integer)))
        if item.get("bbox"):
            assertion.add((evidence_node, c2n.boundingBox, Literal(json.dumps(item["bbox"]))))
        if item.get("figure_table"):
            assertion.add((evidence_node, c2n.figureOrTable, Literal(item["figure_table"])))
        assertion.add((evidence_node, c2n.evidenceType, Literal(item.get("evidence_type") or "text")))
        assertion.add((evidence_node, c2n.extractionMethod, Literal(item.get("extraction_method") or "unknown")))
        assertion.add((evidence_node, c2n.evidenceConfidence, Literal(float(item.get("confidence") or 0), datatype=xsd.decimal)))

    provenance_graph = dataset.graph(provenance_graph_uri)
    provenance_graph.add((assertion_node, RDF.type, c2n.Assertion))
    provenance_graph.add((assertion_node, PROV.wasGeneratedBy, activity_node))
    provenance_graph.add((assertion_node, PROV.wasDerivedFrom, source_uri))
    provenance_graph.add((activity_node, RDF.type, PROV.Activity))
    provenance_graph.add((activity_node, PROV.used, source_uri))
    provenance_graph.add((activity_node, PROV.endedAtTime, Literal(created_at, datatype=xsd.dateTime)))
    provenance_graph.add((activity_node, PROV.wasAssociatedWith, software_node))
    provenance_graph.add((source_uri, RDF.type, c2n.ScientificDocument))
    if fields.get("title"):
        provenance_graph.add((source_uri, dct.title, Literal(fields["title"])))
    for author in fields.get("authors") or []:
        provenance_graph.add((source_uri, dct.creator, Literal(author)))
    if fields.get("year"):
        provenance_graph.add((source_uri, dct.issued, Literal(str(fields["year"]), datatype=xsd.gYear)))
    if fields.get("doi"):
        provenance_graph.add((source_uri, dct.identifier, Literal("doi:" + str(fields["doi"]))))
    elif fields.get("pmid"):
        provenance_graph.add((source_uri, dct.identifier, Literal("pmid:" + str(fields["pmid"]))))
    if fields.get("venue"):
        provenance_graph.add((source_uri, dct.isPartOf, Literal(fields["venue"])))
    if fields.get("publisher"):
        provenance_graph.add((source_uri, dct.publisher, Literal(fields["publisher"])))
    if fields.get("url"):
        provenance_graph.add((source_uri, c2n.documentUrl, Literal(fields["url"])))
    if fields.get("source_sha256"):
        provenance_graph.add((source_uri, c2n.sourceSha256, Literal(fields["source_sha256"])))
    if fields.get("retrieval_timestamp"):
        provenance_graph.add((source_uri, c2n.retrievalTimestamp, Literal(fields["retrieval_timestamp"])))
    for item in evidence:
        evidence_node = URIRef(sub + "evidence-" + quote(item["evidence_id"]))
        provenance_graph.add((evidence_node, PROV.wasDerivedFrom, source_uri))
        provenance_graph.add((evidence_node, c2n.quoteSha256, Literal(item.get("quote_sha256") or "")))
        if item.get("char_start") is not None:
            provenance_graph.add((evidence_node, c2n.charStart, Literal(int(item["char_start"]), datatype=xsd.integer)))
            provenance_graph.add((evidence_node, c2n.charEnd, Literal(int(item["char_end"]), datatype=xsd.integer)))

    pubinfo = dataset.graph(pubinfo_graph_uri)
    pubinfo.add((this_uri, RDF.type, np.Nanopublication))
    pubinfo.add((this_uri, dct.created, Literal(created_at, datatype=xsd.dateTime)))
    pubinfo.add((this_uri, dct.creator, software_node))
    pubinfo.add((this_uri, npx.hasNanopubType, c2n.ScientificClaim))
    pubinfo.add((this_uri, c2n.skillVersion, Literal(SKILL_VERSION)))
    pubinfo.add((this_uri, c2n.serialization, Literal("TriG")))
    pubinfo.add((this_uri, c2n.validatedStatus, Literal(claim.get("validation", {}).get("status", "unknown"))))
    pubinfo.add((this_uri, c2n.reviewStatus, Literal("needs_human_review" if claim.get("review_required") else "not_flagged")))
    pubinfo.add((this_uri, c2n.licenseStatus, Literal("not_reported")))
    pubinfo.add((this_uri, c2n.sourceDocument, source_uri))

    try:
        trig = dataset.serialize(format="trig")
    except Exception as exc:  # pragma: no cover - rdflib dependent
        raise ExportError(f"RDFLib could not serialize TriG: {exc}") from exc
    validation = validate_trig(trig, expected_graphs=4)
    validation["nanopub_uri"] = str(this_uri)
    validation["assertion_uri"] = str(assertion_graph_uri)
    validation["provenance_uri"] = str(provenance_graph_uri)
    validation["pubinfo_uri"] = str(pubinfo_graph_uri)
    return trig, validation, nanopub_id


def validate_trig(trig: str, expected_graphs: int | None = None) -> dict[str, Any]:
    rdflib, Dataset, Literal, Namespace, URIRef, DCTERMS, PROV, RDF, RDFS, XSD = _rdflib()
    errors: list[str] = []
    dataset = Dataset()
    try:
        dataset.parse(data=trig, format="trig")
    except Exception as exc:
        return {
            "status": "invalid",
            "rdf_parse_ok": False,
            "errors": [f"TriG parse failed: {exc}"],
            "graph_count": 0,
            "triple_count": 0,
        }
    graph_ids = [str(graph.identifier) for graph in dataset.graphs() if len(graph)]
    triple_count = sum(len(graph) for graph in dataset.graphs())
    if expected_graphs is not None and len(graph_ids) != expected_graphs:
        errors.append(f"Expected {expected_graphs} named graphs with triples, found {len(graph_ids)}.")
    required_suffixes = ("#Head", "#assertion", "#provenance", "#pubinfo")
    for suffix in required_suffixes:
        if not any(graph_id.endswith(suffix) for graph_id in graph_ids):
            errors.append(f"Missing required named graph ending with {suffix}.")
    np = Namespace(NP_NS)
    head_ok = False
    assertion_ok = False
    provenance_ok = False
    pubinfo_ok = False
    for graph in dataset.graphs():
        identifier = str(graph.identifier)
        if identifier.endswith("#Head"):
            head_ok = any(
                any(graph.objects(subject, np.hasAssertion))
                and any(graph.objects(subject, np.hasProvenance))
                and any(graph.objects(subject, np.hasPublicationInfo))
                for subject in set(graph.subjects(RDF.type, np.Nanopublication))
            )
        if identifier.endswith("#assertion"):
            assertion_ok = any(graph.subjects(RDF.subject, None)) and any(graph.subjects(RDF.predicate, None))
        if identifier.endswith("#provenance"):
            provenance_ok = any(graph.subjects(PROV.wasDerivedFrom, None)) or any(
                graph.subjects(PROV.wasGeneratedBy, None)
            )
        if identifier.endswith("#pubinfo"):
            pubinfo_ok = any(graph.subjects(DCTERMS.created, None)) and any(
                graph.subjects(DCTERMS.creator, None)
            )
    for ok, label in (
        (head_ok, "Head graph is missing nanopublication links."),
        (assertion_ok, "Assertion graph is missing reified subject/predicate."),
        (provenance_ok, "Provenance graph is missing wasDerivedFrom/wasGeneratedBy."),
        (pubinfo_ok, "Publication information is missing created/creator."),
    ):
        if not ok:
            errors.append(label)
    if triple_count < 10:
        errors.append("TriG contains implausibly few triples for a nanopublication.")
    return {
        "status": "valid" if not errors else "invalid",
        "rdf_parse_ok": True,
        "errors": errors,
        "graph_count": len(graph_ids),
        "triple_count": triple_count,
        "graphs": sorted(graph_ids),
        "required_graphs_present": not any("Missing required named graph" in error for error in errors),
        "structure_checks": {
            "head_links": head_ok,
            "assertion_reification": assertion_ok,
            "provenance_chain": provenance_ok,
            "publication_info": pubinfo_ok,
        },
    }


def export_nanopublications(
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    provenance: dict[str, Any],
    settings: Settings,
    output_dir: str | Path,
    created_at: str | None = None,
) -> dict[str, Any]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    by_claim: dict[str, list[dict[str, Any]]] = {}
    for item in evidence:
        for claim_id in item.get("claim_ids") or []:
            by_claim.setdefault(claim_id, []).append(item)
    generated: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for claim in claims:
        relationships = {item["relationship"] for item in by_claim.get(claim["claim_id"], [])}
        if claim.get("duplicate", {}).get("status") == "exact_duplicate":
            skipped.append({"claim_id": claim["claim_id"], "reason": "exact_duplicate"})
            continue
        if not relationships & {"direct_support", "indirect_support"}:
            skipped.append({"claim_id": claim["claim_id"], "reason": "no_direct_or_indirect_evidence"})
            continue
        if claim["validation"]["status"] in {"invalid", "insufficient_evidence"}:
            skipped.append({"claim_id": claim["claim_id"], "reason": "validation_status_" + claim["validation"]["status"]})
            continue
        trig, validation, nanopub_id = build_nanopublication(
            claim,
            by_claim.get(claim["claim_id"], []),
            provenance,
            settings,
            created_at=created_at,
        )
        filename = "nanopub_" + claim["claim_id"].split("-")[-1][:8] + ".trig"
        path = output_dir / filename
        path.write_text(trig, encoding="utf-8", newline="\n")
        record = {
            "claim_id": claim["claim_id"],
            "nanopub_id": nanopub_id,
            "file": filename,
            "nanopub_uri": validation.get("nanopub_uri"),
            "triple_count": validation.get("triple_count"),
            "graph_count": validation.get("graph_count"),
            "validation": validation,
            "sha256": hashlib.sha256(trig.encode("utf-8")).hexdigest(),
        }
        generated.append(record)
        claim["nanopublication_uri"] = validation.get("nanopub_uri")
        claim["nanopublication_file"] = filename
    return {
        "generated": generated,
        "skipped": skipped,
        "generated_count": len(generated),
        "skipped_count": len(skipped),
        "serialization": "TriG",
        "validation_summary": {
            "valid": sum(1 for item in generated if item["validation"]["status"] == "valid"),
            "invalid": sum(1 for item in generated if item["validation"]["status"] != "valid"),
        },
    }
