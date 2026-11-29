# Claim Decomposition Rules

## 1. Definition of an atomic claim

An atomic claim is a scientific proposition that can be judged true or false on its
own, given its stated context. It has one subject, one relationship and one object
or outcome, plus the qualifiers needed to preserve its meaning.

Atomic does **not** mean short. A claim may be long if every element is necessary to
preserve one finding.

## 2. Split rules

Split a sentence when it contains:

1. **Multiple independently verifiable findings.**  
   “Treatment A increased removal efficiency and reduced energy consumption under
   the tested conditions.” → two claims, both retaining the condition.
2. **Distinct outcomes** measured in the same experiment.  
   “The intervention lowered blood pressure and improved sleep quality.”
3. **Separate observations** at different sites, times or populations.  
   “The effect was significant in adults but not in children.”
4. **Different subjects or relationships.**  
   “Material A adsorbed lead, whereas Material B adsorbed cadmium.”
5. **A factual result and a separate interpretation.**  
   Observation: “Residual networks achieved 3.57% error.”  
   Interpretation: “This suggests that depth is the main driver.”
6. **A result and a separate limitation.**  
   “The treatment increased yield, but the trial was small and single-site.”
7. **A causal claim and a correlational claim** presented together. Split them; do
   not silently upgrade the association.

## 3. Do-not-split rules

Do not split when:

- a condition is necessary for the result (“under nitrogen-limited conditions”);
- a comparison and its reference group form one finding (“A was higher than B”);
- a value and its unit would be separated from the outcome;
- a statistical interval belongs to the estimate (`HR 0.75, 95% CI 0.67–0.84`);
- separating a qualifier would make the claim broader than the source;
- the sentence expresses one finding with a compound subject/object
  (“removal of lead and cadmium” is one adsorption outcome unless the study
  reports separate outcomes).

## 4. Preserve scientific qualifiers

Every extracted claim should retain, when present:

- experimental conditions (`pH 7`, `25°C`, `under field conditions`);
- population or material;
- comparison group;
- dose, duration and time point;
- measurement method;
- statistical qualification (`p`, confidence interval, “not significant”);
- study design limitation;
- hedges (`may`, `suggests`, `associated with`);
- author interpretation versus observed result.

If a condition appears in the source sentence but not in the claim, the validator
emits `qualifier_not_preserved`.

## 5. Negative findings

Negative findings are first-class claims. Preserve:

- what was tested;
- what was measured;
- the conditions;
- whether the result was “no significant difference”, “not detected”, or simply
  not reported.

“No evidence of effect” is not the same as “evidence of no effect”. Use
`negative_finding` and record the uncertainty explicitly.

## 6. Causal versus correlational language

| Source language | Allowed claim type | Forbidden upgrade |
|---|---|---|
| `associated with`, `correlated with`, `related to` | `correlational_claim` | `causes` |
| `caused`, `led to`, `resulted in` with an explicit causal design/passage | `causal_claim` | universal causation |
| `may cause`, `could lead to` | `hypothesis` or `causal_claim` with hedged modality | asserted fact |
| `increased X` in a controlled experiment | often `experimental_observation` or `causal_claim` only if the design supports it | “X is the cause of Y in all settings” |

The validator flags `causal_overreach` when a causal relation is asserted but the
selected evidence contains only correlational language. A correlation must not be
silently converted.

## 7. Quantitative claims

Keep the estimate, unit, comparison, interval and conditions together. Example:

- Subject: physical activity
- Predicate: `remained associated with lower`
- Object: all-cause mortality in the older age group
- Value: 0.74 (hazard ratio)
- Conditions: fully adjusted model; 95% CI 0.66–0.83

Do not strip the interval or the model adjustment from the claim. The evidence
validator requires every number in the claim to appear in the selected span.

## 8. Duplicate and repeated findings

- Exact duplicates in the same context are flagged and excluded from RDF export,
  but retained in `claims.json` for audit.
- Near duplicates are flagged, not merged, when wording differs.
- Do not merge claims that differ in conditions, population, materials,
  measurement method, comparison group, time period or statistical adjustment.
- Repeated abstract/main-text findings keep their separate provenance; the
  duplicate marker identifies the relationship.

## 8.1 V2 recursive and outcome-list decomposition

V2 adds three deterministic decompositions on top of the V1 rules:

1. **Recursive coordination** — `and`, `but`, `while`, `whereas`, `as well as`,
   comma-separated findings and semicolon-separated findings are split up to three
   levels. A coordinator is ignored when its two sides do not both contain a result
   cue; noun-phrase coordination remains intact.
2. **Numeric paired groups** — a construction such as
   `both older (HR 0.75 ...) and younger (HR 0.82 ...)` becomes two claims with the
   shared prefix and the study-level qualifier retained.
3. **Shared-predicate outcome lists** — a construction such as
   `remained in fully adjusted models for cardiovascular (...), respiratory (...),
   as well as all-cause mortality (...)` becomes one claim per outcome.

Chinese negative cues (`未观察到`, `未发现`, `无显著`, ...) are recognized inside
continuous CJK text, not only at Latin word boundaries. Chinese numeric/comparative
sentences are also promoted as quantitative candidates.

These rules improve recall but remain heuristics. Unusual syntax may still require
human review; V2 prefers awkward but explicit wording over silent omission.

## 9. Worked example

Source:

> Treatment A increased removal efficiency and reduced operating energy consumption
> under the tested conditions.

Claims:

1. `Treatment A increased removal efficiency under the tested conditions.`
   - type: `experimental_observation`
   - relation: `increases`
   - conditions: `["under the tested conditions"]`
   - evidence: exact sentence, minimum window
2. `Treatment A reduced operating energy consumption under the tested conditions.`
   - type: `experimental_observation`
   - relation: `decreases`
   - conditions: `["under the tested conditions"]`
   - evidence: exact sentence, minimum window

Both retain the condition because removing it would overgeneralize the result.
The two claims are exported as separate assertions; they are not merged merely
because they share a subject and source sentence.

## 10. Agent checklist

- [ ] Does each claim contain one verifiable proposition?
- [ ] Are all conditions and limitations preserved?
- [ ] Is the subject the entity acted on or the entity acting? Is direction correct?
- [ ] Is the object distinct from the measurement?
- [ ] Are numbers, units and intervals intact?
- [ ] Is causal language supported by causal evidence?
- [ ] Are negative and hedged findings intact?
- [ ] Is the evidence an exact source slice?
- [ ] Are duplicates/conflicts flagged rather than silently resolved?
