# Claim2Nano V2

**Evidence-grounded scientific claim decomposition and Nanopublication generation — an Agent Skill.**

GitHub repository: `https://github.com/2602761453-bit/claim2nano`

Claim2Nano converts scientific prose into atomic, independently verifiable claims,
binds every exported claim to an exact source span, records provenance and validation,
and exports standards-aware RDF/TriG Nanopublications. It is designed for reading
tasks where a summary is not enough: each conclusion must be traceable to the
smallest sufficient passage in the original source.

> This is a real, runnable Skill and library. It is not a proposal, a placeholder, or
> a collection of disconnected scripts. The three official platform cases and the
> official whiteboard are not included or imitated here.

## Why this is different from "read the paper and summarize"

A general-purpose agent often returns one paragraph, one bullet list or one claim
per section. Claim2Nano enforces:

- **Atomicity**: multiple findings become separate, independently verifiable claims.
- **Minimum sufficient evidence**: each claim is bound to an exact sentence/window,
  not a whole page or abstract.
- **Traceability**: character offsets, page, section, source SHA-256 and quote
  SHA-256 make every evidence slice reproducible.
- **Relationship direction**: subject/predicate/object are stored separately, and
  correlation is not silently turned into causation.
- **Explicit uncertainty**: hedges, missing metadata, conflicts, duplicates,
  insufficient evidence and review actions are recorded.
- **Machine-readable export**: valid JSON plus RDF/TriG, with the four named graphs
  of the Nanopublication model (Head, assertion, provenance, publication info).

## Core capabilities

| Capability | Implementation |
|---|---|
| Input identification | Markdown, text, JSON, PDF, DOI/PMID identifier, supplied metadata |
| Claim decomposition | Agent candidates plus deterministic fallback; compound-sentence splitting that preserves conditions |
| SPO extraction | Subject, predicate, object, relation direction, conditions, population, value/unit, polarity, modality |
| Controlled vocabulary | 13 claim types, 21 relation types, English and Chinese synonyms |
| Evidence alignment | Exact/normalized quote location, minimum sentence-window selection, char offsets, page/section, PDF bbox |
| Evidence relationships | `direct_support`, `indirect_support`, `contradicts`, `contextual`, `insufficient` |
| Provenance | Field-level status (`verified`, `user_supplied`, `inferred_from_document`, `missing`, `invalid`), completeness score, source/quote checksums |
| Quality control | Atomicity, evidence sufficiency, numeric preservation, direction check, causal-overreach check, qualifier check |
| Identity | Exact/near duplicate detection, contradiction detection, contextual separation |
| Export | `result.json`, `claims.json`, `evidence.json`, `provenance.json`, `validation_report.json`, `report.md`, `manifest.json`, TriG nanopublications |
| UX | CLI, strict mode, JSON summary, review queue, Chinese report option, validation command |

## Architecture

```text
claim2nano/
├── SKILL.md                     # Agent invocation contract
├── src/claim2nano/
│   ├── document_reader.py       # text/MD/JSON/PDF → offset-preserving model
│   ├── claim_decomposer.py      # deterministic candidate generation
│   ├── claim_normalizer.py      # SPO, types, conditions, atomicity
│   ├── evidence_aligner.py      # minimum sufficient evidence + support checks
│   ├── provenance_builder.py    # metadata status and provenance chains
│   ├── claim_validator.py       # validation states, confidence, review queue
│   ├── deduplicator.py          # duplicate / contradiction detection
│   ├── nanopub_exporter.py      # RDFLib TriG export + structural validation
│   ├── report_generator.py      # English/Chinese Markdown report
│   ├── pipeline.py              # orchestration and output contract
│   └── cli.py                   # run / validate / demo / vocabulary
├── config/                      # claim types, relations, thresholds
├── schemas/result.schema.json   # stable versioned output schema
├── examples/                    # demo + 24 labelled reusable examples
├── benchmarks/                  # fixtures, runner, actual results
├── tests/                       # pytest suite
└── docs/                        # field dictionary, rules, vocabulary, evaluation
```

## Requirements

- Python 3.10+ (tested with Python 3.14.7)
- PyYAML 6.x
- RDFLib 7.x/8.x (required for TriG)
- PyMuPDF (optional, PDF input)
- pytest + jsonschema (development/testing)

Install:

```bash
python -m pip install -r requirements.txt
python -m pip install -e .
```

Or run from a source checkout without installing:

```bash
python scripts/run_claim2nano.py --help
```

## Quick start

