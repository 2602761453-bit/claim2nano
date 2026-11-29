# Claim2Nano V2 Field Dictionary (schema 1.1.0)

This document defines every public output field. The machine-readable contract is
`schemas/result.schema.json`. `null` means **not available or not reported**; it is
not a placeholder for a guessed value. Arrays are empty when nothing is available.

## Top-level `result.json`

| Field | Type | Required | Description | Validation / example |
|---|---|---|---|---|
| `schema_version` | string | yes | Output schema version. | Must be `"1.1.0"`. |
| `input_id` | string | yes | Stable document identifier derived from DOI/title/checksum. | `"doc-5e0a3bd0c068"` |
| `case_id` | string or null | no | Caller/platform case identifier, preserved unchanged. | `"case-001"` |
| `output_contract` | object | no | Original case output contract, copied without inventing values. | `{"result":{"path":"result.json"}}` |
| `contract_compliance` | object | no | Produced/missing artifacts for the case contract. | `{"status":"complete"}` |
| `task_status` | enum | yes | Execution outcome. | `success`, `partial`, `unable_to_determine`, `refused` |
| `document` | object | yes | Document and metadata summary. | See below. |
| `claims` | array | yes | Atomic claim records. | `[]` if none. |
| `evidence` | array | yes | Exact source spans and support checks. | `[]` if none. |
| `nanopublications` | array | yes | Generated TriG records. | Empty only when nothing was exported. |
| `validation` | object | yes | Overall status, issues, counts and review queue. | `status` is required. |
| `uncertainties` | array | yes | Explicit uncertainty and review items. | Objects with `claim_id`, `type`, `value`, `reason`. |
| `review_queue` | array | no | Duplicated convenience view of claims needing human review. | Usually mirrors `validation.review_queue`. |
| `nanopublication_summary` | object | no | Counts, skipped items, serialization and validation summary. | — |
| `contract_compliance` | object | no | Case contract artifact mapping produced by V2. | — |
| `alignment_traces` | array | no | Per-claim record of how evidence was selected. | Diagnostic; no source content invented. |
| `processing` | object | yes | Version, timestamps, duration, options, software versions. | — |
| `provenance` | object | no | Compact source provenance summary. | Full record in `provenance.json`. |
| `error` | object or null | no | Structured failure reason. | `{"type": "...", "message": "..."}` |

## `document`

| Field | Type | Required | Description | Validation |
|---|---|---|---|---|
| `title` | string or null | yes | Document title. | Inferred only from an explicit heading; otherwise user-supplied. |
| `authors` | array of strings | yes | Author list. | Empty array when missing; never invented. |
| `year` | integer or null | yes | Publication year. | 1800–2100 if present. |
| `venue` | string or null | yes | Journal/conference/venue. | — |
| `doi` | string or null | yes | Normalized DOI without URL prefix. | Must match `10.\d{4,9}/...` if present. |
| `pmid` | string or null | yes | PubMed identifier. | Digits if present. |
| `publisher` | string or null | yes | Publisher. | — |
| `version` | string or null | yes | Source/version label. | Do not invent. |
| `publication_date` | string or null | yes | Reported publication date. | Preserve source representation. |
| `url` | string or null | yes | Document URL. | Must start with `http://` or `https://`. |
| `source_file` | string or null | yes | Input filename. | Verified local fact. |
| `source_sha256` | string or null | yes | SHA-256 of input bytes. | 64 lowercase hex characters. |
| `language` | string or null | yes | `en`, `zh`, `mixed`, `unknown`. | Script-ratio heuristic. |
| `page_count` | integer or null | yes | PDF page count; 1 for plain text. | — |
| `character_count` | integer or null | yes | Characters in normalized source text. | — |
| `metadata_origin` | string or null | yes | Overall metadata provenance class. | `verified`, `user_supplied`, `inferred_from_document`, mixed variants, `missing`. |
| `provenance_completeness` | number 0–1 or null | yes | Weighted completeness score. | See `provenance.json`. |
| `field_status` | object | no | Per-field status map. | `verified`, `user_supplied`, `inferred_from_document`, `missing`, `invalid`. |
| `invalid_metadata` | object | no | Present-but-invalid values. | Kept separate from missing values. |
| `source_type` | string or null | no | `markdown`, `text`, `json`, `pdf`, `identifier`. | — |
| `text_layer_available` | boolean or null | no | PDF text layer presence. | — |
| `input_limitations` | array of strings | no | Reader-level constraints. | Example: no OCR. |

## `claims[]`

