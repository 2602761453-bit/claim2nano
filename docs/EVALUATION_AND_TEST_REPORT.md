# Evaluation and Test Report

This document records **actual** local validation for Claim2Nano 1.0.0. It separates
what was tested, what was only implemented, and what was not evaluated. No official
platform score, official whiteboard result or human correction time is invented.

## 1. Environment

| Item | Actual value |
|---|---|
| Date | 2026-11-29 (Asia/Shanghai) |
| Python | 3.14.7 |
| pytest | 9.2.0 |
| RDFLib | 8.0.0a0 (local source checkout) |
| PyMuPDF | 2.2 |
| PyYAML | 6.0.4 |
| jsonschema | 4.26.0 |
| OS | Windows |

The locally tested RDFLib is an 8.0.0 alpha source build. The declared requirement is
`rdflib>=7,<9`; the RDF APIs used (`Dataset`, `URIRef`, `Literal`, TriG parse/serialize)
are stable across RDFLib 7 and 8. RDFLib 8 emits internal `ConjunctiveGraph` deprecation
warnings while parsing TriG; they do not affect validation results.

## 2. Test suite

Command:

```bash
cd claim2nano
python -m pytest
```

Recorded result:

```text
36 passed, 48 warnings in 4.84s
```

No test failed and none were skipped. All 48 warnings are RDFLib's internal
`ConjunctiveGraph` deprecation notice emitted during TriG parsing.

### Test coverage map

| Area | What is asserted |
|---|---|
| Configuration | 13 claim types, 19 relations, long-phrase precedence, Chinese synonyms, sentinel not matched |
| Text input | Markdown offsets reproduce source; section assignment; sentence splitting around decimals/abbreviations |
| JSON input | Text/metadata/task extraction |
| Identifier-only | DOI-only input returns no text, explicit limitation, no invention |
| PDF input | Page number, text layer, bbox, exact offsets (generated PDF fixture) |
| Decomposition | Compound findings split; noun coordination and comparisons not split; decimal point not multiple sentences |
| Classification | Causal vs correlational distinction; negative and quantitative claims; value/unit retention |
| Evidence | Minimum window trims a broad paragraph; missing quote marked insufficient; quantitative mismatch marked contradicting; unrelated evidence not direct |
| Provenance | Missing vs invalid DOI; no invented authors/year; completeness scoring |
| Duplicates/conflicts | Exact duplicate detection; contradiction detection; different nitrogen conditions preserved separately |
| RDF | Four named graphs; RDFLib parse; invalid TriG rejected; unsupported claim not exported |
| Pipeline | Demo success; required output files; schema validation; manifest inventory; DOI-only status; unsupported input refusal |
| CLI | `validate` exit 0; `run --strict` success |
| Examples | 24 examples present and labelled; all align to exact source evidence |
| Schema | Result schema is a valid Draft 2020-12 schema |

## 3. Metric definitions

The local benchmark is implemented in `benchmarks/run_benchmark.py`. It is a
**development instrument**, not the official evaluator.

| Metric | Calculation |
|---|---|
| Atomic Claim Precision | Matched predicted claims / all predicted claims. Matching uses lexical sequence similarity plus token recall; threshold 0.58. |
| Atomic Claim Recall | Matched gold claims / all gold claims. |
| Claim Completeness | Same as atomic claim recall for this fixture. |
| Evidence Precision | Matched claims whose selected span overlaps the gold evidence span by at least 50% of the shorter span and has direct/indirect support / all matched claims. |
| Evidence Recall | Gold claims with a matched claim whose evidence overlaps the gold span / all gold claims. |
| Evidence Localization Accuracy | Matched claims with `locator_verified=true` / all matched claims. |
| Claim-Evidence Consistency | Matched claims with direct/indirect evidence and no direction conflict / all matched claims. |
| Provenance Completeness | Mean weighted source metadata score from the pipeline. |
| RDF Serialization Validity | Generated TriG files with parse + four-graph structural validation / all generated TriG files. |
| Duplicate Detection Accuracy | Pair-level precision/recall on one synthetic expected duplicate pair. |
| Contradiction Detection Accuracy | Pair-level precision/recall on one synthetic expected contradiction pair. |
| Processing Time | Wall-clock pipeline time per document, including validation and RDF export. |
| Human Correction Time | **not_evaluated** — no controlled human session was conducted. |

Lexical matching is reproducible but is not a substitute for expert adjudication. The
fixtures and metric thresholds were authored for development, so the numbers should be
read as engineering diagnostics, not an official score.

## 4. Local benchmark results

Fixtures: 4 documents, 30 gold claims, 3 modes.

- `paragraph_baseline`: local general-summarizer strawman, one whole paragraph per claim and evidence span.
- `claim2nano_heuristic`: Skill fallback with no Agent candidate list.
- `claim2nano_oracle_text_upper_bound`: diagnostic only; fixture-authored atomic texts supplied without structured fields or evidence, to test alignment/validation/export.

