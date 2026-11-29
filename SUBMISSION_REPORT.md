# Claim2Nano — Final Submission Report

**Project:** Claim2Nano — Evidence-Grounded Scientific Nanopublication Generation Skill  
**Challenge reference:** `product-arena-09-0e8befd4`  
**Skill version:** 1.0.0  
**Schema version:** 1.0.0  
**Final GitHub repository:** https://github.com/2602761453-bit/claim2nano  
**Submission directory:** repository root (`.` in `GITHUB_URL.txt`)  
**Final archive:** `claim2nano_final.zip`

## 1. Project overview

Claim2Nano is an independently executable Agent Skill for the workflow:

**scientific literature → atomic claims → minimum sufficient evidence → provenance → quality validation → RDF/TriG Nanopublication export**

It is not a paper summarizer. Compound conclusions are decomposed into separately
verifiable claims; each exported claim is bound to an exact source slice with page,
section and character offsets; conditions, direction and quantitative values are
checked; missing metadata and unsupported claims are explicitly reported.

## 2. Implemented and tested features

- Input handling for Markdown, plain text, JSON, born-digital PDF and DOI/PMID-only
  identifiers, with explicit unresolved status rather than invented content.
- Offset-preserving document model with page, section, paragraph, sentence, PDF bbox
  and exact quote reproduction.
- Atomic decomposition of coordinated findings with subject/condition preservation;
  conservative no-split rules for noun coordination and comparisons.
- 13 controlled claim types, 19 controlled relations, English/Chinese synonyms, and
  explicit `unclassified_relationship` handling.
- SPO extraction with conditions, population, measurement, value/unit, direction,
  polarity, modality, uncertainty and language.
- Minimum sufficient evidence alignment with exact/normalized quote location,
  sentence-window reduction, support scoring, numeric preservation and direction checks.
- Evidence relationships: direct, indirect, contradicts, contextual, insufficient.
- Provenance with field-level status, weighted completeness, source SHA-256, quote
  SHA-256, and claim/evidence/source chains.
- Atomicity, evidence, qualifier, causal-overreach, metadata, duplicate, contradiction
  and RDF structural validation, with explicit statuses and review queue.
- RDFLib TriG export with four named graphs (Head, assertion, provenance, publication
  info), structural validation and per-file SHA-256.
- CLI: `run`, `validate`, `demo`, `vocabulary`; `--strict`, `--case-id`, `--language zh`.
- Outputs: `result.json`, `claims.json`, `evidence.json`, `provenance.json`,
  `validation_report.json`, `report.md`, `manifest.json`, `nanopublications/*.trig`.
- 24 labelled reusable examples: 8 ResNet abstract claims, 8 HUSK abstract claims,
  8 Chinese synthetic examples.
- 30-claim local benchmark with paragraph baseline, heuristic Skill mode and a
  diagnostic oracle-text mode; edge cases for duplicates, conflicts and unsupported claims.
- English and Chinese documentation, field dictionary, decomposition rules, evidence
  alignment rules, vocabulary/Nanopublication model and evaluation report.
- MIT license.

## 3. Actual test results

Command:

```bash
python -m pytest
```

Actual final run:

```text
36 passed, 48 warnings in 4.84s
```

Environment: Windows, Python 3.14.7, pytest 9.2.0, RDFLib 8.0.0a0 (local source build),
PyMuPDF 2.2, PyYAML 6.0.4, jsonschema 4.26.0.

No test failed; no test was skipped. All 48 warnings are RDFLib's internal
`ConjunctiveGraph` deprecation notice. Details are in
`docs/EVALUATION_AND_TEST_REPORT.md`.

## 4. Actual benchmark results (local development benchmark)

**This is not the official evaluation.** Fixtures are public abstract excerpts plus
clearly labelled synthetic documents; 30 gold claims; 4 documents.

| Metric | Paragraph baseline | Claim2Nano heuristic | Oracle-text diagnostic |
|---|---:|---:|---:|
| Atomic claim precision | 1.000 | 0.790 | 1.000 |
| Atomic claim recall | 0.133 | 0.500 | 1.000 |
| Evidence precision | 1.000 | 1.000 | 0.967 |
| Evidence recall | 0.133 | 0.500 | 0.967 |
| Claim-evidence consistency | 1.000 | 0.933 | 0.800 |
| Evidence localization accuracy | 1.000 | 1.000 | 1.000 |
| Mean atomicity | 0.135 | 0.901 | 0.954 |
| RDF serialization validity | 0.000 | 1.000 | 1.000 |
| Mean evidence span (chars) | 745.5 | 152.7 | 143.1 |
| Mean processing seconds/document | 0.458 | 0.361 | 0.409 |

