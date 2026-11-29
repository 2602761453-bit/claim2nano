"""Human-readable Markdown report generation (English or Chinese)."""

from __future__ import annotations

from typing import Any

from .util import SCHEMA_VERSION, SKILL_VERSION, md_escape_cell, normalize_whitespace, shorten, utc_now

LABELS = {
    "en": {
        "title": "Claim2Nano Evidence-Grounded Nanopublication Report",
        "overview": "Document overview",
        "input": "Input",
        "language": "Language",
        "pages": "Pages",
        "status": "Task status",
        "summary": "Claim extraction summary",
        "claims": "Atomic claims",
        "claim_id": "Claim ID",
        "type": "Type",
        "claim": "Claim",
        "spo": "Subject → Predicate → Object",
        "validation": "Validation",
        "confidence": "Confidence",
        "evidence": "Evidence alignment",
        "relationship": "Relationship",
        "location": "Location",
        "quote": "Exact source passage",
        "provenance": "Provenance completeness",
        "field": "Field",
        "value": "Value",
        "origin": "Origin",
        "validation_results": "Validation results",
        "uncertainties": "Uncertainties and limitations",
        "review": "Human review queue",
        "decomposition": "Claim decomposition examples",
        "source_sentence": "Source sentence",
        "atomic_claims": "Atomic claims",
        "contradictions": "Contradictions and conflicting evidence",
        "limitations": "Known limitations",
        "artifacts": "Generated artifacts",
        "missing": "missing",
        "not_evaluated": "not evaluated",
        "generated": "Generated",
        "method": "Method note",
    },
    "zh": {
        "title": "Claim2Nano 证据锚定纳米出版物报告",
        "overview": "文档概览",
        "input": "输入",
        "language": "语言",
        "pages": "页数",
        "status": "任务状态",
        "summary": "断言抽取摘要",
        "claims": "原子断言",
        "claim_id": "断言 ID",
        "type": "类型",
        "claim": "断言",
        "spo": "主体 → 关系 → 客体",
        "validation": "校验",
        "confidence": "置信度",
        "evidence": "证据对齐",
        "relationship": "证据关系",
        "location": "原文位置",
        "quote": "原文证据片段",
        "provenance": "来源完整度",
        "field": "字段",
        "value": "值",
        "origin": "来源状态",
        "validation_results": "校验结果",
        "uncertainties": "不确定性与限制",
        "review": "人工复核队列",
        "decomposition": "断言拆解示例",
        "source_sentence": "原句",
        "atomic_claims": "原子断言",
        "contradictions": "矛盾与冲突证据",
        "limitations": "已知限制",
        "artifacts": "生成文件",
        "missing": "缺失",
        "not_evaluated": "未评估",
        "generated": "生成时间",
        "method": "方法说明",
    },
}


def _t(language: str, key: str) -> str:
    return LABELS["zh" if language.startswith("zh") else "en"].get(key, key)


def _fmt(value: Any) -> str:
    if value is None or value == "" or value == []:
        return "—"
    if isinstance(value, list):
        return "; ".join(str(item) for item in value) if value else "—"
    return str(value)