| Field | Type | Required | Description | Validation |
|---|---|---|---|---|
| `claim_id` | string | yes | Deterministic `claim-<hex>` identifier. | Pattern `^claim-[0-9a-f]{8,}$`; unique within a run. |
| `text` | string | yes | Atomic claim, in the language selected for the claim description. | At least 15 characters; must not be a whole paragraph. |
| `source_sentence` | string or null | no | Original source sentence(s) from which the claim was derived. | Exact source text, not translated. |
| `claim_type` | enum | yes | Epistemic role. | One of the 13 controlled types. |
| `claim_type_definition` | string or null | no | Definition of the selected type. | From config. |
| `subject` | string or null | yes | Entity or intervention whose effect/property is asserted. | Must not be the measurement object by mistake. |
| `predicate` | string or null | yes | Natural-language predicate. | Preserve direction. |
| `predicate_id` | string | yes | Controlled relation identifier. | From `relation_vocabulary.yaml`. |
| `predicate_label` | string or null | no | Human-readable relation label. | — |
| `object` | string or null | yes | Entity, outcome or comparison target. | `not_reported` only when genuinely absent; triggers review. |
| `relation` | object | no | Relation id, label, direction, causal flag, definition. | `causal` must be true only for explicit causal relations. |
| `conditions` | array of strings | yes | Experimental/contextual conditions. | Preserve `under`, `at`, population, comparison and duration qualifiers. |
| `population` | string or null | no | Study population/material, when explicitly stated. | Do not infer. |
| `measurement` | string or null | no | Quantitative measurement phrase. | Example `3.57%`. |
| `value` | number or null | no | Numeric value, if reported. | Number, not a string. |
| `unit` | string or null | no | Unit, if reported. | Preserve `%`, `mg/L`, etc. |
| `direction` | string or null | no | Direction of effect. | `increase`, `decrease`, or null. |
| `temporal_scope` | string or null | no | Time scope explicitly in the claim. | — |
| `spatial_scope` | string or null | no | Location scope explicitly in the claim. | — |
| `polarity` | enum | yes | Positive or negative assertion. | `positive`, `negative`, `unknown`. |
| `modality` | string | yes | `reported`, `asserted`, `suggested`, `proposed`. | Preserve hedges. |
| `uncertainty` | array of strings | yes | Explicit uncertainty flags. | Examples: `hedged_modality`, `statistical_qualification`, `scope_limited_to_study`. |
| `original_language` | string | yes | Language of the claim text/source evidence. | `en`, `zh`, `mixed`, `unknown`. |
| `source_reference` | object | yes | Document id, page, section, paragraph, sentence, offset. | Can be null individually when unavailable. |
| `evidence_ids` | array of strings | yes | Evidence records supporting this claim. | Must point to existing evidence. |
| `atomicity` | object | yes | Score, is_atomic, word count, relation hits, penalties, method. | Score 0–1; below 0.60 is invalid, below 0.80 is warning. |
| `classification` | object | no | Whether type was supplied or derived, ambiguity, cues. | Ambiguity triggers review. |
| `confidence` | object | yes | Overall and factor scores plus interpretation and formula. | Overall 0–1; explicitly **not calibrated probability**. |
| `validation` | object | yes | Per-claim `status`, `reasons`, `issues`. | See validation states. |
| `review_required` | boolean | yes | Human adjudication recommended. | — |
| `review_reasons` | array of strings | no | Machine-readable reasons. | Example `non_atomic_claim`. |
| `duplicate` | object | no | `status`, `duplicate_of`, `similarity`. | Status: `unique`, `exact_duplicate`, `near_duplicate`. |
| `conflicts_with` | array of objects | no | Conflicting claim ids and conflict type. | Preserve both records. |
| `derivation` | object | no | Candidate method, source offset, decomposition rule. | — |
| `nanopublication_uri` | string or null | no | URI of exported nanopublication. | Only if exported. |
| `nanopublication_file` | string or null | no | Relative TriG filename. | Only if exported. |

## `evidence[]`

| Field | Type | Required | Description | Validation |
|---|---|---|---|---|
| `evidence_id` | string | yes | `ev-<hex>` identifier. | Pattern `^ev-[0-9a-f]{8,}$`. |
| `claim_ids` | array of strings | yes | Claims supported by this span. | At least one. |
| `text` | string | yes | Exact source slice. | Must equal `document.text[char_start:char_end]`. |
| `document_id` | string or null | yes | Source document id. | — |
| `page` | integer or null | yes | Page/PDF page number. | 1-based. |
| `section` | string or null | yes | Nearest heading. | E.g. `Abstract`, `Results`. |
| `paragraph_id` | string or null | yes | Paragraph/block identifier. | — |
| `char_start` | integer | yes | Inclusive source character offset. | ≥ 0. |
| `char_end` | integer | yes | Exclusive source character offset. | > `char_start`. |
| `bbox` | array of 4 numbers or null | yes | PDF bounding box `[x0,y0,x1,y1]`. | Present only for PDF blocks. |
| `figure_table` | string or null | yes | `Figure 1` / `Table 2` when detected. | — |
| `evidence_type` | string | yes | `text` or `figure_or_table_caption`. | — |
| `relationship` | enum | yes | `direct_support`, `indirect_support`, `contradicts`, `contextual`, `insufficient`. | Only direct/indirect are exportable as support. |
| `support` | object | yes | Key coverage, text coverage, predicate present, direction conflict, numeric preservation, missing numbers, causal overreach, support score. | All scores 0–1. |
| `confidence` | number | yes | Evidence-support score. | 0–1. |
| `extraction_method` | string | yes | How the span was located. | `provided_quote_exact`, `provided_quote_reduced_to_minimum_window`, `sentence_search`, `fuzzy_sentence_match`, etc. |
| `supplied_quote` | string or null | no | Original supplied quote. | Retained for audit. |
| `provided_quote_found` | boolean or null | no | Whether supplied quote was located. | `false` is a warning. |
| `quote_sha256` | string | yes | SHA-256 of exact evidence text. | 64 hex characters. |
| `locator_verified` | boolean | yes | Offsets reproduce the text. | Must be true for export. |
| `document_char_count` | integer | no | Source length at extraction time. | — |
| `note` | string | no | Human-readable support note. | — |