Run the bundled demonstration:

```bash
python scripts/run_claim2nano.py demo --output examples/demo_output
```

Or with explicit files:

```bash
# Platform case.json: preserves case_id and output_contract
python scripts/run_claim2nano.py run \
  --input /input/case.json \
  --output /app/output \
  --language en

# Explicit files
python scripts/run_claim2nano.py run \
  --input examples/demo_paper.md \
  --metadata examples/demo_metadata.json \
  --candidates examples/demo_candidates.json \
  --output output/demo \
  --case-id DEMO-001 \
  --language en
```

Inspect:

```text
output/demo/
├── result.json
├── claims.json
├── evidence.json
├── provenance.json
├── validation_report.json
├── report.md
├── manifest.json
└── nanopublications/nanopub_*.trig
```

Validate the generated RDF and required files:

```bash
python -m claim2nano validate --output output/demo
```

## Agent invocation

The complete invocation contract is in [`SKILL.md`](SKILL.md). In short:

1. Identify the source and task; never infer full text from a DOI.
2. Read the source and produce atomic candidate claims in `candidates.json`.
3. Run the pipeline with exact source sentences and, when possible, exact quotes.
4. Inspect `validation_report.json` and `review_queue`.
5. Repair any non-atomic, unsupported or contradictory candidates and rerun.
6. Return `result.json`, `report.md` and the TriG files with honest status.

Candidate input is ordinary JSON:

```json
{
  "claims": [
    {
      "text": "Treatment A increased removal efficiency under the tested conditions.",
      "source_sentence": "Treatment A increased removal efficiency and reduced energy consumption under the tested conditions.",
      "claim_type": "experimental_observation",
      "subject": "Treatment A",
      "predicate": "increased",
      "object": "removal efficiency",
      "relation_id": "increases",
      "conditions": ["under the tested conditions"],
      "evidence": [{"quote": "Treatment A increased removal efficiency and reduced energy consumption under the tested conditions."}]
    }
  ]
}
```

The Agent is responsible for the semantic reading. The Skill enforces the structure,
aligns exact evidence, validates the claim-evidence relationship, detects conflicts and
performs the RDF export. A deterministic fallback is available when no candidates are
provided.

## Output model

`result.json` follows `schemas/result.schema.json` (schema version `1.1.0`). Every claim
records:

- claim id, text, type, subject, predicate, object, relation;
- conditions, population, measurement, value, unit, direction;
- polarity, modality, uncertainty, original language;
- exact evidence ids and source reference;
- atomicity, heuristic confidence factors, validation status and review reasons.

Every evidence record records an exact source slice, character offsets, page/section,
bbox when available, relationship, support checks and quote SHA-256. Missing metadata
is null, never invented.

## Nanopublication export

Each exportable claim becomes one TriG file with four named graphs. RDFLib parses each
file and the exporter checks:

- four non-empty named graphs: Head, assertion, provenance, publication info;
- Head links to all three components;
- assertion contains reified subject/predicate/object;
- provenance contains a derivation/generation chain;
- publication info contains creation time and creator;
- the serialization parses as RDF.

The project vocabulary lives under
`https://github.com/2602761453-bit/claim2nano/vocab#`. It is a project-defined
vocabulary, not an external standard. The Nanopublication graph names, `np:` schema,
PROV-O and Dublin Core Terms follow established conventions. See
[`docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md`](docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md).

## Tests and actual results

Run from the repository root:

```bash
python -m pytest -q
```

Actual development run (2026-11-29, Python 3.14.7, pytest 9.2.0, RDFLib 8.0.0a0):

```text
41 passed, 185 warnings in 4.29s
```

The 185 warnings are RDFLib 8 deprecation notices; no test was skipped or failed. The test suite covers text/JSON/PDF reading, offset preservation,
compound splitting, causal vs correlational classification, Chinese examples, exact
evidence reduction, quantitative conflicts, missing metadata, duplicates,
contradictions, recursive/paired/outcome-list decomposition, case contract passthrough, TriG structure, CLI, end-to-end output, schema validation and all 24 reusable examples.

## Local benchmark

The benchmark is a **local development instrument**, not the official competition
evaluator. It uses public abstract excerpts (ResNet, HUSK) plus clearly labelled
synthetic Chinese and edge-case documents, 30 gold claims, and three conditions.

