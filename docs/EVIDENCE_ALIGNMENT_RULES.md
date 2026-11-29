# Evidence Alignment Rules

## 1. Principle

Every important scientific claim must be connected to an actual source passage. The
selected passage must be the smallest span that still preserves enough information
to verify the claim. Evidence is never synthesized or paraphrased in place of the
source text.

## 2. Evidence record requirements

Each evidence record contains:

- evidence ID;
- exact source text;
- document ID;
- page, section, paragraph ID and character offsets when available;
- PDF bounding box when available;
- figure/table label when relevant;
- evidence type;
- relationship (`direct_support`, `indirect_support`, `contradicts`, `contextual`, `insufficient`);
- support checks and confidence;
- extraction method;
- SHA-256 of the exact quote;
- `locator_verified=true` only if `document.text[char_start:char_end]` equals the quote.

## 3. Minimum sufficient evidence

The selected span must preserve:

1. **Semantic relevance** — it must address the same subject, predicate, object and outcome.
2. **Directness** — it should state the finding rather than merely discuss the topic.
3. **Completeness** — subject, direction, comparison and outcome must be present.
4. **Conditions** — experimental conditions, population and comparison group that
   are necessary to interpret the finding.
5. **Quantitative values** — every claim number (including units/percentages) must appear.
6. **Qualifiers** — “not significant”, “may”, “in the tested conditions”, intervals.
7. **Location accuracy** — offsets must resolve to the exact text.

Do not select a fragment so short that its scientific meaning becomes ambiguous.
Do not bind a whole abstract or page merely because it contains the claim.

## 4. Algorithm used by Claim2Nano

1. Build a sentence/paragraph/block index with absolute character offsets and page/section metadata.
2. If a quote is supplied, locate it exactly; if exact matching fails, normalize whitespace and try again.
3. If the quote is broad, score its sentences against the claim and select the smallest contiguous sentence window that preserves the claim's key content.
4. If no quote is supplied, score source sentences using:
   - key-token coverage (subject + predicate + object),
   - whole-claim token coverage,
   - predicate support,
   - numeric preservation,
   - a small length/context penalty.
5. Expand the window only when coverage or numeric preservation improves materially.
6. Compute support flags and assign the relationship.
7. Verify the exact slice and record the quote SHA-256.

## 5. Relationship states

| Relationship | Meaning | Exportable as support |
|---|---|---|
| `direct_support` | Exact span states the finding with sufficient coverage and no direction/number conflict. | Yes |
| `indirect_support` | Span supports the claim but omits some wording or qualifiers. | Yes, with review if warnings |
| `contradicts` | Direction or quantitative value conflicts with the claim. | No |
| `contextual` | Topically related but insufficient to verify. | No |
| `insufficient` | No sufficient supporting span found. | No |

Only direct/indirect evidence is exported as a supported assertion. Contextual and
insufficient records are retained for transparency and review.

## 5.1 V2 verbatim/containment fallback

If the claim is at least 30 characters and appears verbatim inside the evidence, or
the evidence appears inside the claim, or their normalized sequence similarity is at
least 0.85, V2 treats the relation as present and raises key coverage toward the
text coverage. This prevents exact source claims from being labelled `contextual`
solely because heuristic subject/object extraction missed a framing phrase such as
“This result” or a Chinese copular measurement. It does not bypass offset
verification, numeric preservation, direction checks or RDF validation.

## 6. Direct-support gate

The default gate is configurable in `config/validation_rules.yaml`:

- support score ≥ 0.62;
- predicate present;
- key coverage ≥ 0.38;
- no direction conflict;
- no missing claim numbers.

Numbers include percentages, decimals and units extracted from the claim. A missing
number is a conflict, not a minor warning, when the evidence has enough semantic
coverage to be comparable.

## 7. Supplied quotes that cannot be found

If a supplied quote cannot be located:

1. retain `provided_quote_found=false`;
2. record the closest source sentence only if it passes the fuzzy threshold;
3. force the relationship to `insufficient`;
4. emit `provided_quote_not_found` for review.

Do not silently attach the claim to a different sentence and call it direct support.

## 8. Conflicting evidence

Record a conflict when:

- claim direction is opposite to a comparable evidence passage;
- a claim's number is absent from a selected, otherwise relevant evidence span;
- two claims with the same subject/object and comparable conditions assert opposite effects;
- a causal claim's evidence contains only correlational language (causal overreach);
- different sections report incompatible values.

Preserve both records, record the conflict, and require human adjudication. Do not
silently choose a winner or merge contexts.

## 9. Insufficient evidence and refusal

Mark a claim unsupported when:

- no source text is available;
- no passage addresses the claim;
- the best passage only shares keywords;
- the source has only a DOI/title and no content;
- the PDF has no text layer.

A missing source is reported as `unable_to_determine` or `refused`, not filled with
invented evidence.

## 10. Language policy

Evidence is preserved verbatim in its original language. Never translate the
evidence field. A translated claim description may be generated in a user-selected
language, but it must be stored separately from the original evidence. The current
exporter preserves the source slice and the claim's original language tag.

## 11. Human review triggers

Review is required when:

- no direct/indirect evidence is found;
- a quote was not found;
- a quantitative value is missing from the span;
- direction is ambiguous;
- a causal claim rests on correlational language;
- the selected span is very short or very broad;
- provenance is incomplete;
- a duplicate or contradiction is flagged;
- the relationship is unmapped or ambiguous.

Review recommendations include a specific action in `review_queue`.

## 12. Reproducible localization

Given `result.json`:

1. take `char_start`, `char_end`;
2. open the source file identified by `source_sha256` and `source_file`;
3. extract `document.text[char_start:char_end]` from the normalized UTF-8 text;
4. compare with the evidence `text` and `quote_sha256`;
5. check the page and section.

The `validate` subcommand re-parses every TriG file and verifies basic output
integrity; exact source reproduction requires the original source file, which is
never uploaded by the Skill.
