# Controlled Vocabulary and Nanopublication Model

## 1. Scope

Claim2Nano V2 uses an internal JSON representation for atomic claims and a separate,
standards-aware RDF/TriG export. Ordinary JSON is never labelled as a Nanopublication.
The RDF export is validated by parsing it with RDFLib and checking the four required
named graphs.

## 2. Claim types

The authoritative definitions are in `config/claim_types.yaml`.

| ID | Definition | Typical cue |
|---|---|---|
| `experimental_observation` | Observation or measurement in a specified study. | observed, measured, found |
| `quantitative_result` | Finding centred on a numeric estimate, count, rate or interval. | %, HR, CI, p, value |
| `causal_claim` | Asserted production/prevention/change of one factor by another. | caused, led to, resulted in |
| `correlational_claim` | Statistical association without a causal assertion. | associated with, correlated |
| `methodological_claim` | Procedure, instrument, dataset, model or analysis claim. | used, measured, trained |
| `comparative_claim` | Comparison of groups, conditions, materials or methods. | compared with, higher than |
| `theoretical_claim` | Theory, model or general principle rather than direct observation. | theory, framework |
| `interpretive_claim` | Author's interpretation or explanation. | suggests, indicates |
| `negative_finding` | Effect/difference/association absent or not supported. | no significant, did not |
| `limitation` | Constraint on validity or generalizability. | limitation, cannot generalize |
| `hypothesis` | Proposed, testable explanation not asserted as established. | hypothesize, may be |
| `adverse_event` | Harmful, toxic or unintended effect. | toxicity, adverse, mortality |
| `practical_implication` | Application, policy or practice implication. | should, can be used |

Ambiguous classification is recorded rather than forced.

## 3. Controlled relations

The authoritative definitions and synonyms are in
`config/relation_vocabulary.yaml`. Relations include direction and a `causal` flag.

| Relation ID | Direction | Causal | Inverse |
|---|---|---|---|
| `increases` | increase | no | `decreases` |
| `decreases` | decrease | no | `increases` |
| `no_effect_on` | null | no | null |
| `associated_with` | null | no | null |
| `causes` | increase | yes | `prevents` |
| `prevents` | decrease | yes | `causes` |
| `improves` | increase | no | `worsens` |
| `worsens` | decrease | no | `improves` |
| `enables` | null | no | null |
| `requires` | null | no | null |
| `predicts` | null | no | null |
| `outperforms` | increase | no | `underperforms` |
| `underperforms` | decrease | no | `outperforms` |
| `has_property` | null | no | null |
| `achieves` | null | no | null |
| `reduces_risk_of` | decrease | no | `increases_risk_of` |
| `increases_risk_of` | increase | no | `reduces_risk_of` |
| `derived_from` | null | no | null |
| `includes` | null | no | null |
| `accounts_for` | null | no | null |
| `unclassified_relationship` | null | no | null |

Chinese synonyms are included for common relations, for example `增加/提高`,
`降低/减少`, `相关/关联`, `导致/引起`, `抑制`, `改善`, `优于/高于`, `低于`,
`无显著影响`, `达到`. Chinese tokenization in the aligner uses character bigrams.

A relation is assigned only when an explicit surface cue is present. Otherwise the
natural-language predicate is preserved and the claim is flagged
`unclassified_relationship` with a review recommendation.

## 4. JSON representation versus RDF

`result.json`, `claims.json` and `evidence.json` are the Skill's stable internal
contract. They are not RDF. The RDF export is in `nanopublications/*.trig`.

The RDF files use:

- `np:` `http://www.nanopub.org/nschema#`
- `npx:` `http://purl.org/nanopub/x/`
- `prov:` `http://www.w3.org/ns/prov#`
- `dct:` `http://purl.org/dc/terms/`
- `c2n:` the project vocabulary namespace under `https://github.com/2602761453-bit/claim2nano/vocab#`

Custom terms are explicitly defined by this project; they are not presented as an
existing external standard.

## 5. Nanopublication structure

Each TriG file has exactly four named graphs:

1. **Head** — links the nanopublication to assertion, provenance and publication info.
2. **Assertion** — the scientific claim and its evidence associations.
3. **Provenance** — source document, evidence derivation, activity and software.
4. **Publication information** — identifier, creation time, creator, Skill version,
   serialization, validation and review status.

Skeleton:

```trig
@prefix np: <http://www.nanopub.org/nschema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix c2n: <https://github.com/2602761453-bit/claim2nano/vocab#> .

<.../np/#Head> {
  <.../np> a np:Nanopublication ;
    np:hasAssertion <.../np/#assertion> ;
    np:hasProvenance <.../np/#provenance> ;
    np:hasPublicationInfo <.../np/#pubinfo> .
}

<.../np/#assertion> {
  <.../np/#assertion> a c2n:ScientificClaim ;
    c2n:claimText "Treatment A increased removal efficiency..." ;
    c2n:scientificRelation c2n:increases ;
    c2n:supportedBy <.../np/#evidence-ev-...> .
  <.../np/#evidence-ev-...> a c2n:EvidencePassage ;
    c2n:evidenceText "exact source passage" ;
    c2n:evidenceRelationship c2n:direct_support ;
    c2n:charStart 120 ;
    c2n:charEnd 210 .
}

<.../np/#provenance> {
  <.../np/#assertion> prov:wasDerivedFrom <https://doi.org/...> ;
    prov:wasGeneratedBy <.../np/#activity> .
}

<.../np/#pubinfo> {
  <.../np> dct:created "2026-01-01T00:00:00Z"^^<http://www.w3.org/2001/XMLSchema#dateTime> ;
    dct:creator <https://github.com/2602761453-bit/claim2nano> ;
    c2n:skillVersion "2.0.0" ;
    c2n:serialization "TriG" .
}
```

The actual exporter also emits `rdf:subject`, `rdf:predicate`, `rdf:object`, claim
type, conditions, value, direction, evidence offsets and SHA-256 checksums.

## 6. Structural validation

`validate_trig()` parses the TriG with RDFLib and checks:

- RDF parse succeeds;
- four non-empty named graphs exist;
- Head links assertion, provenance and publication info;
- Assertion contains reified subject/predicate/object;
- Provenance contains `prov:wasDerivedFrom` or `prov:wasGeneratedBy`;
- Publication info contains creation time and creator;
- the graph is not implausibly small.

All generated files in the demo and local benchmark pass these checks. If RDFLib is
missing, the pipeline does **not** emit a substitute `.trig`; it records
`nanopublication_export_failed` and sets the task to `partial`.

## 7. What is not claimed

- No claim of universal scientific truth.
- No claim of formal peer review.
- No claim that a DOI or metadata field was verified unless its status is `verified`.
- No claim that custom `c2n:` terms are part of an external standard.
- No claim that correlation is causation.