Edge cases: duplicate pair precision/recall 1.0/1.0; contradiction pair
precision/recall 1.0/1.0; deliberately unsupported claim detected as `invalid`.
Official cases and human correction time are **not_evaluated**.

## 5. Implemented but not fully evaluated

- Chinese support is tested on 8 synthetic examples and vocabulary lookup; not on a
  large expert-annotated Chinese corpus.
- PDF support is tested on generated PDF and a born-digital abstract; no broad
  multi-column journal stress test and no OCR.
- Confidence factors are implemented/documented, not statistically calibrated.
- Duplicate/contradiction detection is tested on one synthetic edge fixture, not a
  broad corpus.
- Agent-assisted quality is demonstrated on 9 ResNet candidates; official Agent runs
  were unavailable.
- RDF is validated structurally with RDFLib; no external nanopublication validator
  service was called.

## 6. Planned but not implemented

- Automatic OCR for scanned PDFs.
- Cross-document evidence merging and systematic-review workflow.
- Statistically calibrated confidence from human ratings.
- Large expert-adjudicated benchmark.
- Live DOI/PMID retrieval service integration (the Skill explicitly refuses to invent
  content when retrieval is unavailable).

## 7. GitHub publication and public verification

- Repository: https://github.com/2602761453-bit/claim2nano
- Repository metadata: public (`private=false`), default branch `main`.
- Public raw files returned HTTP 200 without authentication:
  - `SKILL.md` (14,827 bytes)
  - `README.md` (13,846 bytes)
  - `README_zh.md` (9,776 bytes)
  - `SUBMISSION_REPORT.md` (8,512 bytes)
  - `src/claim2nano/pipeline.py` (27,677 bytes)
  - `tests/test_pipeline.py` (3,639 bytes)
- Public repository HTML returned HTTP 200 (307,730 bytes) via a direct GitHub page check.
- The repository contains actual source code, configuration, schemas, tests, examples,
  benchmark results and bilingual documentation.
- `GITHUB_URL.txt` contains the verified URL and `.`.
- The same URL appears near the top of `README.md`, `README_zh.md`, and this report.
- No API keys, passwords, personal data, private research documents, virtual
  environments, caches or `.deps` are part of the repository or final archive.

Verification was repeated against the immutable commit-SHA raw URLs after the final URL commit.

## 8. Known limitations

- Heuristic confidence is a quality indicator, not a calibrated probability.
- The deterministic fallback may under-extract multiple findings that share one
  sentence; Agent-supplied candidates are the preferred path.
- SPO extraction is conservative and flags ambiguity rather than forcing a relationship.
- Scanned PDFs need OCR or supplied text.
- Scientific correctness requires domain review; automated validation is not peer review.
- Local benchmark is not the official evaluation; official results cannot be generated
  locally.
- Chinese complex coordination benefits from Agent-provided decomposition.

## 9. Deliverable checklist

- [x] Complete Agent Skill (`SKILL.md`, valid YAML frontmatter).
- [x] Real implementation source code.
- [x] Configuration files and controlled vocabularies.
- [x] JSON schema.
- [x] Dependency files (`requirements.txt`, `pyproject.toml`).
- [x] English README and dedicated Chinese README.
- [x] Field dictionary.
- [x] Claim decomposition rules.
- [x] Evidence alignment rules.
- [x] Controlled vocabulary and Nanopublication export specification.
- [x] 24 reusable, clearly labelled example claims.
- [x] Test suite and actual test report.
- [x] Benchmark framework and actual local results.
- [x] Public GitHub repository verified.
- [x] Actual URL inserted into required files.
- [x] License and changelog.
- [x] Final ZIP generated from the final project state (see `claim2nano_final.zip`).

## 10. Final status

The Skill is functioning and independently executable from the repository. It produces
atomic claims, exact evidence spans, provenance, validation states and valid TriG
Nanopublications. Features that depend on unavailable official cases, human calibration
or OCR are explicitly labelled as not fully evaluated or not implemented rather than
reported as complete.
