"""End-to-end Claim2Nano pipeline and structured output contract."""

from __future__ import annotations

import platform
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from .case_loader import CaseError, contract_paths, load_case
from .claim_decomposer import decompose_document
from .claim_normalizer import normalize_candidates
from .claim_validator import validate_claims
from .config import get_settings
from .deduplicator import detect_contradictions, detect_duplicates
from .document_reader import InputError, read_document
from .evidence_aligner import align_claim
from .nanopub_exporter import ExportError, export_nanopublications
from .provenance_builder import build_provenance
from .report_generator import render_report
from .util import (
    SCHEMA_VERSION,
    SKILL_VERSION,
    read_json,
    relative_path,
    sha256_bytes,
    sha256_text,
    utc_now,
    write_json,
)


def _software_versions() -> dict[str, Any]:
    versions: dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "claim2nano": SKILL_VERSION,
    }
    for module in ("rdflib", "yaml", "pymupdf", "pytest"):
        try:
            imported = __import__(module)
            versions[module] = getattr(imported, "__version__", "unknown")
        except Exception:
            versions[module] = None
    return versions


def _load_metadata(path: str | Path | None) -> dict[str, Any]:
    if not path:
        return {}
    payload = read_json(path)
    if not isinstance(payload, dict):
        raise ValueError("Metadata input must be a JSON object.")
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else payload
    return dict(metadata)


def _load_candidates(path: str | Path | None) -> tuple[list[dict[str, Any]], str | None]:
    if not path:
        return [], None
    payload = read_json(path)
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)], None
    if isinstance(payload, dict):
        claims = payload.get("claims") or payload.get("candidates") or []
        if not isinstance(claims, list):
            raise ValueError("Candidate JSON must contain a 'claims' array.")
        task = payload.get("task") if isinstance(payload.get("task"), str) else None
        return [item for item in claims if isinstance(item, dict)], task
    raise ValueError("Candidate JSON must be an object with 'claims' or a JSON array.")


def _doc_summary(document: dict[str, Any], provenance: dict[str, Any]) -> dict[str, Any]:
    source = provenance.get("source") or {}
    fields = source.get("fields") or {}
    return {
        "title": fields.get("title"),
        "authors": fields.get("authors") or [],
        "year": fields.get("year"),
        "venue": fields.get("venue"),
        "doi": fields.get("doi"),
        "pmid": fields.get("pmid"),
        "publisher": fields.get("publisher"),
        "version": fields.get("version"),
        "publication_date": fields.get("publication_date"),
        "url": fields.get("url"),
        "source_file": fields.get("source_file"),
        "source_sha256": fields.get("source_sha256"),
        "language": document.get("language"),
        "page_count": document.get("page_count"),
        "character_count": document.get("char_count"),
        "metadata_origin": source.get("metadata_origin"),
        "provenance_completeness": (source.get("completeness") or {}).get("score"),
        "field_status": source.get("field_status"),
        "invalid_metadata": source.get("invalid_values"),
    }


