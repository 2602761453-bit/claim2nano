# Evaluation and Test Report — Claim2Nano V2

This report records **actual** local validation for Claim2Nano 2.0.0 and the
V1→V2 comparison. Official platform results are recorded separately in the
submission records. No official case result or score is invented here.

## 1. Environment

| Item | Actual value |
|---|---|
| Date | 2026-11-30 (Asia/Shanghai) |
| Python | 3.14.7 |
| pytest | 9.2.0 |
| RDFLib | 8.0.0a0 |
| PyMuPDF | 2.2 |
| PyYAML | 6.0.4 |
| jsonschema | 4.26.0 |
| OS | Windows |

## 2. Test suite

Command:

```bash
cd claim2nano-v2
python -m pytest
```

Actual V2 run:

```text
41 passed, 185 warnings in 4.29s
```

No test failed and none were skipped. The 185 warnings are RDFLib 8 internal
`ConjunctiveGraph`/`Dataset` deprecation notices; they do not affect validation.
V1 ran 36 tests with 48 warnings in 4.84s.

New V2 tests cover:

- recursive splitting of three coordinated findings;
- numeric paired-group decomposition (`both older ... and younger ...`);
- shared-predicate outcome-list decomposition;
- Chinese negative cues inside CJK text;
- platform `case.json` `case_id` and `output_contract` passthrough;
- exact/verbatim evidence support and all prior evidence tests.

## 3. Metric definitions

| Metric | Calculation |
|---|---|
| Atomic claim precision | Matched predicted claims / all predicted claims; lexical similarity plus token recall, threshold 0.58. |
| Atomic claim recall | Matched gold claims / all gold claims. |
| Evidence precision | Matched claims with selected span overlapping gold evidence by at least 50% and direct/indirect support / matched claims. |
| Evidence recall | Gold claims with a matched claim whose evidence overlaps / all gold claims. |
| Evidence localization accuracy | Matched claims with `locator_verified=true` / matched claims. |
| Claim-evidence consistency | Matched claims with direct/indirect evidence and no direction conflict / matched claims. |
| Provenance completeness | Mean weighted metadata score. |
| RDF validity | Generated TriG files passing parse + four-graph structural validation / generated files. |
| Duplicate/contradiction accuracy | Pair-level precision/recall on the synthetic edge fixture. |
| Processing time | Wall-clock pipeline duration. |
| Human correction time | **not_evaluated** — no controlled human session was conducted. |

## 4. Local benchmark — V1 vs V2

Fixtures: 4 documents, 30 gold claims, 3 modes. This is a local development
instrument, not the official evaluator and not the official baseline.

| Metric | V1 heuristic | V2 heuristic | V2 paragraph baseline | V2 oracle diagnostic |
|---|---:|---:|---:|---:|
| Predicted claims | 19 | **29** | 4 | 30 |
| Matched gold claims | 15 | **27** | 4 | 30 |
| Atomic precision | 0.790 | **0.931** | 1.000 | 1.000 |
| Atomic recall | 0.500 | **0.900** | 0.133 | 1.000 |
| Claim completeness | 0.500 | **0.900** | 0.133 | 1.000 |
| Evidence precision | 1.000 | **1.000** | 1.000 | 0.967 |
| Evidence recall | 0.500 | **0.900** | 0.133 | 0.967 |
| Claim-evidence consistency | 0.933 | **1.000** | 1.000 | 0.933 |
| Evidence localization | 1.000 | **1.000** | 1.000 | 1.000 |
| Mean atomicity | 0.901 | **0.981** | 0.325 | 0.992 |
| RDF validity | 1.000 | **1.000** | 1.000 | 1.000 |
| Valid nanopublications | 18/18 | **29/29** | 2/2 | 27/27 |
| Mean evidence span (chars) | 152.7 | **146.7** | 745.5 | 143.1 |
| Mean processing seconds/document | 0.361 | 0.481 | 0.499 | 0.434 |

V2 raises atomic recall (0.500 → 0.900) and evidence recall (0.500 → 0.900) while
improving precision (0.790 → 0.931), consistency (0.933 → 1.000), atomicity
(0.901 → 0.981), and retaining RDF validity 1.000. Processing time increases
modestly because substantially more claims and evidence spans are produced.

Edge fixture: duplicate precision/recall 1.0/1.0; contradiction precision/recall
1.0/1.0; deliberately unsupported claim detected as `invalid`.

## 5. What is implemented but not fully evaluated

- Chinese support: 8 synthetic examples and local fixture coverage; no large
  expert-annotated Chinese corpus.
- PDF: tested on generated and born-digital PDFs; no broad multi-column stress test.
- Confidence is heuristic, not calibrated.
- Duplicate/contradiction detection has one synthetic pair fixture.
- Official fixed cases, official baseline, and human correction time are
  **not_evaluated**.
- RDF is structurally validated with RDFLib; no external nanopublication validator.

## 6. Reproduce

```bash
python -m pytest
python benchmarks/run_benchmark.py --fixtures benchmarks/fixtures.json --out benchmarks/results
python -m claim2nano validate --output examples/demo_output
```

The benchmark writes `benchmarks/results/actual_results.json` and
`BENCHMARK_RESULTS.md`. The V1→V2 comparison is in `docs/V1_V2_COMPARISON.md`.

## 7. Known limitations

- Decomposition remains heuristic and can produce awkward wording for unusual syntax.
- The local benchmark is development-authored, not the official three cases.
- Verbatim evidence fallback demonstrates support, not scientific truth.
- V2 requires PyYAML/RDFLib for full export and PyMuPDF for PDF input.
- Official V2 score is recorded only after platform evaluation.