## `nanopublications[]`

| Field | Type | Description |
|---|---|---|
| `claim_id` | string | Claim exported. |
| `nanopub_id` | string | Stable `np-<hex>`. |
| `file` | string | Relative `nanopublications/*.trig`. |
| `nanopub_uri` | string | Nanopublication URI. |
| `triple_count` | integer | Triple count after parse. |
| `graph_count` | integer | Named graphs with triples; must be 4. |
| `validation_status` | string | `valid` or `invalid`. |
| `sha256` | string | SHA-256 of TriG file. |

## `validation`

| Field | Type | Description |
|---|---|---|
| `status` | enum | `valid`, `valid_with_warnings`, `invalid`, `insufficient_evidence`, `needs_human_review`, `unable_to_determine`. |
| `issues` | array | Issues with `code`, `severity`, `message`, `claim_ids`, `evidence_ids`, `action`, `details`. |
| `counts` | object | Claim/validation/review counts. |
| `review_queue` | array | Claims requiring human review with recommended action. |
| `provenance_completeness` | number | Source metadata completeness. |

## Provenance (`provenance.json`)

| Field | Type | Description |
|---|---|---|
| `source.fields` | object | Normalized bibliographic fields. |
| `source.field_status` | object | Per-field status (`verified`, `user_supplied`, `inferred_from_document`, `missing`, `invalid`). |
| `source.invalid_values` | object | Invalid supplied values, kept for audit. |
| `source.completeness.score` | number | Weighted completeness (0–1). |
| `source.completeness.band` | string | `high`, `moderate`, `low`, `very_low`. |
| `source.completeness.components` | array | Field weight, status, factor, value. |
| `chains[]` | array | Claim → source → evidence → extraction method chain. |
| `generation` | object | Timestamp, Skill, version, agent, retrieval mode. |
| `rights` | object | Source rights note; license is null/not_reported unless supplied. |

## `manifest.json`

| Field | Type | Description |
|---|---|---|
| `input` | object | Input path/checksum and metadata/candidate checksums. |
| `processing` | object | Timestamps, options, stages, software versions. |
| `execution_status` | string | Mirrors `task_status`. |
| `counts` | object | Claims, evidence, nanopublications. |
| `output_inventory` | array | Path, size and SHA-256 for every output except the manifest itself. |
| `failure` | object or null | Structured failure details. |

## Confidence scoring formula

The per-claim overall score is a weighted mean of seven factors:

```text
overall =
  0.15 * extraction
+ 0.15 * atomicity
+ 0.20 * evidence_relevance
+ 0.15 * evidence_completeness
+ 0.10 * localization
+ 0.10 * relationship
+ 0.15 * provenance
```

Definitions:

- `extraction`: candidate provenance and completeness of supplied structured fields.
- `atomicity`: the atomicity heuristic score.
- `evidence_relevance`: key-token coverage of the selected span.
- `evidence_completeness`: `0.5 * coverage + 0.3 * numeric_preservation + 0.2 * predicate_present`.
- `localization`: exact-offset verification and extraction-method quality.
- `relationship`: controlled-vocabulary mapping quality, reduced for conflict.
- `provenance`: weighted source metadata completeness.

Safety caps: no evidence → at most 0.35; contextual/insufficient evidence → at most
0.45; contradictory evidence → at most 0.25.

The overall score is explicitly labelled
`heuristic_quality_score_not_calibrated_probability`. It has not been calibrated
against human ratings and must not be interpreted as a probability of truth.

## Validation state rules

- `invalid`: at least one blocking error (non-atomic below 0.60, contradicted evidence, invalid offsets, causal overreach with correlational evidence, invalid metadata, failed RDF).
- `insufficient_evidence`: no direct/indirect evidence span for the claim.
- `needs_human_review`: ambiguity, unmapped relationship, duplicate, qualifier loss or another non-blocking review flag.
- `valid_with_warnings`: supported and exportable with non-blocking warnings.
- `valid`: all automated checks pass.

The absence of warnings is not proof of scientific truth.
