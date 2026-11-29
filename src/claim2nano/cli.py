"""Command-line interface for Claim2Nano."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .config import get_settings
from .nanopub_exporter import validate_trig
from .pipeline import run_pipeline
from .util import SKILL_VERSION, read_json, utc_now, write_json


def _read_task(args: argparse.Namespace) -> str | None:
    if args.task_file:
        return Path(args.task_file).read_text(encoding="utf-8-sig").strip()
    return args.task


def cmd_run(args: argparse.Namespace) -> int:
    result = run_pipeline(
        input_path=args.input,
        output_dir=args.output,
        metadata_path=args.metadata,
        candidates_path=args.candidates,
        task=_read_task(args),
        language=args.language,
        max_claims=args.max_claims,
        alignment_mode=args.alignment_mode,
        case_id=args.case_id,
        case_path=args.case,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        counts = (result.get("validation") or {}).get("counts") or {}
        print(f"Claim2Nano {SKILL_VERSION}")
        print(f"  status      : {result.get('task_status')}")
        print(f"  document    : {result.get('input_id')}")
        print(f"  claims      : {counts.get('claims_total', len(result.get('claims') or []))}")
        print(f"  evidence    : {len(result.get('evidence') or [])}")
        print(f"  nanopubs    : {len(result.get('nanopublications') or [])}")
        print(f"  validation  : {(result.get('validation') or {}).get('status')}")
        print(f"  output      : {Path(args.output).resolve()}")
        if result.get("error"):
            print(f"  error       : {result['error'].get('message')}")
    if args.strict and result.get("task_status") != "success":
        return 2
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    required = [
        "result.json",
        "claims.json",
        "evidence.json",
        "provenance.json",
        "report.md",
        "validation_report.json",
        "manifest.json",
    ]
    checks: dict[str, Any] = {"output_dir": str(output_dir.resolve()), "files": {}, "nanopublications": []}
    all_ok = True
    for name in required:
        path = output_dir / name
        checks["files"][name] = path.exists()
        if not path.exists():
            all_ok = False
    if all_ok:
        result = read_json(output_dir / "result.json")
        claims = read_json(output_dir / "claims.json").get("claims", [])
        evidence = read_json(output_dir / "evidence.json").get("evidence", [])
        checks["task_status"] = result.get("task_status")
        checks["claim_count"] = len(claims)
        checks["evidence_count"] = len(evidence)
        checks["validation_status"] = (result.get("validation") or {}).get("status")
        checks["all_claim_ids_unique"] = len({claim["claim_id"] for claim in claims}) == len(claims)
        checks["all_evidence_offsets_present"] = all(
            isinstance(item.get("char_start"), int) and isinstance(item.get("char_end"), int) for item in evidence
        )
        checks["all_evidence_quotes_hashed"] = all(bool(item.get("quote_sha256")) for item in evidence)
        nanopub_dir = output_dir / "nanopublications"
        for path in sorted(nanopub_dir.glob("*.trig")):
            validation = validate_trig(path.read_text(encoding="utf-8"))
            checks["nanopublications"].append({"file": path.name, **validation})
            if validation["status"] != "valid":
                all_ok = False
        if not checks["all_claim_ids_unique"] or not checks["all_evidence_offsets_present"]:
            all_ok = False
        if not checks["nanopublications"]:
            checks["warning"] = "No TriG nanopublications found."
    checks["status"] = "valid" if all_ok else "invalid"
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


def cmd_vocabulary(args: argparse.Namespace) -> int:
    settings = get_settings()
    payload = {
        "schema_version": "1.0",
        "claim_types": settings.vocabulary.claim_types,
        "relations": {
            key: {
                "label": value.label,
                "definition": value.definition,
                "synonyms": list(value.synonyms),
                "direction": value.direction,
                "causal": value.causal,
                "inverse": value.inverse,
            }
            for key, value in settings.vocabulary.relations.items()
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    root = Path(__file__).resolve().parents[2]
    demo_input = root / "examples" / "demo_paper.md"
    demo_meta = root / "examples" / "demo_metadata.json"
    demo_candidates = root / "examples" / "demo_candidates.json"
    if not demo_input.exists():
        print(f"Demo fixture not found: {demo_input}", file=sys.stderr)
        return 1
    result = run_pipeline(
        input_path=demo_input,
        output_dir=args.output,
        metadata_path=demo_meta if demo_meta.exists() else None,
        candidates_path=demo_candidates if demo_candidates.exists() else None,
        task="Extract atomic, evidence-grounded claims about residual networks and ImageNet performance.",
        language=args.language,
        max_claims=20,
    )
    print(f"Demo status: {result.get('task_status')}; output: {Path(args.output).resolve()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claim2nano",
        description="Evidence-grounded atomic scientific claims and TriG Nanopublications.",
    )
    parser.add_argument("--version", action="version", version=f"Claim2Nano {SKILL_VERSION}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="Run the full extraction/alignment/export pipeline.")
    run.add_argument("-i", "--input", required=True, help="Input .txt/.md/.json/.pdf file, or DOI/PMID identifier.")
    run.add_argument("-o", "--output", default="output", help="Output directory (default: output).")
    run.add_argument("--metadata", help="Optional JSON metadata file.")
    run.add_argument("--candidates", help="Optional agent-supplied candidate claims JSON.")
    run.add_argument("--task", help="Extraction objective / question.")
    run.add_argument("--task-file", help="File containing the extraction objective.")
    run.add_argument("--case-id", help="Preserve the caller's case identifier in result.json.")
    run.add_argument("--case", help="Path to a platform case.json; preserves case_id and output_contract.")
    run.add_argument("--language", default="en", choices=["en", "zh"], help="Report language; evidence is never translated.")
    run.add_argument("--max-claims", type=int, default=60, help="Maximum claims to process.")
    run.add_argument(
        "--alignment-mode",
        default="minimum_sufficient",
        choices=["minimum_sufficient", "as_supplied"],
        help="Use minimum sufficient spans (default) or preserve supplied quote boundaries.",
    )
    run.add_argument("--json", action="store_true", help="Print the full result JSON to stdout.")
    run.add_argument("--strict", action="store_true", help="Exit 2 unless task_status is success.")
    run.set_defaults(func=cmd_run)

    validate = subparsers.add_parser("validate", help="Validate an output directory and its TriG nanopublications.")
    validate.add_argument("-o", "--output", default="output", help="Output directory to validate.")
    validate.set_defaults(func=cmd_validate)

    vocabulary = subparsers.add_parser("vocabulary", help="Print the controlled claim-type and relation vocabulary.")
    vocabulary.set_defaults(func=cmd_vocabulary)

    demo = subparsers.add_parser("demo", help="Run the bundled demonstration document.")
    demo.add_argument("-o", "--output", default="examples/demo_output", help="Demo output directory.")
    demo.add_argument("--language", default="en", choices=["en", "zh"])
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"Claim2Nano error: {exc}", file=sys.stderr)
        if getattr(args, "json", False):
            print(json.dumps({"status": "error", "message": str(exc), "timestamp": utc_now()}), file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
