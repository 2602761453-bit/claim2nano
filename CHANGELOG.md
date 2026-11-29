# Changelog

All notable changes to Claim2Nano are documented here. This project follows
semantic versioning for the Skill and output schema.

## [2.0.0] — 2026-11-30

### Added

- Recursive multi-connector and comma/semicolon decomposition for compound findings.
- Numeric paired-group splitting (`both older ... and younger ...`).
- Shared-predicate outcome-list splitting for constructions such as
  `for cardiovascular ..., respiratory ..., as well as ...`.
- Chinese negative-cue handling inside CJK text, Chinese comparative/numeric cues,
  and Chinese methodological/quantitative extraction.
- Verbatim/containment evidence fallback so exact source claims remain direct support
  even when heuristic SPO extraction is incomplete.
- Platform `case.json` auto-detection with `case_id`, `output_contract`, and
  `contract_compliance`; declared artifacts are copied to contract paths.
- `review_queue.json` as a standalone audit artifact.
- Controlled relations for `includes` and `accounts_for`; improved direction handling
  for `associated with lower` and hyphenated identifiers such as `all-cause`.
- V2 test coverage for recursive splits, paired groups, outcome lists, Chinese negative
  cues, and case-contract passthrough.

### Changed

- Local benchmark heuristic atomic precision improved from 0.790 to 0.931, atomic
  recall from 0.500 to 0.900, evidence recall from 0.500 to 0.900, and consistency
  from 0.933 to 1.000; RDF validity remained 1.000.
- Schema version advanced to 1.1.0; Skill version advanced to 2.0.0.
- `CAUSAL_CUES` no longer treats `cause of death` or similarly hyphenated
  identifiers as causal language.

### Fixed

- Recursive splitting no longer stops at an unsplittable noun-phrase conjunction.
- Chinese negative sentences are no longer dropped because of Latin word-boundary
  assumptions.
- Exact/verbatim claims are no longer marked contextual merely because SPO extraction
  was incomplete.
- Data-record linkage (“data were linked to a registry”) is no longer treated as a
  scientific association result.

## [1.0.0] — 2026-11-29

### Added

- Agent Skill contract (`SKILL.md`) with candidate-claim workflow, quality gates and
  failure handling.
- Input readers for Markdown, plain text, JSON, born-digital PDF and DOI/PMID-only
  inputs with explicit unresolved status.
- Character-offset-preserving document model with page, section, paragraph, sentence
  and PDF bounding-box metadata.
- Deterministic compound-sentence decomposition with condition preservation and
  conservative no-split rules.
- Controlled claim-type and relation vocabularies (13 claim types, 19 relations,
  English/Chinese synonyms) with explicit ambiguity flags.
- Subject-predicate-object extraction, conditions, population, measurement, value/unit,
  direction, polarity, modality, uncertainty and language detection.
- Minimum sufficient evidence alignment with exact/normalized quote location,
  sentence-window selection, numeric preservation and direction checks.
- Evidence relationships: direct, indirect, contradicts, contextual and insufficient.
- Provenance builder with field-level statuses, completeness scoring, source and quote
  checksums, and provenance chains.
- Atomicity, evidence sufficiency, qualifier preservation, causal overreach, duplicate
  and contradiction validation with explicit validation states and review queue.
- Heuristic confidence factors with documented weights and an explicit
  "not calibrated probability" interpretation.
- RDFLib TriG export with Head, assertion, provenance and publication-information
  graphs; structural validation of every generated file.
- Outputs: `result.json`, `claims.json`, `evidence.json`, `provenance.json`,
  `validation_report.json`, `report.md`, `manifest.json` and `nanopublications/*.trig`.
- CLI commands: `run`, `validate`, `demo`, `vocabulary`; strict mode, case id and
  Chinese report option.
- 24 reusable development examples (real ResNet and HUSK excerpts, Chinese synthetic
  fixtures), all labelled as non-official.
- 30-claim local benchmark with paragraph baseline, heuristic mode and diagnostic
  oracle-text mode; edge cases for duplicates, contradictions and unsupported claims.
- 36-test pytest suite covering reader, decomposition, alignment, validation, RDF
  export, CLI, schema, end-to-end pipeline and all examples.
- English and Chinese documentation, field dictionary, decomposition rules, evidence
  alignment rules, vocabulary/Nanopublication model and evaluation report.
- MIT license.

### Known limitations

- Confidence scores are heuristic, not calibrated.
- Deterministic decomposition can under-split complex sentences; Agent-supplied
  candidates are preferred.
- Scanned PDFs require OCR or supplied text.
- Official platform cases, official whiteboard results and human correction time are
  not available locally and are reported as `not_evaluated`.

## [Unreleased]

- Future work: cross-document evidence merging, calibrated confidence, OCR adapter,
  and a larger expert-adjudicated benchmark.
