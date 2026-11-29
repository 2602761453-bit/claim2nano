# Claim2Nano Local Benchmark Results

> Generated: 2026-11-29T13:33:16Z  
> Dataset: `claim2nano-local-benchmark-v1`  
> LOCAL development benchmark only; not the official three cases, not an official baseline, and not official answers.

## Fixtures

- Sources: 4
- Gold claims: 30
- Official three cases: **not evaluated** (not available in this environment).
- Human correction time: **not evaluated** (no controlled human session).

## Headline metrics

| Metric | Paragraph baseline | Claim2Nano heuristic | Oracle-text upper bound |
|---|---:|---:|---:|
| Atomic claim precision | 1.0 | 0.7895 | 1.0 |
| Atomic claim recall | 0.1333 | 0.5 | 1.0 |
| Claim completeness | 0.1333 | 0.5 | 1.0 |
| Evidence precision | 1.0 | 1.0 | 0.9667 |
| Evidence recall | 0.1333 | 0.5 | 0.9667 |
| Claim-evidence consistency | 1.0 | 0.9333 | 0.8 |
| Evidence localization accuracy | 1.0 | 1.0 | 1.0 |
| Mean atomicity score | 0.135 | 0.9011 | 0.954 |
| Provenance completeness | 0.6675 | 0.6675 | 0.6675 |
| RDF validity | 0.0 | 1.0 | 1.0 |
| Mean evidence span (chars) | 745.5 | 152.7 | 143.1 |
| Mean processing seconds/document | 0.458 | 0.361 | 0.409 |

## Edge cases (diagnostic oracle-text run)

- Duplicate detection: {'expected_pairs': 1, 'detected_pairs': 1, 'true_positives': 1, 'precision': 1.0, 'recall': 1.0}
- Contradiction detection: {'expected_pairs': 1, 'detected_pairs': 1, 'true_positives': 1, 'precision': 1.0, 'recall': 1.0}
- Unsupported-claim detection: {'gold_id': 'edge-05', 'extracted': True, 'validation_status': 'invalid', 'status': 'detected'}

## Interpretation

- The paragraph baseline deliberately treats a whole paragraph as one claim and one evidence span. It is a local strawman for a general summarizer, not the official platform baseline.
- The heuristic mode is the Skill's reproducible fallback without agent-supplied claims. It is expected to under-extract when several atomic findings share one sentence.
- The oracle-text mode uses fixture-authored atomic texts but supplies no structured fields and no evidence spans; it is a diagnostic upper bound for the alignment/validation/export path, not evidence of independent decomposition quality.
- Official fixed cases, official whiteboard results and human correction time are **not_evaluated**. No numbers are fabricated.

## Reproduce

```bash
python benchmarks/run_benchmark.py --fixtures benchmarks/fixtures.json --out benchmarks/results
```

Metric definitions are documented in `docs/EVALUATION.md`.
