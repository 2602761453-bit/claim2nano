"""Load the platform's case.json without guessing its hidden schema.

The public runtime contract guarantees that ``/input/case.json`` carries a
``case_id`` and an ``output_contract``, and that the source material is provided
alongside it. This loader accepts the common material layouts seen in Playground
tasks (``paper.materials_file``, ``materials[]``, ``documents[]``, top-level
``text``/``file``/``pdf``) and returns an explicit unresolved result when no
readable text can be recovered.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CaseError(ValueError):
    """Raised when a case file is malformed."""


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else ([value] if value else [])


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _looks_like_case(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    if "case_id" in payload or "output_contract" in payload:
        return True
    if isinstance(payload.get("paper"), dict) and any(
        key in payload["paper"] for key in ("materials_file", "text", "abstract")
    ):
        return True
    return any(key in payload for key in ("materials_file", "materials", "documents"))


def _candidate_paths(payload: dict[str, Any], base_dir: Path) -> list[Path]:
    candidates: list[str] = []
    paper = payload.get("paper") if isinstance(payload.get("paper"), dict) else {}
    for source in (payload, paper):
        for key in ("materials_file", "material_file", "paper_file", "pdf_file", "source_file", "file", "pdf"):
            candidates.extend(_strings(source.get(key)))
        for key in ("materials", "documents", "files", "attachments"):
            for item in _as_list(source.get(key)):
                if isinstance(item, dict):
                    for item_key in ("path", "file", "pdf", "materials_file", "source_file"):
                        candidates.extend(_strings(item.get(item_key)))
                elif isinstance(item, str):
                    candidates.append(item)
    paths: list[Path] = []
    for value in candidates:
        path = Path(value)
        if not path.is_absolute():
            path = base_dir / path
        if path.exists() and path.is_file() and path not in paths:
            paths.append(path)
    # Prefer PDF/text material over auxiliary JSON libraries.
    paths.sort(key=lambda item: (item.suffix.lower() not in {".pdf", ".md", ".markdown", ".txt"}, item.name))
    return paths


def _embedded_text(payload: dict[str, Any]) -> str | None:
    paper = payload.get("paper") if isinstance(payload.get("paper"), dict) else {}
    for source in (payload, paper):
        for key in ("text", "content", "document_text", "paper_text", "full_text", "body"):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value
    # An abstract alone is usable but is explicitly treated as an abstract.
    for source in (payload, paper):
        for key in ("abstract", "summary"):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return None


def _metadata(payload: dict[str, Any]) -> dict[str, Any]:
    paper = payload.get("paper") if isinstance(payload.get("paper"), dict) else {}
    metadata: dict[str, Any] = {}
    for source in (payload, paper):
        for key in (
            "title", "authors", "year", "venue", "journal", "publisher", "doi",
            "pmid", "version", "publication_date", "url",
        ):
            value = source.get(key)
            if value not in (None, "", []):
                metadata[key] = value
    if "venue" not in metadata and "journal" in metadata:
        metadata["venue"] = metadata.pop("journal")
    return metadata


def _task(payload: dict[str, Any], task_file: str | Path | None, base_dir: Path) -> str | None:
    for key in ("task", "question", "instruction", "objective"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for candidate in (task_file, base_dir / "task.md", base_dir / "task.txt"):
        if candidate:
            path = Path(candidate)
            if not path.is_absolute():
                path = base_dir / path
            if path.exists() and path.is_file():
                text = path.read_text(encoding="utf-8-sig").strip()
                if text:
                    return text
    return None


def load_case(
    case_path: str | Path,
    task_file: str | Path | None = None,
) -> dict[str, Any]:
    """Return a normalized case object.

    The returned keys are intentionally explicit:
    ``case_id``, ``task``, ``output_contract``, ``metadata``, ``embedded_text``,
    ``material_path``, ``raw`` and ``limitations``. The pipeline decides whether
    to read a material file or use embedded text.
    """
    path = Path(case_path)
    if not path.exists():
        raise CaseError(f"Case file does not exist: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise CaseError(f"Could not parse case JSON: {exc}") from exc
    if not isinstance(payload, dict) or not _looks_like_case(payload):
        raise CaseError("JSON input is not a recognized case.json object.")
    base_dir = path.parent
    material_paths = _candidate_paths(payload, base_dir)
    embedded = _embedded_text(payload)
    limitations: list[str] = []
    if not material_paths and not embedded:
        limitations.append(
            "case.json contains no readable embedded text and no resolvable material file; content must not be invented."
        )
    if embedded and not material_paths:
        limitations.append("Only embedded abstract/text was available; section and page provenance may be limited.")
    output_contract = payload.get("output_contract")
    if not isinstance(output_contract, dict):
        output_contract = payload.get("output") if isinstance(payload.get("output"), dict) else {}
    return {
        "case_id": str(payload.get("case_id") or payload.get("id") or "") or None,
        "task": _task(payload, task_file, base_dir),
        "output_contract": output_contract or {},
        "metadata": _metadata(payload),
        "embedded_text": embedded,
        "material_path": str(material_paths[0]) if material_paths else None,
        "material_paths": [str(item) for item in material_paths],
        "raw": payload,
        "limitations": limitations,
        "case_path": str(path.resolve()),
    }


def contract_paths(output_contract: dict[str, Any]) -> dict[str, str]:
    """Extract ``artifact name -> relative output path`` from a contract.

    Both the simple shape ``{"result": "result.json"}`` and nested shapes such as
    ``{"result": {"path": "result.json"}}`` are accepted.
    """
    result: dict[str, str] = {}
    for name, value in (output_contract or {}).items():
        path: str | None = None
        if isinstance(value, str):
            path = value
        elif isinstance(value, dict):
            for key in ("path", "file", "filename"):
                if isinstance(value.get(key), str):
                    path = value[key]
                    break
        if path:
            normalized = path.replace("\\", "/").lstrip("./")
            if normalized and ".." not in Path(normalized).parts and not Path(normalized).is_absolute():
                result[str(name)] = normalized
    return result
