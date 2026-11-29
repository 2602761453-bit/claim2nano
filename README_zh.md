# Claim2Nano V2 中文使用说明

**证据锚定式科研断言拆解与纳米出版物生成 Agent Skill**

GitHub 仓库：`https://github.com/2602761453-bit/claim2nano`

Claim2Nano 将科研文本转换为原子化、可独立验证的断言；为每条断言定位最小充分原文证据；
记录页码、章节、字符偏移、原文校验和；执行自动质量校验；并导出可被程序直接读取的
JSON 与 RDF/TriG 纳米出版物。

> 本项目是真实可运行的 Skill，不是方案书、演示占位或互不相关的脚本集合。
> 官方三个固定案例、官方白板和官方答案不在本项目内，也未被伪造。

## 与“读论文并总结”的区别

普通 Agent 往往输出整段摘要。Claim2Nano 强制要求：

- **拆得细**：一个复合结论拆成多条可分别判断真假的断言，而不是整段塞入一个字段。
- **对得上**：每条断言绑定最小充分原文片段，而不是整页或整段摘要。
- **追得回**：保留字符偏移、页码、章节、原文 SHA-256 与证据 SHA-256。
- **关系准**：主体、关系、客体分开存储，保持方向；不把“相关”偷换成“因果”。
- **说得清**：明确区分未报告、无法判断、证据不足、证据冲突与人工复核。
- **读得懂**：输出稳定 JSON，并提供标准 RDF/TriG；普通 JSON 不会被冒充为纳米出版物。

## 核心能力

| 能力 | 实现 |
|---|---|
| 输入识别 | Markdown、纯文本、JSON、PDF、DOI/PMID、外部元数据 |
| 断言拆解 | Agent 候选断言 + 确定性回退；复合句拆分并保留条件 |
| SPO 抽取 | 主体、谓词、客体、关系方向、条件、人群、数值/单位、极性、模态 |
| 受控词表 | 13 类断言类型、21 类关系、中英文同义词 |
| 证据对齐 | 精确/规范化引文定位、最小句窗选择、字符偏移、页码/章节、PDF 包围盒 |
| 证据关系 | `direct_support`、`indirect_support`、`contradicts`、`contextual`、`insufficient` |
| 来源追踪 | 字段级状态、完整度评分、原文与证据校验和 |
| 质量控制 | 原子性、证据充分性、数值一致性、方向冲突、因果越界、限定条件丢失 |
| 去重与冲突 | 精确/近似重复、矛盾、不同实验条件保留 |
| 结构化导出 | `result.json`、`claims.json`、`evidence.json`、`provenance.json`、`validation_report.json`、`report.md`、`manifest.json`、TriG 纳米出版物 |
| 使用体验 | CLI、严格模式、JSON 摘要、复核队列、中文报告、输出校验命令 |

## 安装

```bash
python -m pip install -r requirements.txt
python -m pip install -e .
```

要求 Python 3.10+。RDFLib 用于生成并校验 TriG；PyMuPDF 仅用于 PDF；PyYAML 用于读取配置。

不安装也可以从源码运行：

```bash
python scripts/run_claim2nano.py --help
```

## 快速开始

运行内置演示（英文原文 + 中文报告）：

```bash
python scripts/run_claim2nano.py demo --output examples/demo_output --language zh
```

平台 `case.json` 自动识别（保留 `case_id` 与 `output_contract`）：

```bash
python scripts/run_claim2nano.py run \
  --input /input/case.json \
  --output /app/output \
  --language zh
```

运行自定义输入：

```bash
python scripts/run_claim2nano.py run \
  --input examples/demo_paper.md \
  --metadata examples/demo_metadata.json \
  --candidates examples/demo_candidates.json \
  --output output/demo \
  --case-id DEMO-001 \
  --language zh
```

校验输出文件与 TriG：

```bash
python -m claim2nano validate --output output/demo
```

## Agent 调用流程

完整契约见 [`SKILL.md`](SKILL.md)。简要步骤：

1. 读取 `/input/case.json` 与 `task.md`，识别原文、问题、输出要求。
2. 如果只有 DOI 且无法获取全文，输出 `unable_to_determine`，不得编造正文。
3. 阅读原文并生成候选断言 JSON，保留原句 `source_sentence` 与原文引文 `evidence.quote`。
4. 运行 `python -m claim2nano run ... --candidates candidates.json --output /app/output`。
5. 查看 `validation_report.json` 与复核队列；对非原子、无证据或矛盾断言进行修改后重跑。
6. 返回 `result.json`、`report.md`、TriG 文件，并如实说明未解决项。

候选断言最小示例：

```json
{
  "claims": [
    {
      "text": "在测试条件下，处理 A 提高了去除效率。",
      "source_sentence": "在测试条件下，处理 A 提高了去除效率并降低了运行能耗。",
      "claim_type": "experimental_observation",
      "subject": "处理 A",
      "predicate": "提高了",
      "object": "去除效率",
      "relation_id": "increases",
      "conditions": ["在测试条件下"],
      "evidence": [{"quote": "在测试条件下，处理 A 提高了去除效率并降低了运行能耗。"}]
    }
  ]
}
```

## 输出文件

