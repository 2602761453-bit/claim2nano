"""Input identification and source-preserving document reading.

Supported inputs: UTF-8 text, Markdown, JSON with a ``text`` field, born-digital
PDF, or a bare scholarly identifier. The reader never invents document content:
a DOI/PMID-only input is reported as unresolved rather than filled with guessed
text.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .util import (
    detect_language,
    normalize_whitespace,
    sha256_bytes,
    split_paragraphs,
    split_sentences,
    stable_id,
)

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b", re.IGNORECASE)
PMID_RE = re.compile(r"\bPMID[:\s]*(\d{5,9})\b", re.IGNORECASE)
HEADING_NAMES = {
    "abstract", "summary", "introduction", "background", "methods", "method",
    "materials and methods", "results", "results and discussion", "discussion",
    "conclusion", "conclusions", "limitations", "references", "acknowledgements",
    "acknowledgments", "supporting information", "supplementary material",
}


class InputError(RuntimeError):
    """Raised for an unsupported or unreadable input."""


def _is_probable_identifier(text: str) -> bool:
    stripped = normalize_whitespace(text)
    if not stripped or len(stripped) > 300:
        return False
    return bool(
        re.fullmatch(r"(?:doi:\s*)?10\.\d{4,9}/\S+", stripped, re.IGNORECASE)
        or re.fullmatch(r"https?://(?:dx\.)?doi\.org/\S+", stripped, re.IGNORECASE)
        or re.fullmatch(r"(?:pmid:\s*)?\d{5,9}", stripped, re.IGNORECASE)
    )


def _read_json_input(path: Path) -> tuple[str, dict[str, Any], str | None]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise InputError("JSON input must be an object containing a 'text' field.")
    text = payload.get("text") or payload.get("content") or ""
    if not isinstance(text, str):
        raise InputError("JSON 'text' field must be a string.")
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    task = payload.get("task") if isinstance(payload.get("task"), str) else None
    return text, dict(metadata), task


def _sections_from_text(text: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    for match in re.finditer(r"(?m)^(#{1,6})[ \t]+(.+?)\s*$", text):
        sections.append(
            {
                "heading": normalize_whitespace(match.group(2)).strip("# ").strip(),
                "start": match.start(),
                "end": len(text),
                "level": len(match.group(1)),
            }
        )
    # Plain-text headings are only recognized on a line by themselves.
    for match in re.finditer(r"(?m)^([A-Z][A-Za-z /&-]{2,60})[ \t]*$", text):
        heading = match.group(1).strip()
        if heading.lower() in HEADING_NAMES:
            sections.append({"heading": heading, "start": match.start(), "end": len(text), "level": 2})
    sections.sort(key=lambda item: item["start"])
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for section in sections:
        key = (section["start"], section["heading"].lower())
        if key not in seen:
            deduped.append(section)
            seen.add(key)
    for index, section in enumerate(deduped[:-1]):
        section["end"] = deduped[index + 1]["start"]
    return deduped


def _section_for(sections: list[dict[str, Any]], offset: int) -> str | None:
    current: str | None = None
    for section in sections:
        if section["start"] <= offset:
            current = section["heading"]
        else:
            break
    return current


def _page_for(pages: list[dict[str, Any]], offset: int) -> int | None:
    for page in pages:
        if page["start"] <= offset < page["end"]:
            return page["page"]
    if pages:
        return pages[-1]["page"]
    return None


def _bbox_for(blocks: list[dict[str, Any]], start: int, end: int) -> list[float] | None:
    boxes = [block["bbox"] for block in blocks if block.get("bbox") and block["start"] < end and block["end"] > start]
    if not boxes:
        return None
    return [
        round(min(box[0] for box in boxes), 2),
        round(min(box[1] for box in boxes), 2),
        round(max(box[2] for box in boxes), 2),
        round(max(box[3] for box in boxes), 2),
    ]


def _build_prose_document(text: str) -> dict[str, Any]:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    if not text.strip():
        raise InputError("The input contains no readable text.")
    pages = [{"page": 1, "start": 0, "end": len(text), "text": text}]
    sections = _sections_from_text(text)
    paragraphs = split_paragraphs(text)
    if not paragraphs:
        paragraphs = [{"text": text.strip(), "start": 0, "end": len(text)}]
    sentences: list[dict[str, Any]] = []
    for paragraph_index, paragraph in enumerate(paragraphs):
        paragraph["page"] = 1
        paragraph["paragraph_id"] = f"p-{paragraph_index + 1:04d}"
        paragraph["section"] = _section_for(sections, paragraph["start"])
        for sentence_index, sentence in enumerate(split_sentences(paragraph["text"], paragraph["start"])):
            sentence.update(
                {
                    "sentence_id": f"s-{len(sentences) + 1:04d}",
                    "page": 1,
                    "paragraph_id": paragraph["paragraph_id"],
                    "section": paragraph["section"],
                    "bbox": None,
                }
            )
            sentences.append(sentence)
    return {
        "text": text,
        "pages": pages,
        "sections": sections,
        "paragraphs": paragraphs,
        "sentences": sentences,
        "blocks": [],
        "page_count": 1,
        "text_layer_available": True,
    }


def _extract_pdf(path: Path) -> dict[str, Any]:
    try:
        import pymupdf  # type: ignore
    except ImportError:  # pragma: no cover - environment dependent
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError as exc:
            raise InputError("PDF input requires PyMuPDF. Install it with 'pip install pymupdf'.") from exc

    try:
        pdf = pymupdf.open(str(path))
    except Exception as exc:
        raise InputError(f"Could not open PDF: {exc}") from exc

    chunks: list[str] = []
    pages: list[dict[str, Any]] = []
    blocks: list[dict[str, Any]] = []
    cursor = 0
    for page_index, page in enumerate(pdf):
        raw_dict = page.get_text("dict")
        page_blocks: list[str] = []
        page_blocks_meta: list[dict[str, Any]] = []
        for block in raw_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            lines = []
            for line in block.get("lines", []):
                line_text = "".join(span.get("text", "") for span in line.get("spans", []))
                if line_text.strip():
                    lines.append(line_text)
            block_text = "\n".join(lines).strip()
            if not block_text:
                continue
            page_blocks.append(block_text)
            page_blocks_meta.append({"text": block_text, "bbox": [round(v, 2) for v in block.get("bbox", [])]})
        page_text = "\n".join(page_blocks)
        if chunks:
            chunks.append("\n\n")
            cursor += 2
        page_start = cursor
        chunks.append(page_text)
        cursor += len(page_text)
        page_end = cursor
        page_number = page_index + 1
        pages.append({"page": page_number, "start": page_start, "end": page_end, "text": page_text})
        relative_cursor = 0
        for meta in page_blocks_meta:
            relative_start = page_text.find(meta["text"], relative_cursor)
            if relative_start < 0:
                relative_start = relative_cursor
            absolute_start = page_start + relative_start
            absolute_end = absolute_start + len(meta["text"])
            blocks.append(
                {
                    "block_id": f"b-{len(blocks) + 1:04d}",
                    "page": page_number,
                    "start": absolute_start,
                    "end": absolute_end,
                    "bbox": meta["bbox"],
                    "text": meta["text"],
                }
            )
            relative_cursor = relative_start + len(meta["text"])
    pdf.close()
    text = "".join(chunks)
    if not text.strip():
        return {
            "text": "",
            "pages": pages,
            "sections": [],
            "paragraphs": [],
            "sentences": [],
            "blocks": [],
            "page_count": len(pages),
            "text_layer_available": False,
            "limitations": ["PDF has no extractable text layer; OCR or the original text is required."],
        }

    sections: list[dict[str, Any]] = []
    for block in blocks:
        candidate = normalize_whitespace(block["text"]).strip()
        if len(candidate) <= 80 and candidate.lower().rstrip(":") in HEADING_NAMES:
            sections.append(
                {
                    "heading": candidate.rstrip(":"),
                    "start": block["start"],
                    "end": len(text),
                    "level": 2,
                }
            )
    sections.sort(key=lambda item: item["start"])
    for index, section in enumerate(sections[:-1]):
        section["end"] = sections[index + 1]["start"]

    paragraphs: list[dict[str, Any]] = []
    sentences: list[dict[str, Any]] = []
    for block in blocks:
        paragraph_id = f"p-{len(paragraphs) + 1:04d}"
        section = _section_for(sections, block["start"])
        paragraphs.append(
            {
                "text": block["text"],
                "start": block["start"],
                "end": block["end"],
                "page": block["page"],
                "paragraph_id": paragraph_id,
                "section": section,
                "bbox": block["bbox"],
            }
        )
        for sentence in split_sentences(block["text"], block["start"]):
            sentence.update(
                {
                    "sentence_id": f"s-{len(sentences) + 1:04d}",
                    "page": block["page"],
                    "paragraph_id": paragraph_id,
                    "section": section,
                    "bbox": block["bbox"],
                }
            )
            sentences.append(sentence)
    return {
        "text": text,
        "pages": pages,
        "sections": sections,
        "paragraphs": paragraphs,
        "sentences": sentences,
        "blocks": blocks,
        "page_count": len(pages),
        "text_layer_available": True,
        "limitations": [],
    }


def _infer_metadata(text: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """Extract only explicit bibliographic strings; never guess missing values."""
    inferred: dict[str, Any] = {}
    origins: dict[str, str] = {}
    if not metadata.get("title"):
        for match in re.finditer(r"(?m)^#\s+(.+?)\s*$", text[:8000]):
            title = normalize_whitespace(match.group(1))
            if 8 <= len(title) <= 300:
                inferred["title"] = title
                origins["title"] = "inferred_from_document"
                break
        if "title" not in inferred:
            for line in text[:3000].splitlines():
                candidate = normalize_whitespace(line)
                if 15 <= len(candidate) <= 220 and not candidate.lower().startswith(("abstract", "doi", "http")):
                    inferred["title"] = candidate
                    origins["title"] = "inferred_from_document"
                    break
    if not metadata.get("doi"):
        match = DOI_RE.search(text[:12000])
        if match:
            inferred["doi"] = match.group(0).rstrip(".,;")
            origins["doi"] = "inferred_from_document"
    if not metadata.get("pmid"):
        match = PMID_RE.search(text[:12000])
        if match:
            inferred["pmid"] = match.group(1)
            origins["pmid"] = "inferred_from_document"
    if not metadata.get("year"):
        for pattern in (
            r"(?im)^\s*(?:published|publication date|year)\s*[:\-]?\s*(?:[A-Za-z]+\s+\d{1,2},?\s+)?(19\d{2}|20\d{2})\b",
            r"(?im)\b(?:published|accepted|received)\s*[:\-]?\s*(?:[A-Za-z]+\s+\d{1,2},?\s+)?(19\d{2}|20\d{2})\b",
        ):
            match = re.search(pattern, text[:12000])
            if match:
                inferred["year"] = int(match.group(1))
                origins["year"] = "inferred_from_document"
                break
    if not metadata.get("authors"):
        match = re.search(r"(?im)^\s*authors?\s*[:\-]\s*(.+)$", text[:12000])
        if match:
            authors = [part.strip() for part in re.split(r";|,| and ", match.group(1)) if part.strip()]
            if authors:
                inferred["authors"] = authors
                origins["authors"] = "inferred_from_document"
    if not metadata.get("venue"):
        match = re.search(r"(?im)^\s*(?:journal|venue|published in)\s*[:\-]\s*(.+)$", text[:12000])
        if match:
            inferred["venue"] = normalize_whitespace(match.group(1))
            origins["venue"] = "inferred_from_document"
    return {"fields": inferred, "origins": origins}


def read_document(
    source: str | Path,
    metadata: dict[str, Any] | None = None,
    task: str | None = None,
    text_override: str | None = None,
    source_bytes: bytes | None = None,
    source_name: str | None = None,
) -> dict[str, Any]:
    """Read an input source into a character-offset-preserving document model.

    ``text_override`` is used for an embedded ``case.json`` text. Offsets then
    refer to that extracted text, while the source checksum still refers to the
    original case JSON bytes. A case loader must never invent this text.
    """
    supplied_metadata = dict(metadata or {})
    source_value = str(source)
    path = Path(source_value)
    limitations: list[str] = []
    raw_bytes: bytes | None = source_bytes
    source_type = "identifier"
    doi_only = False

    if text_override is not None:
        source_type = "json_case_text"
        document = _build_prose_document(text_override)
        if source_bytes is None:
            source_bytes = (text_override or "").encode("utf-8")
            raw_bytes = source_bytes
    elif not path.exists():
        if _is_probable_identifier(source_value):
            doi_only = True
            text = normalize_whitespace(source_value)
            if not supplied_metadata.get("doi") and DOI_RE.search(text):
                supplied_metadata["doi"] = DOI_RE.search(text).group(0)
            limitations.append(
                "Only a scholarly identifier was supplied and no retrieval service is configured; "
                "document content was not read and must not be inferred."
            )
            document = {
                "text": "",
                "pages": [],
                "sections": [],
                "paragraphs": [],
                "sentences": [],
                "blocks": [],
                "page_count": 0,
                "text_layer_available": False,
                "limitations": limitations,
            }
        else:
            raise InputError(f"Input file does not exist: {source_value}")
    else:
        raw_bytes = path.read_bytes()
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            source_type = "pdf"
            document = _extract_pdf(path)
        elif suffix == ".json":
            source_type = "json"
            text, json_metadata, json_task = _read_json_input(path)
            for key, value in json_metadata.items():
                supplied_metadata.setdefault(key, value)
            task = task or json_task
            document = _build_prose_document(text)
        elif suffix in {".md", ".markdown"}:
            source_type = "markdown"
            document = _build_prose_document(path.read_text(encoding="utf-8-sig"))
        elif suffix in {".txt", ".text", ""}:
            source_type = "text"
            document = _build_prose_document(path.read_text(encoding="utf-8-sig"))
        else:
            raise InputError(
                f"Unsupported input type '{suffix}'. Supported: .txt, .md, .markdown, .json, .pdf, or a DOI/PMID identifier."
            )
        limitations.extend(document.get("limitations") or [])

    text = document["text"]
    if not doi_only and _is_probable_identifier(text):
        doi_only = True
        document["text"] = ""
        document["pages"] = []
        document["paragraphs"] = []
        document["sentences"] = []
        limitations.append(
            "The file contains only a scholarly identifier; no document content was available."
        )
    if doi_only:
        source_type = "identifier"

    inference = _infer_metadata(text, supplied_metadata)
    merged_metadata = dict(inference["fields"])
    merged_metadata.update({key: value for key, value in supplied_metadata.items() if value not in (None, "", [])})
    origins = {key: "inferred_from_document" for key in inference["fields"]}
    for key, value in supplied_metadata.items():
        if value not in (None, "", []):
            origins[key] = str(supplied_metadata.get("_origins", {}).get(key, "user_supplied"))
    title = merged_metadata.get("title") or ""
    doi = merged_metadata.get("doi") or ""
    identifier_basis = normalize_whitespace(doi or title) or (sha256_bytes(raw_bytes or text.encode("utf-8"))[:16])
    document_id = stable_id("doc", identifier_basis, 12)
    effective_name = source_name or (path.name if path.exists() else None)
    merged_metadata.setdefault("source_file", effective_name)
    merged_metadata.setdefault("source_sha256", sha256_bytes(raw_bytes) if raw_bytes is not None else None)
    merged_metadata.setdefault("metadata_origin", "user_supplied" if supplied_metadata else "inferred_from_document")

    return {
        "document_id": document_id,
        "source_type": source_type,
        "source_path": str(path.resolve()) if path.exists() else source_value,
        "source_filename": effective_name,
        "source_sha256": sha256_bytes(raw_bytes) if raw_bytes is not None else None,
        "text": document["text"],
        "pages": document["pages"],
        "sections": document["sections"],
        "paragraphs": document["paragraphs"],
        "sentences": document["sentences"],
        "blocks": document["blocks"],
        "page_count": document["page_count"],
        "text_layer_available": document["text_layer_available"],
        "language": detect_language(document["text"]),
        "metadata_input": merged_metadata,
        "metadata_origins": origins,
        "task": task,
        "doi_only": doi_only,
        "limitations": limitations,
        "char_count": len(document["text"]),
        "sentence_count": len(document["sentences"]),
        "read_at": None,
    }


def locator_for(document: dict[str, Any], start: int, end: int) -> dict[str, Any]:
    """Return page, section, paragraph and bounding box for a character span."""
    return {
        "page": _page_for(document.get("pages") or [], start),
        "section": _section_for(document.get("sections") or [], start),
        "paragraph_id": next(
            (
                paragraph.get("paragraph_id")
                for paragraph in document.get("paragraphs") or []
                if paragraph["start"] <= start < paragraph["end"]
            ),
            None,
        ),
        "bbox": _bbox_for(document.get("blocks") or [], start, end),
    }