def render_report(
    document: dict[str, Any],
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    provenance: dict[str, Any],
    validation: dict[str, Any],
    export: dict[str, Any],
    task_status: str,
    output_files: list[str] | None = None,
    language: str = "en",
    task: str | None = None,
) -> str:
    source = provenance.get("source") or {}
    fields = source.get("fields") or {}
    statuses = source.get("field_status") or {}
    completeness = source.get("completeness") or {}
    evidence_by_id = {item["evidence_id"]: item for item in evidence}
    counts = validation.get("counts") or {}
    lines: list[str] = []
    lines.append(f"# {_t(language, 'title')}")
    lines.append("")
    lines.append(f"> {_t(language, 'generated')}: {utc_now()}  ")
    lines.append(f"> Claim2Nano {SKILL_VERSION} · schema {SCHEMA_VERSION} · {_t(language, 'status')}: `{task_status}`")
    lines.append("")

    lines.append(f"## {_t(language, 'overview')}")
    lines.append("")
    lines.append("| " + _t(language, "field") + " | " + _t(language, "value") + " |")
    lines.append("|---|---|")
    for label, value in (
        ("Title", fields.get("title")),
        ("Authors", fields.get("authors")),
        ("Year", fields.get("year")),
        ("Venue", fields.get("venue")),
        ("DOI", fields.get("doi")),
        ("PMID", fields.get("pmid")),
        ("Version", fields.get("version")),
        ("Document ID", source.get("document_id")),
        (_t(language, "language"), document.get("language")),
        (_t(language, "pages"), document.get("page_count")),
        ("Characters", document.get("char_count")),
    ):
        lines.append(f"| {label} | {md_escape_cell(_fmt(value))} |")
    if task:
        lines.append("")
        lines.append(f"**Task objective:** {normalize_whitespace(task)}")
    lines.append("")
    if document.get("limitations"):
        lines.append("**Input limitations:** " + "; ".join(document["limitations"]))
        lines.append("")

    lines.append(f"## {_t(language, 'summary')}")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---:|")
    for label, value in (
        ("Claims", counts.get("claims_total", len(claims))),
        ("Valid", counts.get("claims_valid", 0)),
        ("Valid with warnings", counts.get("claims_valid_with_warnings", 0)),
        ("Needs human review", counts.get("claims_needs_human_review", 0)),
        ("Insufficient evidence", counts.get("claims_insufficient_evidence", 0)),
        ("Invalid", counts.get("claims_invalid", 0)),
        ("Nanopublications generated", export.get("generated_count", 0)),
        ("Nanopublications skipped", export.get("skipped_count", 0)),
        ("Validation errors", counts.get("errors", 0)),
        ("Validation warnings", counts.get("warnings", 0)),
    ):
        lines.append(f"| {md_escape_cell(label)} | {md_escape_cell(value)} |")
    lines.append("")

    lines.append(f"## {_t(language, 'claims')}")
    lines.append("")
    if not claims:
        lines.append("No atomic claims were produced. See the task status and limitations above.")
        lines.append("")
    else:
        lines.append(
            f"| {_t(language, 'claim_id')} | {_t(language, 'type')} | {_t(language, 'spo')} | "
            f"{_t(language, 'claim')} | {_t(language, 'validation')} | {_t(language, 'confidence')} |"
        )
        lines.append("|---|---|---|---|---|---:|")
        for claim in claims:
            spo = f"{_fmt(claim.get('subject'))} → **{_fmt(claim.get('predicate_id'))}** → {_fmt(claim.get('object'))}"
            status = claim.get("validation", {}).get("status")
            confidence = claim.get("confidence", {}).get("overall")
            lines.append(
                "| `{cid}` | {ctype} | {spo} | {text} | {status} | {conf} |".format(
                    cid=claim["claim_id"],
                    ctype=md_escape_cell(claim.get("claim_type")),
                    spo=md_escape_cell(spo),
                    text=md_escape_cell(claim.get("text")),
                    status=md_escape_cell(status),
                    conf=f"{confidence:.2f}" if isinstance(confidence, (int, float)) else "—",
                )
            )
        lines.append("")

    # Decomposition examples: only show claims reconstructed from a compound sentence.
    examples = [
        claim
        for claim in claims
        if claim.get("source_sentence")
        and normalize_whitespace(claim["source_sentence"]).lower() != normalize_whitespace(claim["text"]).lower()
    ]
    if examples:
        lines.append(f"## {_t(language, 'decomposition')}")
        lines.append("")
        by_sentence: dict[str, list[dict[str, Any]]] = {}
        for claim in examples:
            by_sentence.setdefault(claim["source_sentence"], []).append(claim)
        for sentence, group in list(by_sentence.items())[:4]:
            lines.append(f"**{_t(language, 'source_sentence')}:** {sentence}")
            lines.append("")
            for claim in group:
                lines.append(f"- `{claim['claim_id']}` — {claim['text']}")
            lines.append("")

    lines.append(f"## {_t(language, 'evidence')}")
    lines.append("")
    if not evidence:
        lines.append("No evidence spans were located.")
        lines.append("")
    for claim in claims:
        items = [evidence_by_id[item] for item in claim.get("evidence_ids", []) if item in evidence_by_id]
        if not items:
            lines.append(f"### `{claim['claim_id']}` — no evidence")
            lines.append("")
            lines.append(f"**Claim:** {claim['text']}")
            lines.append("")
            continue
        lines.append(f"### `{claim['claim_id']}` — {claim['text']}")
        lines.append("")
        for item in items:
            location = f"p. {_fmt(item.get('page'))}; section: {_fmt(item.get('section'))}; chars {item.get('char_start')}–{item.get('char_end')}"
            lines.append(
                f"- **{_t(language, 'relationship')}:** `{item['relationship']}` · "
                f"**{_t(language, 'location')}:** {location} · "
                f"**confidence:** {item['confidence']:.2f} · **method:** `{item['extraction_method']}`"
            )
            lines.append("")
            lines.append(f"  > {item['text']}")
            lines.append("")
    lines.append("")

    lines.append(f"## {_t(language, 'provenance')}")
    lines.append("")
    lines.append(f"**Completeness score:** {completeness.get('score', 0):.2f} ({completeness.get('band', 'unknown')})")
    lines.append("")
    lines.append(f"| {_t(language, 'field')} | {_t(language, 'value')} | {_t(language, 'origin')} |")
    lines.append("|---|---|---|")
    for field, value in fields.items():
        if field == "source_sha256" and value:
            value = str(value)[:16] + "…"
        lines.append(f"| {field} | {md_escape_cell(_fmt(value))} | `{statuses.get(field, 'missing')}` |")
    lines.append("")
    if completeness.get("missing_fields"):
        lines.append("**Missing fields:** " + ", ".join(completeness["missing_fields"]))
        lines.append("")
    if completeness.get("invalid_fields"):
        lines.append("**Invalid fields:** " + ", ".join(completeness["invalid_fields"]))
        lines.append("")

    lines.append(f"## {_t(language, 'validation_results')}")
    lines.append("")
    lines.append(f"**Overall validation status:** `{validation.get('status')}`")
    lines.append("")
    issues = validation.get("issues") or []
    serious = [issue for issue in issues if issue.get("severity") in {"error", "warning"}]
    if serious:
        lines.append("| Severity | Code | Message |")
        lines.append("|---|---|---|")
        for issue in serious[:80]:
            lines.append(
                f"| {md_escape_cell(issue.get('severity'))} | `{md_escape_cell(issue.get('code'))}` | "
                f"{md_escape_cell(shorten(issue.get('message') or '', 260))} |"
            )
        lines.append("")
    else:
        lines.append("No errors or warnings were recorded.")
        lines.append("")

    contradictions = [issue for issue in issues if issue.get("code") in {"contradictory_claims", "claim_evidence_conflict", "conflicting_quantitative_values"}]
    lines.append(f"## {_t(language, 'contradictions')}")
    lines.append("")
    if contradictions:
        for issue in contradictions:
            lines.append(f"- **{issue['code']}** — {issue['message']}")
    else:
        lines.append("No contradictions were detected under the same recorded conditions.")
    lines.append("")

    lines.append(f"## {_t(language, 'review')}")
    lines.append("")
    queue = validation.get("review_queue") or []
    if queue:
        for item in queue:
            lines.append(
                f"- `{item['claim_id']}` — **{item['validation_status']}** — "
                f"{', '.join(item.get('reasons') or []) or 'review required'} — {item.get('recommended_action')}"
            )
    else:
        lines.append("The automated review queue is empty. This is not a substitute for scientific peer review.")
    lines.append("")

    lines.append(f"## {_t(language, 'uncertainties')}")
    lines.append("")
    uncertainty_count = 0
    for claim in claims:
        if claim.get("uncertainty") or claim.get("review_reasons"):
            uncertainty_count += 1
            lines.append(
                f"- `{claim['claim_id']}` — uncertainty: {', '.join(claim.get('uncertainty') or []) or 'none recorded'}; "
                f"review: {', '.join(claim.get('review_reasons') or []) or 'none'}"
            )
    if not uncertainty_count:
        lines.append("No explicit uncertainty flags were recorded; absence of flags is not proof of certainty.")
    lines.append("")

    lines.append(f"## {_t(language, 'limitations')}")
    lines.append("")
    lines.append("- This Skill is a reading and evidence-alignment tool, not a substitute for peer review or domain expertise.")
    lines.append("- Heuristic confidence scores are quality indicators, not calibrated probabilities.")
    lines.append("- Subject/predicate/object extraction is conservative and deliberately flags ambiguity; it can under-extract.")
    lines.append("- Scanned PDFs without a text layer require OCR or supplied text; the reader does not invent content.")
    lines.append("- Evidence is an exact source slice only when `locator_verified` is true; review anything marked insufficient.")
    lines.append("- The generated examples and local benchmark are demonstration fixtures, not official challenge cases or answers.")
    lines.append("")

    lines.append(f"## {_t(language, 'artifacts')}")
    lines.append("")
    for path in output_files or []:
        lines.append(f"- `{path}`")
    lines.append("")
    lines.append(f"## {_t(language, 'method')}")
    lines.append("")
    lines.append(
        "Pipeline: input identification → source-preserving reading → atomic candidate decomposition → "
        "controlled-vocabulary normalization → exact-span minimum-sufficient evidence alignment → "
        "provenance construction → duplicate/contradiction checks → validation and heuristic confidence → "
        "TriG Nanopublication export. Original evidence language is preserved and never automatically translated."
    )
    lines.append("")
    return "\n".join(lines)