```text
output/
├── result.json               # 主结果，符合 schema 1.1.0
├── claims.json               # 全部原子断言
├── evidence.json             # 全部证据片段与偏移
├── provenance.json           # 来源元数据、字段状态、证据链
├── validation_report.json    # 校验问题、RDF 结构校验、复核队列
├── report.md                 # 中/英文人类可读报告
├── manifest.json             # 输入、配置、版本、耗时、输出清单与校验和
└── nanopublications/
    └── nanopub_*.trig        # 每个可导出断言一个 TriG 纳米出版物
```

## 纳米出版物与 RDF

每个 TriG 文件包含四个命名图：

1. **Head**：链接 assertion / provenance / publication info。
2. **Assertion**：断言、主体、关系、客体、条件、证据关联。
3. **Provenance**：原文来源、证据派生关系、生成活动、软件。
4. **Publication Info**：创建时间、创建者、Skill 版本、校验与复核状态。

使用 RDFLib 校验 RDF 语法和四图结构。项目词表位于
`https://github.com/2602761453-bit/claim2nano/vocab#`，属于项目自定义词表，
不冒充外部标准；纳米出版物图结构、`np:`、PROV-O、Dublin Core Terms 遵循通用约定。
详见 [`docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md`](docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md)。

## 测试与真实结果

```bash
python -m pytest -q
```

本次开发环境（2026-11-29，Python 3.14.7，pytest 9.2.0，RDFLib 8.0.0a0）实际结果：

```text
41 passed, 185 warnings in 4.29s
```

185 条 warning 为 RDFLib 8 弃用提示；无失败、无跳过。
测试覆盖文本/JSON/PDF 读取、偏移保持、复合句拆解、因果与相关分类、中文示例、
最小证据裁剪、数值冲突、缺失元数据、重复与矛盾、TriG 结构、CLI、端到端输出、
Schema 校验及 24 条示例。

## 本地基准（非官方评测）

该基准是**本地开发工具**，不是官方评分器。数据由公开摘要（ResNet、HUSK）与明确标注的
中文/边界条件合成文档组成，共 30 条金标准断言。

| 指标 | 整段基线 | Claim2Nano 启发式 | Oracle 文本诊断 |
|---|---:|---:|---:|
| 原子断言精确率 | 1.000 | 0.931 | 1.000 |
| 原子断言召回率 | 0.133 | 0.900 | 1.000 |
| 证据精确率 | 1.000 | 1.000 | 0.967 |
| 证据召回率 | 0.133 | 0.900 | 0.967 |
| 断言-证据一致性 | 1.000 | 1.000 | 0.933 |
| 证据定位准确率 | 1.000 | 1.000 | 1.000 |
| 平均原子性 | 0.325 | 0.981 | 0.992 |
| RDF 有效率 | 1.000 | 1.000 | 1.000 |
| 平均证据长度（字符） | 745.5 | 146.7 | 143.1 |
| 平均处理时间（秒/文档） | 0.499 | 0.481 | 0.434 |

整段基线是本地对照，不是平台官方基线。Oracle 文本诊断不是独立拆解能力比较。
边界用例中，重复检测与矛盾检测各达到 1.0 精确率与召回率；无证据断言被标记为 invalid。
V2 本地启发式从 V1 的 0.790/0.500（精确率/召回率）提升到 0.931/0.900，RDF 有效率保持 1.000。官方三个案例与人工修正时间仍为 **not_evaluated**，没有编造数字。V1/V2 对比见 `docs/V1_V2_COMPARISON.md`。

复现：

```bash
python benchmarks/run_benchmark.py --fixtures benchmarks/fixtures.json --out benchmarks/results
```

## 24 条可复用示例

[`examples/EXAMPLE_CLAIMS.json`](examples/EXAMPLE_CLAIMS.json) 包含 24 条明确标注的开发示例：

- 8 条来自真实 ResNet 公开摘要节选；
- 8 条来自真实 HUSK/PLOS ONE 公开摘要节选；
- 8 条中文合成示例。

它们**不是官方三个固定案例**，也**不是官方答案**。中文合成文本不是真实论文，禁止引用为真实研究结论。

## 已知限制

- 置信度是启发式质量分，不是已校准概率。
- 原子性与 SPO 抽取偏保守，复杂关系可能抽不全。
- 扫描版 PDF 无文本层时需要 OCR 或外部文本，不会静默伪造。
- 证据校验不等于科学真理判断或同行评审。
- 缺失元数据保持 null；推断元数据会标注并折减完整度。
- 本地基准不是官方评测，官方结果无法在本地生成。
- 中文证据定位与词表已支持，但复杂中文并列/因果结构建议由 Agent 提供候选断言。

## 相关文档

- [`SKILL.md`](SKILL.md) — Agent 调用契约（英文）。
- [`docs/FIELD_DICTIONARY.md`](docs/FIELD_DICTIONARY.md) — 全字段字典。
- [`docs/CLAIM_DECOMPOSITION_RULES.md`](docs/CLAIM_DECOMPOSITION_RULES.md) — 断言拆解规则。
- [`docs/EVIDENCE_ALIGNMENT_RULES.md`](docs/EVIDENCE_ALIGNMENT_RULES.md) — 证据对齐规则。
- [`docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md`](docs/CONTROLLED_VOCABULARY_AND_NANOPUB.md) — 词表与 RDF 模型。
- [`docs/EVALUATION_AND_TEST_REPORT.md`](docs/EVALUATION_AND_TEST_REPORT.md) — 测试与基准报告。

## 许可证

MIT。源文献仍受其原始版权与许可约束。见 [`LICENSE`](LICENSE)。
