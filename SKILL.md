---
name: claim2nano
description: Claim2Nano V2 converts scientific documents into atomic, evidence-grounded claims with recursive compound/nested decomposition, paired-group and outcome-list splitting, exact minimum-sufficient evidence, provenance, quality validation and standards-aware TriG Nanopublications. Use for scientific claim extraction, evidence alignment, provenance checking, contradiction/duplicate review, case.json output-contract compliance, or machine-readable Nanopublication export.
---

# Claim2Nano V2 — Evidence-Grounded Scientific Nanopublication Skill

## 1. Purpose

Claim2Nano turns scientific prose into atomic, independently verifiable claims and
binds every exported claim to an exact source span. It then validates the
claim-evidence relationship, records provenance and exports one RDF/TriG
Nanopublication per claim, together with JSON, a validation report, a human-readable
report and a manifest.

The pipeline is:

**scientific document → atomic claims → minimum sufficient evidence → provenance → validation → TriG Nanopublications**

This Skill does not summarize a paper as one blob. A compound conclusion must be
decomposed into separate claims when the parts can be verified independently.
Experimental conditions, comparison groups, quantitative values, hedges and
negative findings are preserved.

## 2. When to invoke this Skill

Invoke it when the user or platform asks for any of the following:

- Read a scientific paper, abstract, excerpt or structured document and extract its conclusions.
- Split a compound scientific statement into atomic claims.
- Identify subject, predicate, object, conditions, population, value, direction, polarity, modality and uncertainty.
- Bind claims to the smallest sufficient passage with page/section/character offsets.
- Check evidence sufficiency, claim-evidence consistency, provenance completeness, duplicates or contradictions.
- Export claims as structured JSON or RDF/TriG Nanopublications.
- Produce a review queue for ambiguous or unsupported claims.

Do **not** use it as a substitute for peer review, clinical judgement, safety
assessment, or a full systematic review. Do not use it to invent missing full text.

## 3. Inputs

Supported sources:

| Input | Requirement |
|---|---|
| `.md`, `.markdown`, `.txt` | UTF-8 text; headings improve section provenance. |
| `.json` | Document object with `text`, or a platform `case.json` with `case_id`, `output_contract`, `paper`/`materials` and `task`. |
| `.pdf` | Born-digital PDF with a text layer. Scanned PDFs need OCR or supplied text. |
| DOI / PMID | Identifier only. Without a configured retrieval service, return `unable_to_determine`; never invent content. |

Metadata may be supplied as JSON with any of: `title`, `authors` (array or string),
`year`, `venue`, `publisher`, `doi`, `pmid`, `version`, `publication_date`, `url`,
`retrieval_timestamp`, `source_file`, `_origins`, `verified_fields`.

The task instruction may be supplied with `--task` or `--task-file`. It narrows the
extraction objective but never overrides the source.

## 4. Required output contract

Every run writes to the output directory:

```text
output/
├── result.json
├── claims.json
├── evidence.json
├── provenance.json
├── validation_report.json
├── review_queue.json
├── report.md
├── manifest.json
└── nanopublications/
    ├── nanopub_<id>.trig
    └── ...
```

`result.json` has a stable schema (`schemas/result.schema.json`, schema version
`1.1.0`) with:

- `input_id`
- `case_id` when supplied or recovered from `case.json`
- `output_contract` and `contract_compliance` when a case declares them
- `task_status`: `success`, `partial`, `unable_to_determine` or `refused`
- `document`: title, authors, year, venue, DOI and provenance completeness
- `claims`: atomic claims with SPO fields, conditions, uncertainty, confidence and validation
- `evidence`: exact spans with offsets, page, section, relationship and support checks
- `nanopublications`: generated TriG files and structural validation status
- `validation`: status, issue list, counts and review queue
- `uncertainties`
- `processing`: Skill version, timestamps, duration and software versions

If an original case supplies an `output_contract`, V2 preserves `case_id` and copies
the matching result/claims/evidence/provenance/report artifacts to the declared paths.
`contract_compliance` records produced and missing artifacts; unknown contract fields
are never fabricated.

## 5. Installation

From the project root:

```bash
python -m pip install -r requirements.txt
python -m pip install -e .
```

`RDFLib` is required for valid TriG export. `PyMuPDF` is required only for PDF
input. `PyYAML` is required for configuration. If a dependency is unavailable, the
Skill reports the failure explicitly; it does not emit a fake RDF file.

## 6. Execution workflow for an Agent

### Step 1 — Identify the task boundary

Read the case input and task instruction. Determine:

- document type and title;
- whether full text is present;
- source metadata already supplied;
- the extraction objective;
- the required output fields and language;
- whether retrieval is genuinely available.

Do not infer full text from a title or DOI. If the source is missing, write a
`refused` or `unable_to_determine` result with a concrete reason.

