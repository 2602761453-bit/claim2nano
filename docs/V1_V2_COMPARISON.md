# Claim2Nano V1 → V2 Comparison

This document compares the frozen Claim2Nano 1.0.0 release with the V2 upgrade.
V2 was built from the V1 source tree; it is not a rewrite.

## 1. Version and scope

| Item | V1 | V2 |
|---|---|---|
| Skill version | 1.0.0 | **2.0.0** |
| Output schema | 1.0.0 | **1.1.0** (additive) |
| Source | `D:\dsh work\claim2nano` (frozen) | `D:\dsh work\claim2nano-v2` |
| Official platform score | **65.0 / 100** (attempt 126835) | pending submission |
| Test result | 36 passed, 48 warnings, 4.84s | **41 passed, 185 warnings, 4.29s** |
| Controlled relations | 19 | **21** |
| Local examples | 24 | 24 |
| Local benchmark gold claims | 30 | 30 |

V1 remains recoverable and unchanged. The V2 tree was seeded from the V1 release
files, then modified in place.

## 2. What changed in V2

### 2.1 Decomposition and recall

- Recursive splitting across `and`, `but`, `whereas`, `as well as`, and comma/
  semicolon-separated finding lists, with a bounded three-level split.
- Numeric paired-group decomposition: `both older (HR ...) and younger (HR ...)`
  becomes two claims while preserving the shared prefix and crude-model qualifier.
- Shared-predicate outcome-list decomposition:
  `remained in fully adjusted models for A (HR ...), B (HR ...), as well as C (HR ...)`
  becomes separate claims.
- Chinese quantitative/negative/comparative cues are recognized inside CJK text,
  not only at Latin word boundaries.
- Additional controlled relations (`includes`, `accounts_for`) and corrected
  direction handling for `associated with lower`, `all-cause`, and `cause-specific`.

### 2.2 Evidence alignment and consistency

- Verbatim/containment fallback: if a claim is reproduced nearly exactly in the
  selected evidence, it is treated as direct support even when heuristic SPO
  extraction is incomplete.
- Data-record linkage (`data were linked to a registry`) is no longer treated as a
  scientific association result.
- Exact-offset verification and RDF validation remain mandatory.

### 2.3 Official case contract

V2 auto-detects a platform `case.json` passed as `--input` and:

- preserves `case_id`;
- preserves `output_contract`;
- writes `contract_compliance` with produced/missing artifacts;
- copies result/claims/evidence/provenance/report to declared relative paths;
- writes a standalone `review_queue.json`.

Example:

```bash
python -m claim2nano run --input /input/case.json --output /app/output
```

Unknown contract fields are not fabricated.

## 3. Local benchmark comparison

Local benchmark: 4 documents, 30 gold claims, paragraph baseline + heuristic Skill
mode + diagnostic oracle-text mode. This is a development instrument, **not the
official evaluator**.

| Metric | V1 heuristic | V2 heuristic | Change |
|---|---:|---:|---:|
| Atomic claim precision | 0.790 | **0.931** | +0.141 |
| Atomic claim recall | 0.500 | **0.900** | +0.400 |
| Claim completeness | 0.500 | **0.900** | +0.400 |
| Evidence precision | 1.000 | **1.000** | 0 |
| Evidence recall | 0.500 | **0.900** | +0.400 |
| Evidence localization | 1.000 | **1.000** | 0 |
| Claim-evidence consistency | 0.933 | **1.000** | +0.067 |
| Mean atomicity | 0.901 | **0.981** | +0.080 |
| RDF validation | 1.000 | **1.000** | 0 |
| Valid nanopublications | 18/18 | **29/29** | +11 |
| Mean evidence span (chars) | 152.7 | **146.7** | −6.0 |
| Mean processing seconds/document | 0.361 | 0.481 | +0.120 |

V2 trades a modest amount of processing time for substantially more claims and
evidence coverage while retaining precision and RDF validity. The full V2 numbers
are in `benchmarks/results/actual_results.json` and `BENCHMARK_RESULTS.md`.

Edge fixtures:

| Check | V1 | V2 |
|---|---|---|
| Duplicate pair precision/recall | 1.0 / 1.0 | 1.0 / 1.0 |
| Contradiction pair precision/recall | 1.0 / 1.0 | 1.0 / 1.0 |
| Deliberately unsupported claim | detected invalid | detected invalid |

## 4. What did not change

- No hardcoded official answers or official cases.
- No benchmark result fabrication.
- Existing RDF/TriG four-graph structure and structural validation.
- Existing evidence-offset and quote-hash guarantees.
- Existing provenance status model and uncertainty reporting.
- Existing 24 labelled examples.
- Existing test command and public GitHub URL.

## 5. Known limitations after V2

- Decomposition is still heuristic; unusual nested syntax can produce awkward or
  over-specific claims. Human review remains required for ambiguous cases.
- Chinese support is tested primarily on the 8 synthetic examples and the local
  fixture, not a large expert-annotated Chinese corpus.
- Verbatim evidence fallback improves direct support but does not validate scientific
  truth.
- The V2 local benchmark is not the official evaluation. The official V2 result is
  recorded separately after submission.
- Dependency assumptions remain: PyYAML and RDFLib for full export; PyMuPDF for PDF.

## 6. Official status

- **V1 official:** 65.0/100, attempt 126835, scored.
- **V2 official:** pending the submission record in
  `D:\dsh work\claim2nano_submission_v2\FINAL_SUBMISSION_RECORD.md`.