| Metric | Paragraph baseline | Claim2Nano heuristic | Oracle-text diagnostic |
|---|---:|---:|---:|
| Predicted claims | 4 | 19 | 30 |
| Gold claims | 30 | 30 | 30 |
| Matched gold claims | 4 | 15 | 30 |
| Atomic claim precision | 1.000 | 0.790 | 1.000 |
| Atomic claim recall | 0.133 | 0.500 | 1.000 |
| Claim completeness | 0.133 | 0.500 | 1.000 |
| Evidence precision | 1.000 | 1.000 | 0.967 |
| Evidence recall | 0.133 | 0.500 | 0.967 |
| Claim-evidence consistency | 1.000 | 0.933 | 0.800 |
| Evidence localization accuracy | 1.000 | 1.000 | 1.000 |
| Mean atomicity score | 0.135 | 0.901 | 0.954 |
| Mean confidence | 0.808 | 0.861 | 0.812 |
| Provenance completeness | 0.668 | 0.668 | 0.668 |
| Mean evidence span (chars) | 745.5 | 152.7 | 143.1 |
| Valid nanopublications | 0 / 0 | 18 / 18 | 23 / 23 |
| RDF validity rate | 0.000 | 1.000 | 1.000 |
| Validation warnings | 7 | 15 | 38 |
| Review queue items | 4 | 7 | 13 |
| Mean processing seconds/document | 0.458 | 0.361 | 0.409 |
| Total processing seconds | 1.832 | 1.446 | 1.635 |

The paragraph baseline produces no valid nanopublication because whole paragraphs fail
the atomicity gate and are excluded from RDF export. The oracle-text diagnostic is not
an independent decomposition comparison; its high recall comes from supplied atomic
texts.

### Edge-case results (oracle-text run)

| Check | Expected | Detected | Precision | Recall |
|---|---:|---:|---:|---:|
| Duplicate pair (`edge-01` / `edge-06`) | 1 | 1 | 1.000 | 1.000 |
| Contradiction pair (`edge-01` / `edge-03`) | 1 | 1 | 1.000 | 1.000 |
| Deliberately unsupported claim (`edge-05`) | must be flagged | `invalid` | — | — |

Different nitrogen conditions (`edge-01` high vs `edge-04` low) were not merged or
treated as the same experiment.

## 5. Actual demo output

Command:

```bash
python scripts/run_claim2nano.py demo --output /tmp/claim2nano-demo
```

The demo produces 9 atomic claims, 9 evidence spans, 9 valid TriG nanopublications and
`task_status=success` / `validation.status=valid`. This is a bundled demonstration
fixture, not an official case.

## 6. What is implemented but not fully evaluated

- Chinese support is tested on 8 synthetic examples and vocabulary lookup; it has not
  been evaluated on a large expert-annotated Chinese corpus.
- PDF support is tested on a generated PDF; it has not been stress-tested on a broad
  multi-column journal corpus or scanned documents (OCR is explicitly not implemented).
- Confidence factors are implemented and documented; they are not statistically
  calibrated against human ratings.
- Duplicate/contradiction detection is tested on a single synthetic edge fixture;
  broader precision/recall is unknown.
- The Agent-assisted path is demonstrated with 9 ResNet candidates; official Agent
  runs were not available.

## 7. Not evaluated

- The official three fixed cases.
- Official baseline/whiteboard comparison.
- Human correction time and human localization time.
- Clinical/safety decision validity.
- Any claim of peer-reviewed scientific truth.

## 8. Reproduce

```bash
python -m pytest
python benchmarks/run_benchmark.py --fixtures benchmarks/fixtures.json --out benchmarks/results
python -m claim2nano validate --output examples/demo_output
```

The benchmark writes `benchmarks/results/actual_results.json` and
`benchmarks/results/BENCHMARK_RESULTS.md`.

## 9. Reusable evaluation question set

These are **development questions**, not official platform cases and not an official
answer key. They are reusable for regression testing or manual review. Each question
should be answered from the source, with an exact evidence span and provenance record.

| # | Question | Main checks |
|---:|---|---|
| Q1 | Which findings in the input are independently verifiable, and which are interpretations? | atomicity, claim type, no fact/interpretation mixing |
| Q2 | For each claim, what are the subject, predicate, object and direction? | SPO completeness and direction |
| Q3 | Which experimental conditions or population limits must stay attached to each claim? | qualifier preservation |
| Q4 | What is the smallest source passage that still supports each claim? | minimum sufficient evidence |
| Q5 | Can every evidence span be reproduced from page, section and character offsets? | localization and exact-slice check |
| Q6 | Which claims are quantitative, and does every number/unit appear in the evidence? | numeric preservation |
| Q7 | Which claims are associative only, and which are explicitly causal? | causal vs correlational |
| Q8 | Which claims are negative findings or null results, and what exactly was tested? | negative-finding integrity |
| Q9 | Are any claims duplicates, near-duplicates or contradictions, and do their conditions differ? | identity/context handling |
| Q10 | Which metadata fields are verified, user-supplied, inferred, missing or invalid? | provenance status |
| Q11 | Which claims require human review, and what specific action is needed? | review queue quality |
| Q12 | Is each exported RDF file a valid four-graph Nanopublication, not relabelled JSON? | RDF/structure validation |

Suggested pass conditions for a development run:

- every exported claim has direct or indirect evidence with `locator_verified=true`;
- every numeric claim preserves its reported values;
- no unsupported claim is exported as valid;
- contradictions are recorded rather than silently resolved;
- missing metadata remains missing/null;
- all generated TriG files parse and have four named graphs.

## 10. Known limitations

- Heuristic confidence is a quality signal, not calibrated probability.
- The deterministic decomposer under-extracts findings that share one sentence.
  Agent-supplied candidates are the preferred path.
- Lexical matching can overstate or understate semantic agreement.
- The local benchmark has only 30 gold claims and is development-authored.
- RDF validity is checked structurally, not against an external nanopublication
  validator service.
- Source text is never uploaded; evidence reproduction requires the original file.