### Step 2 — Provide atomic candidate claims (preferred)

The Agent's semantic reading is the high-quality front end. Save candidates as
`candidates.json`:

```json
{
  "task": "Extract claims about treatment effects.",
  "claims": [
    {
      "text": "Treatment A increased removal efficiency under the tested conditions.",
      "source_sentence": "Treatment A increased removal efficiency and reduced energy use under the tested conditions.",
      "claim_type": "experimental_observation",
      "subject": "Treatment A",
      "predicate": "increased",
      "object": "removal efficiency",
      "relation_id": "increases",
      "conditions": ["under the tested conditions"],
      "uncertainty": ["scope_limited_to_study"],
      "evidence": [{"quote": "Treatment A increased removal efficiency and reduced energy use under the tested conditions."}]
    }
  ]
}
```

Rules for candidate generation:

1. One independently verifiable proposition per claim.
2. Split distinct outcomes, distinct subjects, distinct comparisons and fact/interpretation mixtures. V2 also performs recursive conjunction/comma splitting, numeric paired-group splitting ("both older ... and younger ..."), and shared-predicate outcome-list splitting ("for cardiovascular ..., respiratory ..., as well as ...").
3. Do **not** split a comparison from its reference group, a result from its necessary condition, or a numerical result from its value and unit.
4. Preserve negative findings, null results, statistical qualifications, study scope, population, time and location.
5. Never turn `associated with` into `caused`.
6. Put the original-language source sentence in `source_sentence`; never translate it.
7. `evidence.quote` must be copied verbatim from the source when possible. A broad paragraph quote is acceptable as an input, but Claim2Nano will reduce it to a minimum sufficient source slice.
8. Use only controlled `claim_type` and `relation_id` values from `config/claim_types.yaml` and `config/relation_vocabulary.yaml`. If no relation fits, omit `relation_id` and let the claim be flagged for review.

If the Agent cannot produce candidates, run without `--candidates`; the deterministic
decomposer will propose conservative candidates and mark weak items for review.

### Step 3 — Run the pipeline

```bash
# Preferred: platform case.json is auto-detected, preserving case_id and contract
python -m claim2nano run \
  --input /input/case.json \
  --output /app/output \
  --candidates /app/work/candidates.json \
  --language en

# Or an explicit paper file
python -m claim2nano run \
  --input /input/paper.pdf \
  --output /app/output \
  --metadata /input/metadata.json \
  --task-file /input/task.md \
  --case-id CASE_ID \
  --language en
```

From a source checkout without installation:

```bash
python scripts/run_claim2nano.py run --input paper.md --output output
```

### Step 4 — Inspect the quality gates and repair

Read `validation_report.json` and `result.json.review_queue`. Before declaring the
task complete:

- Every exported claim must have a `direct_support` or `indirect_support` span.
- `locator_verified` must be `true` for every exported evidence span.
- Claims with `insufficient_evidence`, `invalid`, `needs_human_review`, or a contradiction must be repaired or clearly reported, never relabelled as verified.
- If the evidence says "associated", do not leave a causal claim without a causal source passage.
- If a claim covers multiple findings, split it and rerun.
- If metadata is missing, leave it null; never invent an author, year, DOI or version.

The fast repair loop is: edit `candidates.json` → rerun → inspect `validation_report.json` → repeat once. Do not repeatedly rerun without a concrete change.

### Step 5 — Return results

Return the output directory, with `result.json` as the primary machine-readable
result, `report.md` for human inspection, and the `nanopublications/*.trig` files.
State the task status and any unresolved review items. Do not claim more certainty
than the evidence supports.

## 7. Claim decomposition rules (summary)

Split when a sentence contains:

- multiple independently verifiable findings;
- distinct outcomes or measurements;
- separate experimental observations;
- different subjects or relationships;
- a factual result plus a separate interpretation.

Do not split when:

- a condition is necessary to preserve the result;
- a comparison and reference group form one finding;
- separating clauses would distort the scientific meaning;
- a qualifier is essential.

Preserve negative findings, conditional conclusions, uncertainty statements,
statistical qualifications, experimental boundaries and author interpretations.
A correlation is not causation. An experiment is not a universal law.

Full rules: `docs/CLAIM_DECOMPOSITION_RULES.md`.

## 8. Evidence alignment rules (summary)

- Prefer the smallest source span that still preserves subject, predicate, object,
  direction, value/unit and necessary conditions.
- Bind only exact source slices; character offsets must reproduce the evidence text.
- Do not bind a whole page or paragraph when a sentence is sufficient.
- Do not treat keyword overlap as support. The span must semantically support the claim.
- Record `direct_support`, `indirect_support`, `contradicts`, `contextual` or `insufficient`.
- If no sufficient evidence exists, leave the claim unsupported and flag it.
- Preserve the original evidence language; never auto-translate it.

