# Claim2Nano V2 — Final Submission Report

**Project:** Claim2Nano — Evidence-Grounded Scientific Nanopublication Generation Skill  
**Version:** 2.0.0  
**Schema:** 1.1.0  
**Challenge:** `product-arena-09-0e8befd4` — 阅读14｜Nanopublication  
**GitHub:** https://github.com/2602761453-bit/claim2nano  
**V1 official score:** 65.0 / 100 (attempt 126835)  
**V2 official score:** pending submission  
**V2 archive:** `claim2nano_v2_final.zip`

## 1. What V2 changes

V2 is an in-place upgrade of the frozen V1 source, not a rewrite. It preserves the
existing RDF/TriG export, provenance model, evidence hashing and test suite, and adds:

- recursive multi-connector and comma/semicolon claim decomposition;
- numeric paired-group decomposition (`both older ... and younger ...`);
- shared-predicate outcome-list decomposition (`for cardiovascular ..., respiratory
  ..., as well as ...`);
- Chinese negative/comparative/quantitative cue recognition inside CJK text;
- verbatim/containment evidence support when heuristic SPO extraction is incomplete;
- platform `case.json` auto-detection preserving `case_id`, `output_contract` and
  `contract_compliance`;
- controlled relations `includes` and `accounts_for`, and corrected handling of
  `all-cause`/`cause-specific` and `associated with lower`;
- standalone `review_queue.json`.

## 2. Actual tests

Command:

```bash
cd claim2nano-v2
python -m pytest
```

Actual V2 result:

```text
41 passed, 185 warnings in 4.29s
```

V1: 36 passed, 48 warnings in 4.84s. The warnings are RDFLib 8 deprecation notices.
No test failed or was skipped.

## 3. Actual local benchmark — V1 vs V2

This is a local development benchmark, not the official evaluator and not the
official baseline. 4 documents, 30 gold claims, heuristic mode.

| Metric | V1 | V2 |
|---|---:|---:|
| Atomic claim precision | 0.790 | **0.931** |
| Atomic claim recall | 0.500 | **0.900** |
| Evidence precision | 1.000 | **1.000** |
| Evidence recall | 0.500 | **0.900** |
| Claim-evidence consistency | 0.933 | **1.000** |
| Evidence localization | 1.000 | **1.000** |
| Mean atomicity | 0.901 | **0.981** |
| RDF validity | 1.000 | **1.000** |
| Valid nanopublications | 18/18 | **29/29** |
| Mean evidence span (chars) | 152.7 | 146.7 |
| Mean processing seconds/document | 0.361 | 0.481 |

Edge fixture: duplicate and contradiction pair precision/recall 1.0/1.0; deliberately
unsupported claim detected as invalid.

The local benchmark does not predict the official score and is not presented as an
official result. Official V1 and V2 scores are recorded from the platform only.

## 4. Official submission status

V1 was scored by the platform at **65.0/100** (attempt 126835, `partial`, Harbor
worker, trace factor 1.0).

V2 is submitted separately. The official score, attempt ID and receipt evidence are
recorded in `../claim2nano_submission_v2/FINAL_SUBMISSION_RECORD.md` after the
platform returns them. No V2 score is claimed in advance.

## 5. Public GitHub repository

https://github.com/2602761453-bit/claim2nano

The repository is public and was verified without authentication. V2 retains
`GITHUB_URL.txt` at the submission root and the same URL in both READMEs.

## 6. Implemented but not fully evaluated

- Chinese support is tested on 8 synthetic examples and local fixtures; no large
  expert-annotated Chinese corpus.
- PDF support is tested on generated and born-digital PDFs; no broad multi-column
  stress test.
- Confidence remains heuristic, not calibrated.
- Duplicate/contradiction detection uses a small synthetic edge fixture.
- Official V2 cases and human correction time are evaluated only by the platform.

## 7. Planned but not implemented

- OCR for scanned PDFs.
- Live DOI/PMID retrieval.
- Cross-document evidence merging.
- Entity disambiguation.
- Statistical calibration of confidence.
- Large expert-adjudicated benchmark.

## 8. Known limitations

- Decomposition is heuristic and can produce awkward wording for unusual syntax.
- Verbatim evidence verification demonstrates support, not scientific truth.
- The local benchmark is development-authored.
- Full export requires PyYAML and RDFLib; PDF input requires PyMuPDF.
- Official V2 score is pending and must not be inferred from local numbers.

## 9. Final checklist

- [x] V1 frozen and preserved.
- [x] V2 source implements genuine recall/precision improvements.
- [x] Actual V2 tests executed: 41 passed.
- [x] Actual V1/V2 local benchmark comparison recorded.
- [x] Platform case-contract passthrough implemented.
- [x] RDF/TriG validity retained.
- [x] GitHub URL present and public.
- [x] V2 ZIP generated.
- [ ] V2 official submission recorded (pending the platform result).
