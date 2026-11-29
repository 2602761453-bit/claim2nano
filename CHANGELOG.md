# Changelog

All notable changes to Claim2Nano are documented here. This project follows
semantic versioning for the Skill and output schema.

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
