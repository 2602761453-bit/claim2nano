#!/usr/bin/env python3
"""Reproducible local benchmark for Claim2Nano.

This benchmark is a development instrument, not the official competition
evaluator. It compares:
  1. paragraph_baseline: a general-agent-style whole-paragraph claim/evidence output;
  2. claim2nano_heuristic: the Skill's standalone decomposition/alignment pipeline;
  3. claim2nano_oracle_text_upper_bound: diagnostic only, where atomic claim texts
     are supplied but structure and evidence are not.

The official three fixed cases and the official whiteboard are unavailable, so
they are reported as not_evaluated. Human correction time was not measured and is
also reported as not_evaluated rather than estimated.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from claim2nano.claim_decomposer import paragraph_baseline  # noqa: E402
from claim2nano.document_reader import read_document  # noqa: E402
from claim2nano.pipeline import run_pipeline  # noqa: E402
from claim2nano.util import find_ci, find_normalized_span, sequence_ratio, token_recall  # noqa: E402

MODES = ["paragraph_baseline", "claim2nano_heuristic", "claim2nano_oracle_text_upper_bound"]


def _write_source(source: dict[str, Any], directory: Path) -> tuple[Path, Path]:
    path = directory / f"{source['source_id']}.md"
    path.write_text(source["text"], encoding="utf-8", newline="\n")
    metadata = {
        key: source.get(key)
        for key in ("title", "authors", "year", "venue", "doi", "url", "publisher", "version")
        if source.get(key) not in (None, "", [])
    }
    metadata["source_file"] = path.name
    metadata["_origins"] = {key: "user_supplied" for key in metadata if key != "_origins"}
    meta_path = directory / f"{source['source_id']}.metadata.json"
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return path, meta_path


def _span_for_quote(text: str, quote: str) -> tuple[int, int] | None:
    span = find_ci(text, quote)
    if span is None:
        span = find_normalized_span(text, quote)
    return span


def _claim_match_score(gold: dict[str, Any], predicted: dict[str, Any]) -> float:
    gold_text = gold["claim_text"]
    pred_text = predicted.get("text") or ""
    lexical = sequence_ratio(gold_text, pred_text)
    recall = token_recall(gold_text, pred_text)
    precision_like = token_recall(pred_text, gold_text)
    return max(lexical, 0.80 * recall, 0.62 * precision_like)


def _match_claims(
    gold_claims: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
    threshold: float = 0.58,
) -> list[tuple[dict[str, Any], dict[str, Any], float]]:
    candidates: list[tuple[float, str, str, dict[str, Any], dict[str, Any]]] = []
    for gold in gold_claims:
        for claim in predicted:
            score = _claim_match_score(gold, claim)
            if score >= threshold:
                candidates.append((score, gold["gold_id"], claim["claim_id"], gold, claim))
    candidates.sort(key=lambda item: -item[0])
    used_gold: set[str] = set()
    used_pred: set[str] = set()
    matches = []
    for score, gold_id, claim_id, gold, claim in candidates:
        if gold_id in used_gold or claim_id in used_pred:
            continue
        used_gold.add(gold_id)
        used_pred.add(claim_id)
        matches.append((gold, claim, score))
    return matches


def _source_output(
    source: dict[str, Any],
    gold_claims: list[dict[str, Any]],
    mode: str,
    workspace: Path,
) -> dict[str, Any]:
    source_dir = workspace / f"{source['source_id']}_{mode}"
    source_dir.mkdir(parents=True, exist_ok=True)
    path, meta_path = _write_source(source, source_dir)
    output = source_dir / "output"
    candidates_path = None
    alignment_mode = "minimum_sufficient"
    if mode == "paragraph_baseline":
        document = read_document(path, metadata=json.loads(meta_path.read_text(encoding="utf-8")))
        candidates = paragraph_baseline(document, max_claims=20)
        candidates_path = source_dir / "baseline_candidates.json"
        candidates_path.write_text(json.dumps({"claims": candidates}, ensure_ascii=False, indent=2), encoding="utf-8")
        alignment_mode = "as_supplied"
    elif mode == "claim2nano_oracle_text_upper_bound":
        candidates = [
            {"text": gold["claim_text"], "source_sentence": gold["evidence_quote"]}
            for gold in gold_claims
        ]
        candidates_path = source_dir / "oracle_text_candidates.json"
        candidates_path.write_text(json.dumps({"claims": candidates}, ensure_ascii=False, indent=2), encoding="utf-8")
    start = time.perf_counter()
    result = run_pipeline(
        path,
        output,
        metadata_path=meta_path,
        candidates_path=candidates_path,
        task="Extract atomic scientific claims and bind each to the smallest sufficient evidence span.",
        max_claims=40,
        alignment_mode=alignment_mode,
    )
    duration = time.perf_counter() - start
    result["_duration_seconds"] = round(duration, 3)
    result["_mode"] = mode
    result["_source_id"] = source["source_id"]
    result["_source_text"] = source["text"]
    result["_gold_claims"] = gold_claims
    return result


def _evidence_metric(
    result: dict[str, Any],
    gold: dict[str, Any],
    claim: dict[str, Any],
) -> tuple[bool, bool]:
    evidence_by_id = {item["evidence_id"]: item for item in result.get("evidence", [])}
    items = [evidence_by_id[item] for item in claim.get("evidence_ids", []) if item in evidence_by_id]
    gold_span = _span_for_quote(result["_source_text"], gold["evidence_quote"])
    hit = False
    consistent = False
    for item in items:
        if gold_span:
            gold_start, gold_end = gold_span
            intersection = max(0, min(item["char_end"], gold_end) - max(item["char_start"], gold_start))
            denom = max(1, min(item["char_end"] - item["char_start"], gold_end - gold_start))
            overlap = intersection / denom
            if overlap >= 0.5:
                hit = True
        if item.get("relationship") in {"direct_support", "indirect_support"} and not item.get("support", {}).get("direction_conflict"):
            consistent = True
    return hit, consistent


def _evaluate_mode(results: list[dict[str, Any]]) -> dict[str, Any]:
    predicted_total = 0
    gold_total = 0
    matched_total = 0
    evidence_hits = 0
    consistent_hits = 0
    localization_hits = 0
    atomicity_scores: list[float] = []
    confidence_scores: list[float] = []
    provenance_scores: list[float] = []
    evidence_chars: list[int] = []
    nanopub_valid = 0
    nanopub_total = 0
    durations: list[float] = []
    validation_warnings = 0
    review_queue = 0
    for result in results:
        predicted = result.get("claims", [])
        gold = result["_gold_claims"]
        predicted_total += len(predicted)
        gold_total += len(gold)
        matches = _match_claims(gold, predicted)
        matched_total += len(matches)
        for gold_claim, claim, _score in matches:
            hit, consistent = _evidence_metric(result, gold_claim, claim)
            if hit:
                evidence_hits += 1
            if consistent:
                consistent_hits += 1
            evidence_by_id = {item["evidence_id"]: item for item in result.get("evidence", [])}
            for evidence_id in claim.get("evidence_ids", []):
                item = evidence_by_id.get(evidence_id)
                if item and item.get("locator_verified"):
                    localization_hits += 1
                    evidence_chars.append(item["char_end"] - item["char_start"])
                    break
        for claim in predicted:
            atomicity_scores.append(float(claim.get("atomicity", {}).get("score", 0.0)))
            confidence_scores.append(float(claim.get("confidence", {}).get("overall") or 0.0))
        provenance_scores.append(float((result.get("document") or {}).get("provenance_completeness") or 0.0))
        validation_warnings += int((result.get("validation", {}).get("counts") or {}).get("warnings", 0))
        review_queue += len(result.get("review_queue") or [])
        nanopub_total += len(result.get("nanopublications") or [])
        nanopub_valid += sum(
            1 for item in result.get("nanopublications", []) if item.get("validation_status") == "valid"
        )
        durations.append(float(result.get("_duration_seconds") or 0.0))
    precision = matched_total / predicted_total if predicted_total else 0.0
    recall = matched_total / gold_total if gold_total else 0.0
    return {
        "predicted_claims": predicted_total,
        "gold_claims": gold_total,
        "matched_gold_claims": matched_total,
        "atomic_claim_precision": round(precision, 4),
        "atomic_claim_recall": round(recall, 4),
        "claim_completeness": round(recall, 4),
        "evidence_precision": round(evidence_hits / matched_total, 4) if matched_total else 0.0,
        "evidence_recall": round(evidence_hits / gold_total, 4) if gold_total else 0.0,
        "claim_evidence_consistency": round(consistent_hits / matched_total, 4) if matched_total else 0.0,
        "evidence_localization_accuracy": round(localization_hits / matched_total, 4) if matched_total else 0.0,
        "mean_atomicity_score": round(statistics.mean(atomicity_scores), 4) if atomicity_scores else 0.0,
        "mean_confidence": round(statistics.mean(confidence_scores), 4) if confidence_scores else 0.0,
        "provenance_completeness": round(statistics.mean(provenance_scores), 4) if provenance_scores else 0.0,
        "mean_evidence_span_chars": round(statistics.mean(evidence_chars), 1) if evidence_chars else 0.0,
        "nanopublications_valid": nanopub_valid,
        "nanopublications_total": nanopub_total,
        "rdf_serialization_validity": round(nanopub_valid / nanopub_total, 4) if nanopub_total else 0.0,
        "validation_warnings": validation_warnings,
        "review_queue_items": review_queue,
        "total_processing_seconds": round(sum(durations), 3),
        "mean_processing_seconds": round(statistics.mean(durations), 3) if durations else 0.0,
        "human_correction_time": "not_evaluated",
    }


def _edge_pair_metrics(results: list[dict[str, Any]], fixtures: dict[str, Any]) -> dict[str, Any]:
    edge = fixtures.get("edge_cases") or {}
    source_id = edge.get("source_id")
    result = next((item for item in results if item.get("_source_id") == source_id), None)
    if not result:
        return {"status": "not_evaluated", "reason": "edge fixture was not run"}
    gold = result["_gold_claims"]
    predicted = result.get("claims", [])
    matches = _match_claims(gold, predicted)
    claim_to_gold = {claim["claim_id"]: gold_claim["gold_id"] for gold_claim, claim, _ in matches}
    duplicate_pairs: set[tuple[str, str]] = set()
    contradiction_pairs: set[tuple[str, str]] = set()
    for claim in predicted:
        claim_gold = claim_to_gold.get(claim["claim_id"])
        if not claim_gold:
            continue
        duplicate_of = (claim.get("duplicate") or {}).get("duplicate_of")
        if duplicate_of and duplicate_of in claim_to_gold:
            other = claim_to_gold[duplicate_of]
            if other != claim_gold:
                duplicate_pairs.add(tuple(sorted([claim_gold, other])))
        for conflict in claim.get("conflicts_with") or []:
            other_claim = conflict.get("claim_id")
            if other_claim in claim_to_gold:
                other = claim_to_gold[other_claim]
                if other != claim_gold:
                    contradiction_pairs.add(tuple(sorted([claim_gold, other])))
    expected_duplicates = {tuple(sorted(pair)) for pair in edge.get("expected_duplicates", [])}
    expected_contradictions = {tuple(sorted(pair)) for pair in edge.get("expected_contradictions", [])}
    duplicate_tp = len(duplicate_pairs & expected_duplicates)
    contradiction_tp = len(contradiction_pairs & expected_contradictions)
    unsupported_gold = edge.get("unsupported_gold")
    unsupported_claim_id = next(
        (claim_id for claim_id, gid in claim_to_gold.items() if gid == unsupported_gold), None
    )
    unsupported_claim = next((item for item in predicted if item["claim_id"] == unsupported_claim_id), None)
    unsupported_status = unsupported_claim.get("validation", {}).get("status") if unsupported_claim else None
    return {
        "status": "evaluated",
        "duplicate_detection": {
            "expected_pairs": len(expected_duplicates),
            "detected_pairs": len(duplicate_pairs),
            "true_positives": duplicate_tp,
            "precision": round(duplicate_tp / len(duplicate_pairs), 4) if duplicate_pairs else 0.0,
            "recall": round(duplicate_tp / len(expected_duplicates), 4) if expected_duplicates else 0.0,
        },
        "contradiction_detection": {
            "expected_pairs": len(expected_contradictions),
            "detected_pairs": len(contradiction_pairs),
            "true_positives": contradiction_tp,
            "precision": round(contradiction_tp / len(contradiction_pairs), 4) if contradiction_pairs else 0.0,
            "recall": round(contradiction_tp / len(expected_contradictions), 4) if expected_contradictions else 0.0,
        },
        "unsupported_claim_detection": {
            "gold_id": unsupported_gold,
            "extracted": bool(unsupported_claim),
            "validation_status": unsupported_status,
            "status": "detected" if unsupported_status in {"insufficient_evidence", "invalid", "needs_human_review"} else ("not_extracted" if not unsupported_claim else "missed"),
        },
    }


def run_benchmark(fixtures_path: Path, output_dir: Path) -> dict[str, Any]:
    fixtures = json.loads(fixtures_path.read_text(encoding="utf-8"))
    sources = fixtures["sources"]
    gold_by_source: dict[str, list[dict[str, Any]]] = {}
    for gold in fixtures["gold_claims"]:
        gold_by_source.setdefault(gold["source_id"], []).append(gold)
    all_results: dict[str, list[dict[str, Any]]] = {mode: [] for mode in MODES}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="claim2nano_bench_") as temp:
        workspace = Path(temp)
        for source in sources:
            gold = gold_by_source.get(source["source_id"], [])
            if not gold:
                continue
            for mode in MODES:
                all_results[mode].append(_source_output(source, gold, mode, workspace))
        metrics = {
            "dataset_id": fixtures["dataset_id"],
            "label": fixtures["label"],
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "environment": {
                "python": sys.version.split()[0],
                "platform": sys.platform,
                "rdflib": _module_version("rdflib"),
                "pymupdf": _module_version("pymupdf"),
            },
            "fixtures": {
                "source_count": len(sources),
                "gold_claim_count": len(fixtures["gold_claims"]),
                "sources": [
                    {
                        "source_id": source["source_id"],
                        "label": source.get("label"),
                        "source_type": source.get("source_type"),
                        "gold_claims": len(gold_by_source.get(source["source_id"], [])),
                    }
                    for source in sources
                ],
            },
            "metrics_by_mode": {mode: _evaluate_mode(all_results[mode]) for mode in MODES},
            "edge_cases": _edge_pair_metrics(all_results["claim2nano_oracle_text_upper_bound"], fixtures),
            "official_cases": {
                "status": "not_evaluated",
                "reason": "The three official fixed cases and the official whiteboard are not available in this environment. No estimate is fabricated.",
            },
            "human_correction_time": {
                "status": "not_evaluated",
                "reason": "No controlled human correction session was run; processing time alone is not a substitute.",
            },
            "limitations": [
                "This is a local development benchmark built from public abstract excerpts plus clearly labelled synthetic edge cases.",
                "The oracle-text mode is a diagnostic upper bound, not an independent decomposition comparison.",
                "The paragraph baseline is a local strawman for a general summarizer, not the platform's official baseline.",
                "Metrics use lexical matching and span overlap; they are reproducible but not a substitute for expert adjudication.",
            ],
            "total_benchmark_seconds": round(time.perf_counter() - started, 3),
        }
        # Keep per-source summaries but not full output blobs.
        metrics["per_source"] = []
        for mode in MODES:
            for result in all_results[mode]:
                metrics["per_source"].append(
                    {
                        "source_id": result["_source_id"],
                        "mode": mode,
                        "task_status": result.get("task_status"),
                        "validation_status": (result.get("validation") or {}).get("status"),
                        "claims": len(result.get("claims", [])),
                        "evidence": len(result.get("evidence", [])),
                        "nanopublications": len(result.get("nanopublications", [])),
                        "duration_seconds": result.get("_duration_seconds"),
                    }
                )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "actual_results.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "BENCHMARK_RESULTS.md").write_text(_markdown(metrics), encoding="utf-8", newline="\n")
    return metrics


def _module_version(name: str) -> str | None:
    try:
        module = __import__(name)
        return getattr(module, "__version__", "unknown")
    except Exception:
        return None


def _markdown(metrics: dict[str, Any]) -> str:
    modes = metrics["metrics_by_mode"]
    lines = [
        "# Claim2Nano Local Benchmark Results",
        "",
        f"> Generated: {metrics['generated_at']}  ",
        f"> Dataset: `{metrics['dataset_id']}`  ",
        f"> {metrics['label']}",
        "",
        "## Fixtures",
        "",
        f"- Sources: {metrics['fixtures']['source_count']}",
        f"- Gold claims: {metrics['fixtures']['gold_claim_count']}",
        "- Official three cases: **not evaluated** (not available in this environment).",
        "- Human correction time: **not evaluated** (no controlled human session).",
        "",
        "## Headline metrics",
        "",
        "| Metric | Paragraph baseline | Claim2Nano heuristic | Oracle-text upper bound |",
        "|---|---:|---:|---:|",
    ]
    keys = [
        ("Atomic claim precision", "atomic_claim_precision"),
        ("Atomic claim recall", "atomic_claim_recall"),
        ("Claim completeness", "claim_completeness"),
        ("Evidence precision", "evidence_precision"),
        ("Evidence recall", "evidence_recall"),
        ("Claim-evidence consistency", "claim_evidence_consistency"),
        ("Evidence localization accuracy", "evidence_localization_accuracy"),
        ("Mean atomicity score", "mean_atomicity_score"),
        ("Provenance completeness", "provenance_completeness"),
        ("RDF validity", "rdf_serialization_validity"),
        ("Mean evidence span (chars)", "mean_evidence_span_chars"),
        ("Mean processing seconds/document", "mean_processing_seconds"),
    ]
    for label, key in keys:
        lines.append(
            f"| {label} | {modes['paragraph_baseline'].get(key)} | "
            f"{modes['claim2nano_heuristic'].get(key)} | {modes['claim2nano_oracle_text_upper_bound'].get(key)} |"
        )
    lines.extend(
        [
            "",
            "## Edge cases (diagnostic oracle-text run)",
            "",
            f"- Duplicate detection: {metrics['edge_cases'].get('duplicate_detection')}",
            f"- Contradiction detection: {metrics['edge_cases'].get('contradiction_detection')}",
            f"- Unsupported-claim detection: {metrics['edge_cases'].get('unsupported_claim_detection')}",
            "",
            "## Interpretation",
            "",
            "- The paragraph baseline deliberately treats a whole paragraph as one claim and one evidence span. It is a local strawman for a general summarizer, not the official platform baseline.",
            "- The heuristic mode is the Skill's reproducible fallback without agent-supplied claims. It is expected to under-extract when several atomic findings share one sentence.",
            "- The oracle-text mode uses fixture-authored atomic texts but supplies no structured fields and no evidence spans; it is a diagnostic upper bound for the alignment/validation/export path, not evidence of independent decomposition quality.",
            "- Official fixed cases, official whiteboard results and human correction time are **not_evaluated**. No numbers are fabricated.",
            "",
            "## Reproduce",
            "",
            "```bash",
            "python benchmarks/run_benchmark.py --fixtures benchmarks/fixtures.json --out benchmarks/results",
            "```",
            "",
            "Metric definitions are documented in `docs/EVALUATION.md`.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", default=str(ROOT / "benchmarks" / "fixtures.json"))
    parser.add_argument("--out", default=str(ROOT / "benchmarks" / "results"))
    args = parser.parse_args()
    metrics = run_benchmark(Path(args.fixtures), Path(args.out))
    print(json.dumps({"status": "ok", "output": str(Path(args.out).resolve()), "metrics": metrics["metrics_by_mode"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
