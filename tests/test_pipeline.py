from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from claim2nano.cli import main
from claim2nano.nanopub_exporter import validate_trig
from claim2nano.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parents[1]


def _validate_schema(result: dict) -> None:
    schema = json.loads((ROOT / "schemas" / "result.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(result)


def test_demo_pipeline_end_to_end(tmp_path: Path) -> None:
    output = tmp_path / "out"
    result = run_pipeline(
        ROOT / "examples" / "demo_paper.md",
        output,
        metadata_path=ROOT / "examples" / "demo_metadata.json",
        candidates_path=ROOT / "examples" / "demo_candidates.json",
        task="Extract atomic claims about residual networks.",
        max_claims=20,
    )
    assert result["task_status"] == "success"
    assert result["validation"]["status"] == "valid"
    assert len(result["claims"]) == 9
    assert len(result["nanopublications"]) == 9
    _validate_schema(result)
    for name in (
        "result.json", "claims.json", "evidence.json", "provenance.json", "report.md",
        "validation_report.json", "manifest.json",
    ):
        assert (output / name).exists(), name
    for record in result["nanopublications"]:
        trig_path = output / record["file"]
        assert trig_path.exists()
        assert validate_trig(trig_path.read_text(encoding="utf-8"))["status"] == "valid"
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["execution_status"] == "success"
    assert manifest["counts"]["claims"] == 9
    assert manifest["output_inventory"]
    for item in manifest["output_inventory"]:
        path = output / item["path"]
        assert path.exists()


def test_doi_only_is_unable_to_determine(tmp_path: Path) -> None:
    path = tmp_path / "doi.txt"
    path.write_text("10.1234/only.identifier", encoding="utf-8")
    output = tmp_path / "out"
    result = run_pipeline(path, output)
    assert result["task_status"] == "unable_to_determine"
    assert result["claims"] == []
    assert (output / "report.md").exists()
    assert result.get("error") is None or result["error"].get("type") != "input_refused"


def test_unsupported_input_type_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "data.xyz"
    path.write_text("not a supported document", encoding="utf-8")
    output = tmp_path / "out"
    result = run_pipeline(path, output)
    assert result["task_status"] == "refused"
    assert result["claims"] == []
    assert (output / "result.json").exists()


def test_cli_validate_returns_success_for_demo(tmp_path: Path) -> None:
    output = tmp_path / "out"
    run_pipeline(
        ROOT / "examples" / "demo_paper.md",
        output,
        metadata_path=ROOT / "examples" / "demo_metadata.json",
        candidates_path=ROOT / "examples" / "demo_candidates.json",
        max_claims=20,
    )
    exit_code = main(["validate", "-o", str(output)])
    assert exit_code == 0


def test_cli_run_and_strict(tmp_path: Path) -> None:
    output = tmp_path / "out"
    exit_code = main(
        [
            "run",
            "-i", str(ROOT / "examples" / "demo_paper.md"),
            "-o", str(output),
            "--metadata", str(ROOT / "examples" / "demo_metadata.json"),
            "--candidates", str(ROOT / "examples" / "demo_candidates.json"),
            "--max-claims", "20",
            "--strict",
        ]
    )
    assert exit_code == 0
    assert (output / "result.json").exists()


def test_platform_case_preserves_case_id_and_contract(tmp_path: Path) -> None:
    case_dir = tmp_path / "case"
    case_dir.mkdir()
    (case_dir / "paper.md").write_text(
        "## Results\n\nTreatment A increased removal efficiency by 18% under the tested conditions.",
        encoding="utf-8",
    )
    (case_dir / "task.md").write_text("Extract atomic treatment claims with evidence.", encoding="utf-8")
    case_path = case_dir / "case.json"
    case_path.write_text(
        json.dumps(
            {
                "case_id": "case-v2-contract",
                "task": "Extract atomic treatment claims with evidence.",
                "paper": {
                    "title": "Contract fixture",
                    "authors": ["A. Author"],
                    "year": 2026,
                    "materials_file": "paper.md",
                },
                "output_contract": {
                    "result": {"path": "contract/result.json"},
                    "claims": {"path": "contract/claims.json"},
                    "report": {"path": "report.md"},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "out"
    result = run_pipeline(case_path, output, case_path=case_path, max_claims=10)
    assert result["case_id"] == "case-v2-contract"
    assert result["output_contract"]["result"]["path"] == "contract/result.json"
    assert result["contract_compliance"]["status"] == "complete"
    assert (output / "contract" / "result.json").exists()
    assert (output / "contract" / "claims.json").exists()
    assert (output / "report.md").exists()
    stored = json.loads((output / "contract" / "result.json").read_text(encoding="utf-8"))
    assert stored["case_id"] == "case-v2-contract"
    assert stored["contract_compliance"]["status"] == "complete"