| Metric | Paragraph baseline | Claim2Nano heuristic | Oracle-text diagnostic |
|---|---:|---:|---:|
| Atomic claim precision | 1.000 | 0.931 | 1.000 |
| Atomic claim recall | 0.133 | 0.900 | 1.000 |
| Evidence precision | 1.000 | 1.000 | 0.967 |
| Evidence recall | 0.133 | 0.900 | 0.967 |
| Claim-evidence consistency | 1.000 | 1.000 | 0.933 |
| Evidence localization | 1.000 | 1.000 | 1.000 |
| Mean atomicity | 0.325 | 0.981 | 0.992 |
| RDF validity | 1.000 | 1.000 | 1.000 |
| Mean evidence span (chars) | 745.5 | 146.7 | 143.1 |
| Mean processing seconds/doc | 0.499 | 0.481 | 0.434 |

The paragraph baseline is a local strawman, not the platform's official baseline. The
oracle-text condition is a diagnostic upper bound for alignment/export, not an
independent decomposition comparison. Duplicate and contradiction detection each
scored precision 1.0 and recall 1.0 on their synthetic edge-case pair; unsupported-claim
detection flagged the deliberately absent claim as invalid. Official cases and human
correction time are **not evaluated**. V2 improved the local heuristic from 0.790/0.500 to 0.931/0.900 (precision/recall) while keeping RDF validity at 1.000. See [`docs/V1_V2_COMPARISON.md`](docs/V1_V2_COMPARISON.md).

Reproduce:

```bash
python benchmarks/run_benchmark.py --fixtures benchmarks/fixtures.json --out benchmarks/results
```

Full numbers and metric definitions:
[`docs/EVALUATION_AND_TEST_REPORT.md`](docs/EVALUATION_AND_TEST_REPORT.md).

## Reusable examples

[`examples/EXAMPLE_CLAIMS.json`](examples/EXAMPLE_CLAIMS.json) contains 24 clearly
labelled development examples: 8 from a real ResNet abstract, 8 from a real HUSK/PLOS
ONE abstract, and 8 Chinese synthetic examples. They are **not official challenge
cases** and **not precomputed official answers**. The Chinese synthetic source must
not be cited as a real study.

## Limitations

- Confidence is a heuristic quality score, not a calibrated probability.
- Atomicity and SPO extraction are conservative and can under-extract complex relations.
- Scanned PDFs without a text layer require OCR or supplied text.
- Evidence verification is not scientific truth adjudication or peer review.
- Missing metadata is explicitly null; inferred metadata is labelled and discounted.
- The local benchmark is not the official evaluation.
- The Skill's Chinese support covers retrieval and vocabulary; complex Chinese
  clause splitting benefits from Agent-supplied candidates.

See [`SKILL.md`](SKILL.md) and [`docs/`](docs/) for the full rules.

## Documentation

- [`SKILL.md`](SKILL.md) — Agent invocation contract.
- [`docs/FIELD_DICTIONARY.md`](docs/FIELD_DICTIONARY.md) — every output field.
- [`docs/CLAIM_DECOMPOSITION_RULES.md`](docs/CLAIM_DECOMPOSITION_RULES.md) — atomicity rules.
- [`docs/EVIDENCE_ALIGNMENT_RULES.md`](docs/EVIDENCE_ALIGNMENT_RULES.md) — evidence rules.
- [`docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md`](docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md) — vocabulary and RDF model.
- [`docs/EVALUATION_AND_TEST_REPORT.md`](docs/EVALUATION_AND_TEST_REPORT.md) — actual tests and benchmark.

## 中文说明

**项目定位：** 将科研文献拆解为原子化、可独立验证的断言，为每条断言绑定最小充分原文证据，保留来源与不确定性，并导出可被下游程序直接读取的 JSON 与 RDF/TriG 纳米出版物。

**核心流程：** 科研文献 → 原子断言 → 证据对齐 → 来源追踪 → 质量校验 → 纳米出版物导出。

**快速运行：**

```bash
python scripts/run_claim2nano.py demo --output examples/demo_output --language zh
```

**Agent 调用：** 先阅读原文并生成候选断言 JSON，再调用
`python -m claim2nano run --input 原文 --candidates 候选断言 --output 输出目录`。
完整调用契约见 [`SKILL.md`](SKILL.md)，中文完整说明见
[`README_zh.md`](README_zh.md)。

**重要说明：** 24 条示例仅用于开发与接口演示，不是官方三个固定案例，也不是官方答案。
中文合成示例不是真实论文，不可引用。

## License

MIT. Source documents remain subject to their original rights. See [`LICENSE`](LICENSE).