def _uncertainties(claims: list[dict[str, Any]], validation: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for claim in claims:
        for uncertainty in claim.get("uncertainty") or []:
            items.append(
                {
                    "claim_id": claim["claim_id"],
                    "type": "claim_uncertainty",
                    "value": uncertainty,
                    "reason": "Explicit hedging, statistical qualification or study-scope language.",
                }
            )
        for reason in claim.get("review_reasons") or []:
            items.append(
                {
                    "claim_id": claim["claim_id"],
                    "type": "review_required",
                    "value": reason,
                    "reason": "Automated validation requires human adjudication.",
                }
            )
    for issue in validation.get("issues") or []:
        if issue.get("code") in {
            "missing_authors",
            "missing_year",
            "missing_title",
            "invalid_metadata",
            "provenance_incomplete",
            "provenance_completeness_low",
            "provided_quote_not_found",
        }:
            items.append(
                {
                    "claim_id": (issue.get("claim_ids") or [None])[0],
                    "type": "provenance_or_locator_uncertainty",
                    "value": issue.get("code"),
                    "reason": issue.get("message"),
                }
            )
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in items:
        key = (str(item.get("claim_id")), str(item["type"]), str(item["value"]))
        if key not in seen:
            deduped.append(item)
            seen.add(key)
    return deduped


CONTRACT_SOURCES = {
    "result": "result.json",
    "claims": "claims.json",
    "evidence": "evidence.json",
    "provenance": "provenance.json",
    "validation": "validation_report.json",
    "validation_report": "validation_report.json",
    "report": "report.md",
    "report_md": "report.md",
    "review_queue": "review_queue.json",
    "manifest": "manifest.json",
    "nanopublications": "nanopublications",
}


def _apply_output_contract(output_dir: Path, contract: dict[str, Any]) -> dict[str, Any]:
    """Copy our typed artifacts to caller-declared paths and report coverage."""
    import shutil

    requested = contract_paths(contract)
    produced: list[dict[str, Any]] = []
    missing: list[str] = []
    for name, relative in requested.items():
        key = name.strip().lower().replace("-", "_")
        source_rel = CONTRACT_SOURCES.get(key)
        if not source_rel:
            missing.append(name)
            produced.append({"name": name, "path": relative, "status": "unsupported_contract_artifact"})
            continue
        source = output_dir / source_rel
        target = output_dir / relative
        if not source.exists():
            missing.append(name)
            produced.append({"name": name, "path": relative, "status": "source_not_generated"})
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if source.is_dir():
                if target.exists() and target.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                else:
                    shutil.copytree(source, target)
            else:
                if source.resolve() != target.resolve():
                    shutil.copyfile(source, target)
            produced.append({"name": name, "path": relative, "status": "produced", "source": source_rel})
        except Exception as exc:
            missing.append(name)
            produced.append({"name": name, "path": relative, "status": "copy_failed", "error": str(exc)})
    return {
        "status": "complete" if not missing else ("partial" if produced else "not_applicable"),
        "contract": contract,
        "requested_artifacts": requested,
        "artifacts": produced,
        "missing_or_unmapped": missing,
    }


def _inventory(output_dir: Path) -> list[dict[str, Any]]:
    inventory: list[dict[str, Any]] = []
    for path in sorted(output_dir.rglob("*")):
        if not path.is_file() or path.name == "manifest.json":
            continue
        data = path.read_bytes()
        inventory.append(
            {
                "path": relative_path(path, output_dir),
                "size_bytes": len(data),
                "sha256": sha256_bytes(data),
            }
        )
    return inventory


def _write_result(
    output_dir: Path,
    result: dict[str, Any],
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    provenance: dict[str, Any],
    validation: dict[str, Any],
    export: dict[str, Any],
    report: str,
    document: dict[str, Any],
    task: str | None,
    language: str,
    started_at: str,
    started_perf: float,
    input_path: str,
    metadata_path: str | None,
    candidates_path: str | None,
    options: dict[str, Any],
    stages: list[dict[str, Any]],
    failure: dict[str, Any] | None = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    finished_at = utc_now()
    elapsed = round(time.perf_counter() - started_perf, 3)
    result["processing"].update(
        {
            "started_at": started_at,
            "finished_at": finished_at,
            "duration_seconds": elapsed,
            "options": options,
            "stages": stages,
        }
    )
    if failure:
        result["error"] = failure
    result["task_status"] = result.get("task_status") or "partial"
    if options.get("case_id"):
        result["case_id"] = options["case_id"]
    output_contract = options.get("output_contract") or {}
    if output_contract:
        result["output_contract"] = output_contract
    result["uncertainties"] = _uncertainties(claims, validation)
    result["validation"] = {
        "status": validation.get("status"),
        "counts": validation.get("counts"),
        "issues": validation.get("issues"),
        "review_queue": validation.get("review_queue"),
        "provenance_completeness": validation.get("provenance_completeness"),
    }
    result["review_queue"] = validation.get("review_queue") or []
    result["nanopublications"] = [
        {
            "claim_id": item["claim_id"],
            "nanopub_id": item["nanopub_id"],
            "file": f"nanopublications/{item['file']}",
            "nanopub_uri": item["nanopub_uri"],
            "triple_count": item["triple_count"],
            "graph_count": item["graph_count"],
            "validation_status": item["validation"].get("status"),
            "sha256": item["sha256"],
        }
        for item in export.get("generated", [])
    ]
    result["nanopublication_summary"] = {
        "generated": export.get("generated_count", 0),
        "skipped": export.get("skipped_count", 0),
        "skipped_items": export.get("skipped", []),
        "serialization": "TriG",
        "validation_summary": export.get("validation_summary", {}),
    }
    write_json(output_dir / "result.json", result)
    write_json(
        output_dir / "claims.json",
        {"schema_version": SCHEMA_VERSION, "document_id": result.get("input_id"), "claims": claims},
    )
    write_json(
        output_dir / "evidence.json",
        {"schema_version": SCHEMA_VERSION, "document_id": result.get("input_id"), "evidence": evidence},
    )
    write_json(output_dir / "provenance.json", provenance)
    write_json(output_dir / "review_queue.json", {"schema_version": SCHEMA_VERSION, "review_queue": validation.get("review_queue") or []})
    write_json(
        output_dir / "validation_report.json",
        {
            "schema_version": SCHEMA_VERSION,
            "document_id": result.get("input_id"),
            "task_status": result["task_status"],
            "validation": validation,
            "nanopublication_export": {
                "generated": export.get("generated_count", 0),
                "skipped": export.get("skipped_count", 0),
                "validation_summary": export.get("validation_summary", {}),
                "files": export.get("generated", []),
                "skipped_items": export.get("skipped", []),
            },
            "rdf_checks": {
                "rdflib_available": _software_versions().get("rdflib") is not None,
                "all_generated_serializations_valid": all(
                    item["validation"].get("status") == "valid" for item in export.get("generated", [])
                )
                if export.get("generated")
                else False,
            },
            "failure": failure,
        },
    )
    # Report first with an inventory of everything except report/manifest, then
    # refresh the file listing after we know the actual nanopublication names.
    expected_inventory = [
        "result.json",
        "claims.json",
        "evidence.json",
        "provenance.json",
        "validation_report.json",
        "review_queue.json",
        "report.md",
        "manifest.json",
    ] + [f"nanopublications/{item['file']}" for item in export.get("generated", [])]
    report_language = language if language in {"en", "zh"} else ("zh" if str(language).lower().startswith("zh") else "en")
    rendered = render_report(
        document,
        claims,
        evidence,
        provenance,
        validation,
        export,
        result["task_status"],
        output_files=expected_inventory,
        language=report_language,
        task=task,
    )
    if report:
        rendered = report
    (output_dir / "report.md").write_text(rendered, encoding="utf-8", newline="\n")

    if output_contract:
        compliance = _apply_output_contract(output_dir, output_contract)
        result["contract_compliance"] = compliance
        # result.json now carries the contract record; refresh it and any copy
        # the caller declared.
        write_json(output_dir / "result.json", result)
        for name, relative in (compliance.get("requested_artifacts") or {}).items():
            if name.strip().lower().replace("-", "_") == "result":
                target = output_dir / relative
                if target.resolve() != (output_dir / "result.json").resolve():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((output_dir / "result.json").read_bytes())

    inventory = _inventory(output_dir)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "skill_version": SKILL_VERSION,
        "document_id": result.get("input_id"),
        "input": {
            "path": input_path,
            "sha256": document.get("source_sha256"),
            "metadata_path": metadata_path,
            "metadata_sha256": sha256_bytes(Path(metadata_path).read_bytes()) if metadata_path and Path(metadata_path).exists() else None,
            "candidates_path": candidates_path,
            "candidates_sha256": sha256_bytes(Path(candidates_path).read_bytes()) if candidates_path and Path(candidates_path).exists() else None,
        },
        "processing": {
            "started_at": result["processing"].get("started_at"),
            "finished_at": finished_at,
            "duration_seconds": elapsed,
            "options": options,
            "stages": stages,
            "software_versions": _software_versions(),
        },
        "execution_status": result["task_status"],
        "case_id": result.get("case_id"),
        "output_contract": output_contract or None,
        "contract_compliance": result.get("contract_compliance"),
        "counts": {
            "claims": len(claims),
            "evidence": len(evidence),
            "nanopublications": export.get("generated_count", 0),
        },
        "output_inventory": inventory,
        "manifest_self": "excluded_from_inventory_to_avoid_recursive_self_hash",
        "failure": failure,
    }
    manifest_path = output_dir / "manifest.json"
    write_json(manifest_path, manifest)
    return manifest_path


def run_pipeline(
    input_path: str | Path,
    output_dir: str | Path,
    metadata_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    task: str | None = None,
    language: str = "en",
    max_claims: int = 60,
    alignment_mode: str = "minimum_sufficient",
    case_id: str | None = None,
    case_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run the complete pipeline and return the in-memory result."""
    started_at = utc_now()
    started_perf = time.perf_counter()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    stages: list[dict[str, Any]] = []
    metadata: dict[str, Any] = {}
    case_info: dict[str, Any] | None = None
    # Auto-detect a platform case.json supplied through --input.
    if case_path is None and str(input_path).lower().endswith(".json"):
        try:
            raw_case = read_json(input_path)
            if isinstance(raw_case, dict) and (
                "case_id" in raw_case or "output_contract" in raw_case or "paper" in raw_case
            ):
                case_path = input_path
        except Exception:
            case_path = None
    if case_path:
        try:
            case_info = load_case(case_path)
            case_id = case_id or case_info.get("case_id")
            task = task or case_info.get("task")
            if case_info.get("metadata"):
                metadata = {**case_info["metadata"], **(metadata or {})}
        except CaseError as exc:
            case_info = {"error": str(exc), "output_contract": {}, "limitations": [str(exc)]}
    options = {
        "language": language,
        "max_claims": max_claims,
        "alignment_mode": alignment_mode,
        "source_metadata_supplied": bool(metadata_path or (case_info and case_info.get("metadata"))),
        "candidate_claims_supplied": bool(candidates_path),
        "case_id": case_id,
        "case_path": str(case_path) if case_path else None,
        "output_contract": (case_info or {}).get("output_contract") or {},
    }
    try:
        metadata = _load_metadata(metadata_path)
        if case_info and case_info.get("metadata"):
            metadata = {**case_info["metadata"], **metadata}
        candidates, candidate_task = _load_candidates(candidates_path)
        task = task or candidate_task
    except Exception as exc:
        empty_validation = {
            "schema_version": SCHEMA_VERSION,
            "status": "invalid",
            "issues": [
                {
                    "code": "invalid_auxiliary_input",
                    "severity": "error",
                    "message": str(exc),
                    "claim_ids": [],
                    "evidence_ids": [],
                    "action": "Fix the metadata/candidate JSON and rerun.",
                }
            ],
            "counts": {},
            "review_queue": [],
        }
        result = _base_result(str(input_path), "refused", {}, [], [], {}, empty_validation)
        result["error"] = {"type": "invalid_auxiliary_input", "message": str(exc)}
        _write_result(
            output_dir,
            result,
            [],
            [],
            {},
            empty_validation,
            {"generated": [], "skipped": [], "generated_count": 0, "skipped_count": 0, "validation_summary": {}},
            "",
            {},
            task,
            language,
            started_at,
            started_perf,
            str(input_path),
            str(metadata_path) if metadata_path else None,
            str(candidates_path) if candidates_path else None,
            options,
            stages,
            result["error"],
        )
        return result

    try:
        if case_info and case_info.get("material_path"):
            document = read_document(case_info["material_path"], metadata=metadata, task=task)
            document["source_path"] = case_info.get("case_path")
            document["case_material_path"] = case_info["material_path"]
        elif case_info and case_info.get("embedded_text"):
            document = read_document(
                input_path,
                metadata=metadata,
                task=task,
                text_override=case_info["embedded_text"],
                source_bytes=Path(input_path).read_bytes(),
                source_name=Path(input_path).name,
            )
        elif case_info:
            raise InputError(
                "case.json contains no readable embedded text and no resolvable material file; "
                "content was not invented."
            )
        else:
            document = read_document(input_path, metadata=metadata, task=task)
        if case_info and case_info.get("limitations"):
            document.setdefault("limitations", []).extend(case_info["limitations"])
        stages.append({"name": "input_reading", "status": "success", "detail": document["source_type"]})
    except InputError as exc:
        validation = {
            "schema_version": SCHEMA_VERSION,
            "status": "invalid",
            "issues": [
                {
                    "code": "input_refused",
                    "severity": "error",
                    "message": str(exc),
                    "claim_ids": [],
                    "evidence_ids": [],
                    "action": "Provide a supported readable source or a DOI with an available retrieval path.",
                }
            ],
            "counts": {"claims_total": 0, "errors": 1, "warnings": 0, "review_queue": 0},
            "review_queue": [],
        }
        result = _base_result(str(input_path), "refused", {}, [], [], {}, validation)
        result["error"] = {"type": "input_refused", "message": str(exc)}
        _write_result(
            output_dir,
            result,
            [],
            [],
            {},
            validation,
            {"generated": [], "skipped": [], "generated_count": 0, "skipped_count": 0, "validation_summary": {}},
            "",
            {},
            task,
            language,
            started_at,
            started_perf,
            str(input_path),
            str(metadata_path) if metadata_path else None,
            str(candidates_path) if candidates_path else None,
            options,
            stages,
            result["error"],
        )
        return result

    # Merge explicit metadata with precedence over inferred values, preserving
    # field origin labels for provenance.
    if metadata:
        document["metadata_input"].update(metadata)
        for key, value in metadata.items():
            if not str(key).startswith("_") and value not in (None, "", []):
                document["metadata_origins"][key] = "user_supplied"
        for key, origin in (metadata.get("_origins") or {}).items():
            document["metadata_origins"][key] = origin

    if document.get("doi_only") or not document.get("text", "").strip():
        validation = {
            "schema_version": SCHEMA_VERSION,
            "status": "unable_to_determine",
            "issues": [
                {
                    "code": "source_content_unavailable",
                    "severity": "error",
                    "message": "; ".join(document.get("limitations") or ["No readable source text was available."]),
                    "claim_ids": [],
                    "evidence_ids": [],
                    "action": "Retrieve the full text or supply the document text; do not invent claims from the identifier.",
                }
            ],
            "counts": {"claims_total": 0, "errors": 1, "warnings": 0, "review_queue": 0},
            "review_queue": [],
        }
        provenance = build_provenance(document, [], [], settings)
        result = _base_result(document["document_id"], "unable_to_determine", _doc_summary(document, provenance), [], [], provenance, validation)
        _write_result(
            output_dir,
            result,
            [],
            [],
            provenance,
            validation,
            {"generated": [], "skipped": [], "generated_count": 0, "skipped_count": 0, "validation_summary": {}},
            "",
            document,
            task,
            language,
            started_at,
            started_perf,
            str(input_path),
            str(metadata_path) if metadata_path else None,
            str(candidates_path) if candidates_path else None,
            options,
            stages + [{"name": "claim_generation", "status": "skipped", "detail": "no readable source content"}],
        )
        return result

    if not candidates:
        candidates = decompose_document(document, settings, task=task, max_claims=max_claims)
        extraction_method = "heuristic_decomposer"
        stages.append({"name": "claim_generation", "status": "success", "detail": f"heuristic candidates: {len(candidates)}"})
    else:
        extraction_method = "agent_candidate"
        stages.append({"name": "claim_generation", "status": "success", "detail": f"agent candidates: {len(candidates)}"})

    claims = normalize_candidates(
        candidates,
        document,
        settings,
        extraction_method=extraction_method,
        max_claims=max_claims,
    )
    if not claims:
        validation = {
            "schema_version": SCHEMA_VERSION,
            "status": "unable_to_determine",
            "issues": [
                {
                    "code": "no_claims_extracted",
                    "severity": "error",
                    "message": "No atomic claim candidates met the minimum structure requirements.",
                    "claim_ids": [],
                    "evidence_ids": [],
                    "action": "Review the input language/content or supply candidate claims with explicit fields.",
                }
            ],
            "counts": {"claims_total": 0, "errors": 1, "warnings": 0, "review_queue": 0},
            "review_queue": [],
        }
        provenance = build_provenance(document, [], [], settings)
        result = _base_result(document["document_id"], "unable_to_determine", _doc_summary(document, provenance), [], [], provenance, validation)
        _write_result(
            output_dir, result, [], [], provenance, validation,
            {"generated": [], "skipped": [], "generated_count": 0, "skipped_count": 0, "validation_summary": {}},
            "", document, task, language, started_at, started_perf, str(input_path),
            str(metadata_path) if metadata_path else None, str(candidates_path) if candidates_path else None,
            options, stages + [{"name": "normalization", "status": "failed", "detail": "no claims"}],
        )
        return result

    evidence: list[dict[str, Any]] = []
    alignment_traces: list[dict[str, Any]] = []
    for claim in claims:
        claim_evidence, trace = align_claim(claim, document, settings, alignment_mode=alignment_mode)
        evidence.extend(claim_evidence)
        alignment_traces.append({"claim_id": claim["claim_id"], **trace})
    stages.append(
        {
            "name": "evidence_alignment",
            "status": "success",
            "detail": f"{len(evidence)} evidence spans for {len(claims)} claims",
        }
    )

    claims, dedup_issues = detect_duplicates(claims, settings)
    claims, contradiction_issues = detect_contradictions(claims, evidence, settings)
    stages.append(
        {
            "name": "deduplication_and_conflicts",
            "status": "success",
            "detail": f"{len(dedup_issues)} duplicate warnings, {len(contradiction_issues)} conflict issues",
        }
    )

    provenance = build_provenance(document, claims, evidence, settings)
    validation = validate_claims(
        document,
        claims,
        evidence,
        provenance,
        settings,
        additional_issues=dedup_issues + contradiction_issues,
    )
    validation["alignment_traces"] = alignment_traces
    stages.append({"name": "validation", "status": "success", "detail": validation["status"]})

    # Remove internal request fields from the public claim representation.
    public_claims: list[dict[str, Any]] = []
    for claim in claims:
        public_claim = {key: value for key, value in claim.items() if not key.startswith("_")}
        public_claims.append(public_claim)
    claims = public_claims

    export: dict[str, Any]
    export_failure: dict[str, Any] | None = None
    try:
        nanopub_dir = output_dir / "nanopublications"
        nanopub_dir.mkdir(parents=True, exist_ok=True)
        for stale in nanopub_dir.glob("nanopub_*.trig"):
            stale.unlink()
        export = export_nanopublications(
            claims,
            evidence,
            provenance,
            settings,
            nanopub_dir,
            created_at=started_at,
        )
        stages.append(
            {
                "name": "nanopublication_export",
                "status": "success",
                "detail": f"{export['generated_count']} TriG files; RDF validation {export['validation_summary']}",
            }
        )
    except ExportError as exc:
        export_failure = {"type": "nanopublication_export_failed", "message": str(exc)}
        export = {"generated": [], "skipped": [], "generated_count": 0, "skipped_count": 0, "validation_summary": {}}
        stages.append({"name": "nanopublication_export", "status": "failed", "detail": str(exc)})
        validation["issues"].append(
            {
                "code": "nanopublication_export_failed",
                "severity": "error",
                "message": str(exc),
                "claim_ids": [],
                "evidence_ids": [],
                "action": "Install RDFLib and rerun; JSON claims remain available but are not RDF exports.",
            }
        )
        validation["status"] = "invalid"

    invalid_nanopubs = [item for item in export.get("generated", []) if item["validation"].get("status") != "valid"]
    if invalid_nanopubs:
        validation["issues"].append(
            {
                "code": "nanopublication_structure_invalid",
                "severity": "error",
                "message": f"{len(invalid_nanopubs)} generated TriG files failed structural validation.",
                "claim_ids": [item["claim_id"] for item in invalid_nanopubs],
                "evidence_ids": [],
                "action": "Inspect validation_report.json and repair the RDF graph construction.",
            }
        )
        validation["status"] = "invalid"

    if validation["status"] in {"invalid", "insufficient_evidence"}:
        task_status = "partial"
    elif validation.get("review_queue"):
        task_status = "partial"
    elif export["generated_count"] == 0:
        task_status = "partial"
    else:
        task_status = "success"
    if export_failure:
        task_status = "partial"

    result = _base_result(
        document["document_id"],
        task_status,
        _doc_summary(document, provenance),
        claims,
        evidence,
        provenance,
        validation,
    )
    result["document"]["source_type"] = document.get("source_type")
    result["document"]["text_layer_available"] = document.get("text_layer_available")
    result["document"]["input_limitations"] = document.get("limitations", [])
    result["alignment_traces"] = alignment_traces

    report_note = ""
    if export_failure:
        report_note = ""
    _write_result(
        output_dir,
        result,
        claims,
        evidence,
        provenance,
        validation,
        export,
        report_note,
        {**document, "char_count": document.get("char_count")},
        task,
        language,
        started_at,
        started_perf,
        str(input_path),
        str(metadata_path) if metadata_path else None,
        str(candidates_path) if candidates_path else None,
        options,
        stages,
        export_failure,
    )
    return result


def _base_result(
    input_id: str,
    task_status: str,
    document_summary: dict[str, Any],
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    provenance: dict[str, Any],
    validation: dict[str, Any],
) -> dict[str, Any]:
    empty_document = {
        "title": None,
        "authors": [],
        "year": None,
        "venue": None,
        "doi": None,
        "pmid": None,
        "publisher": None,
        "version": None,
        "publication_date": None,
        "url": None,
        "source_file": None,
        "source_sha256": None,
        "language": None,
        "page_count": None,
        "character_count": None,
        "metadata_origin": None,
        "provenance_completeness": None,
    }
    empty_document.update(document_summary or {})
    return {
        "schema_version": SCHEMA_VERSION,
        "input_id": input_id,
        "task_status": task_status,
        "document": empty_document,
        "claims": claims,
        "evidence": evidence,
        "nanopublications": [],
        "validation": validation,
        "uncertainties": [],
        "review_queue": validation.get("review_queue", []),
        "error": None,
        "provenance": {
            "source_uri": provenance.get("source_uri") if provenance else None,
            "completeness": ((provenance.get("source") or {}).get("completeness") if provenance else None),
            "generation": (provenance.get("generation") if provenance else None),
        },
        "processing": {
            "skill_version": SKILL_VERSION,
            "schema_version": SCHEMA_VERSION,
            "started_at": utc_now(),
            "finished_at": None,
            "duration_seconds": None,
            "software_versions": _software_versions(),
        },
    }