Full rules: `docs/EVIDENCE_ALIGNMENT_RULES.md`.

## 9. Provenance rules

Record the source title, authors, year, venue, DOI/PMID/URL, version and source
checksum when available. Every field has a status:

`verified`, `user_supplied`, `inferred_from_document`, `missing` or `invalid`.

Missing metadata is null, not invented. Inferred values are explicitly labelled.
The source file checksum and the evidence quote SHA-256 make the evidence traceable
even when bibliographic metadata is incomplete.

## 10. Validation states

| State | Meaning |
|---|---|
| `valid` | All automated checks pass. |
| `valid_with_warnings` | Exportable with non-blocking qualifications. |
| `invalid` | A blocking structural, evidentiary or provenance check failed. |
| `insufficient_evidence` | No sufficient source span supports the claim. |
| `needs_human_review` | Ambiguity, contradiction or another reason requires adjudication. |

Every issue includes a code, severity, explanation and recommended action. Review
recommendations are collected in `review_queue`.

## 11. Nanopublication export

Each claim with direct/indirect evidence is exported as a TriG Nanopublication with
four named graphs: Head, assertion, provenance and publication information. The
assertion graph uses reified subject/predicate/object plus claim type, conditions,
value, direction and evidence associations. Provenance uses PROV-O and Dublin Core
Terms; evidence retains exact source offsets and SHA-256. The publication-info graph
carries creation time, Skill version, validation status and review status.

The project does **not** call ordinary JSON a Nanopublication. JSON is the internal
structured contract; TriG is the standards-aware RDF export. RDF syntax and graph
structure are validated with RDFLib. See `docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md`.

## 12. Error handling

| Situation | Behaviour |
|---|---|
| Missing file / unsupported type | `task_status=refused`, structured error, no invented claims. |
| DOI only / no retrieval | `task_status=unable_to_determine`, explains no content was read. |
| Scanned PDF without text layer | `partial`/`unable_to_determine` with OCR recommendation; never OCR silently. |
| No candidate claims | Deterministic candidates may be empty → `unable_to_determine`. |
| Missing RDFLib | JSON outputs still produced, `nanopublication_export_failed`, task `partial`; no fake TriG. |
| Provided quote not found | Closest source sentence recorded, `provided_quote_found=false`, relationship `insufficient`. |
| Quantitative mismatch | Evidence marked `contradicts`; claim invalid until reviewed. |
| Conflicting sources | Both claims preserved, conflict recorded, review required. |
| Duplicate claim | Duplicate flagged, exact duplicate excluded from RDF export, not silently merged across contexts. |

## 13. Known limitations

- Automated atomicity, evidence and confidence scores are heuristic quality signals, not calibrated probabilities. V2 raises local recall substantially but nested/outcome decomposition remains heuristic and can produce malformed wording for unusual syntax.
- Subject/predicate/object extraction is conservative and can under-identify complex relations.
- The deterministic fallback decomposer may under-split a sentence containing several findings; Agent-supplied candidates are preferred.
- Scanned PDFs require OCR; this Skill does not invent a text layer.
- The local benchmark uses public abstract excerpts and synthetic edge cases; it is not the official challenge evaluation.
- The Skill supports evidence verification, not scientific truth adjudication.

## 14. Minimal invocation example

```bash
python scripts/run_claim2nano.py run \
  --input examples/demo_paper.md \
  --metadata examples/demo_metadata.json \
  --output /tmp/claim2nano-demo
```

With an Agent candidate file:

```bash
python scripts/run_claim2nano.py run \
  --input examples/demo_paper.md \
  --metadata examples/demo_metadata.json \
  --candidates examples/demo_candidates.json \
  --output /tmp/claim2nano-demo \
  --case-id DEMO-001 \
  --language en
```

Validate the generated RDF and output inventory:

```bash
python -m claim2nano validate --output /tmp/claim2nano-demo
```

## 15. Files an Agent may need

- `config/claim_types.yaml` — claim-type vocabulary.
- `config/relation_vocabulary.yaml` — controlled predicates and Chinese/English synonyms.
- `config/validation_rules.yaml` — thresholds and weights.
- `schemas/result.schema.json` — stable result contract.
- `examples/EXAMPLE_CLAIMS.json` — 24 labelled development examples, not official cases.
- `docs/FIELD_DICTIONARY.md` — every field.
- `docs/CLAIM_DECOMPOSITION_RULES.md`, `docs/EVIDENCE_ALIGNMENT_RULES.md` — operating rules.
- `docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md` — vocabulary and RDF model.
- `docs/EVALUATION_AND_TEST_REPORT.md` — actual test/benchmark results and limitations.
