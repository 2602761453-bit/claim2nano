from __future__ import annotations

import json
from pathlib import Path

import pymupdf

from claim2nano.claim_decomposer import decompose_document
from claim2nano.claim_normalizer import (
    atomicity_score,
    build_claim,
    has_negative_cue,
    split_compound_sentence,
    split_outcome_lists,
    split_paired_groups,
)
from claim2nano.config import get_settings
from claim2nano.document_reader import read_document
from claim2nano.evidence_aligner import align_claim
from claim2nano.util import find_normalized_span, split_sentences


def _document(tmp_path: Path, text: str) -> dict:
    path = tmp_path / "paper.md"
    path.write_text(text, encoding="utf-8")
    return read_document(path)


def _alignment_setup(tmp_path: Path) -> tuple[dict, object]:
    text = (
        "## Results\n\n"
        "Treatment A increased removal efficiency by 18% under the tested conditions. "
        "Treatment A reduced operating energy consumption. "
        "No significant difference in mortality was observed between the groups."
    )
    path = tmp_path / "paper.md"
    path.write_text(text, encoding="utf-8")
    return read_document(path), get_settings()


# --- configuration ---------------------------------------------------------


def test_controlled_vocabularies_load() -> None:
    settings = get_settings()
    assert len(settings.vocabulary.claim_types) == 13
    assert len(settings.vocabulary.relations) >= 18
    assert "increases" in settings.vocabulary.relations
    assert settings.vocabulary.relations["causes"].causal is True
    assert "导致" in settings.vocabulary.relations["causes"].synonyms


def test_relation_mapping_prefers_long_phrases() -> None:
    settings = get_settings()
    relation, phrase, _ = settings.vocabulary.classify_relation(
        "Physical activity was associated with lower mortality."
    )
    assert relation is not None
    assert relation.id == "associated_with"
    assert "associated" in phrase.lower()


def test_unclassified_sentinel_is_not_matched_by_empty_synonyms() -> None:
    settings = get_settings()
    relation, _, _ = settings.vocabulary.classify_relation("The sample was stored in a freezer.")
    assert relation is not None
    assert relation.id == "has_property"
    assert settings.vocabulary.relations["unclassified_relationship"].synonyms == ()


# --- document reading ------------------------------------------------------


def test_markdown_offsets_reproduce_source(tmp_path: Path) -> None:
    path = tmp_path / "paper.md"
    text = "# A Title\n\n## Abstract\n\nFirst finding is here. Second finding is here.\n\n## Results\n\nTreatment A increased removal efficiency by 18%."
    path.write_text(text, encoding="utf-8")
    document = read_document(path)
    assert document["source_type"] == "markdown"
    assert document["text"] == text
    assert document["sentence_count"] >= 3
    for sentence in document["sentences"]:
        assert document["text"][sentence["start"] : sentence["end"]] == sentence["text"]
    results = [sentence for sentence in document["sentences"] if "Treatment A" in sentence["text"]]
    assert results and results[0]["section"] == "Results"


def test_json_input_and_metadata(tmp_path: Path) -> None:
    path = tmp_path / "input.json"
    path.write_text(
        json.dumps(
            {
                "text": "Treatment B reduced energy use by 12% under the tested conditions.",
                "metadata": {"title": "JSON fixture", "year": 2025, "authors": ["A. Author"]},
                "task": "Extract treatment effects.",
            }
        ),
        encoding="utf-8",
    )
    document = read_document(path)
    assert document["metadata_input"]["title"] == "JSON fixture"
    assert document["source_type"] == "json"
    assert document["task"] == "Extract treatment effects."


def test_identifier_only_does_not_invent_text(tmp_path: Path) -> None:
    path = tmp_path / "doi.txt"
    path.write_text("10.1234/example.2025.001", encoding="utf-8")
    document = read_document(path)
    assert document["doi_only"] is True
    assert document["text"] == ""
    assert document["limitations"]


def test_pdf_reader_preserves_page_and_text_layer(tmp_path: Path) -> None:
    path = tmp_path / "paper.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "A PDF Fixture")
    page.insert_text((72, 100), "Treatment C increased yield by 9% under field conditions.")
    pdf.save(path)
    pdf.close()
    document = read_document(path)
    assert document["source_type"] == "pdf"
    assert document["page_count"] == 1
    assert "Treatment C increased yield" in document["text"]
    sentence = next(item for item in document["sentences"] if "Treatment C" in item["text"])
    assert sentence["page"] == 1
    assert sentence["bbox"] is not None
    assert document["text"][sentence["start"] : sentence["end"]] == sentence["text"]


def test_sentence_split_handles_decimals_and_abbreviations() -> None:
    sentences = split_sentences("The dose was 3.57 mg/L, e.g. a low dose. It reduced growth by 12%.")
    assert len(sentences) == 2
    assert "3.57" in sentences[0]["text"]


def test_whitespace_normalized_span() -> None:
    text = "one two\nthree four"
    assert find_normalized_span(text, "one two three four") == (0, len(text))


# --- decomposition ---------------------------------------------------------


def test_compound_findings_split_with_shared_conditions(tmp_path: Path) -> None:
    settings = get_settings()
    document = _document(
        tmp_path,
        "## Results\n\nTreatment A increased removal efficiency and reduced operating energy consumption under the tested conditions.",
    )
    claims = decompose_document(document, settings)
    texts = [claim["text"] for claim in claims]
    assert len(texts) == 2
    assert any("increased removal efficiency" in text for text in texts)
    assert any("reduced operating energy consumption" in text for text in texts)
    assert all("under the tested conditions" in text for text in texts)
    source_sentence = next(sentence["text"] for sentence in document["sentences"] if "Treatment A" in sentence["text"])
    for text in texts:
        claim = build_claim({"text": text, "source_sentence": source_sentence}, document, settings, 0)
        assert claim["atomicity"]["score"] == 1.0


def test_noun_phrase_coordination_is_not_split() -> None:
    settings = get_settings()
    sentence = "The material removed lead and cadmium from the solution."
    assert split_compound_sentence(sentence, settings) == [sentence]


def test_comparison_is_not_incorrectly_split() -> None:
    settings = get_settings()
    sentence = "Material A improved adsorption capacity compared with Material B under the same conditions."
    assert len(split_compound_sentence(sentence, settings)) == 1


def test_decimal_point_is_not_multiple_sentences() -> None:
    settings = get_settings()
    result = atomicity_score("An ensemble achieves 3.57% error on the test set.", settings)
    assert result["score"] >= 0.8
    assert "multiple_sentences" not in result["penalties"]


def test_causal_and_correlational_are_not_confused(tmp_path: Path) -> None:
    settings = get_settings()
    document = _document(
        tmp_path,
        "## Results\n\nTreatment A was associated with lower mortality. Treatment B caused a reduction in mortality.",
    )
    sentence_a = next(sentence for sentence in document["sentences"] if "Treatment A" in sentence["text"])
    sentence_b = next(sentence for sentence in document["sentences"] if "Treatment B" in sentence["text"])
    claim_a = build_claim({"text": sentence_a["text"]}, document, settings, 0)
    claim_b = build_claim({"text": sentence_b["text"]}, document, settings, 1)
    assert claim_a["claim_type"] == "correlational_claim"
    assert claim_a["relation"]["causal"] is False
    assert claim_b["claim_type"] == "causal_claim"
    assert claim_b["relation"]["causal"] is True


def test_negative_and_quantitative_claims(tmp_path: Path) -> None:
    settings = get_settings()
    document = _document(
        tmp_path,
        "## Results\n\nTreatment X did not significantly affect root length. Treatment X increased biomass by 12% under nitrogen-limited conditions.",
    )
    negative = next(sentence for sentence in document["sentences"] if "did not" in sentence["text"])
    claim = build_claim({"text": negative["text"]}, document, settings, 0)
    assert claim["claim_type"] == "negative_finding"
    assert claim["predicate_id"] == "no_effect_on"
    quantitative = next(sentence for sentence in document["sentences"] if "12%" in sentence["text"])
    claim_q = build_claim({"text": quantitative["text"]}, document, settings, 1)
    assert claim_q["claim_type"] == "quantitative_result"
    assert claim_q["value"] == 12.0
    assert claim_q["unit"] == "%"
    assert claim_q["subject"] == "Treatment X"
    assert claim_q["object"] == "biomass"


def test_recursive_three_findings_are_split() -> None:
    settings = get_settings()
    sentence = (
        "Treatment A increased removal efficiency, reduced energy consumption, "
        "and lowered operating cost under the tested conditions."
    )
    parts = split_compound_sentence(sentence, settings)
    assert len(parts) >= 3
    assert all("under the tested conditions" in part for part in parts)


def test_paired_numeric_groups_are_split() -> None:
    sentence = (
        "PA was associated with lower all-cause mortality in both older "
        "(HR 0.75 (95% CI 0.67–0.84)) and younger individuals "
        "(HR 0.82 (95% CI 0.72–0.92)) (crude models)."
    )
    parts = split_paired_groups(sentence)
    assert len(parts) == 2
    assert all("PA was associated with lower all-cause mortality" in part for part in parts)
    assert any("older" in part for part in parts)
    assert any("younger" in part for part in parts)
    assert all("in crude models" in part for part in parts)


def test_shared_predicate_outcome_list_is_split() -> None:
    sentence = (
        "A separate protective effect of PA remained in fully adjusted models for "
        "cardiovascular (HR 0.78 (95% CI 0.66–0.92)) and respiratory "
        "(HR 0.45 (95% CI 0.32–0.63)) mortality, as well as all-cause mortality "
        "in the older age group (HR 0.74, 95%CI 0.66–0.83)."
    )
    parts = split_outcome_lists(sentence)
    assert len(parts) >= 3
    assert any("cardiovascular" in part for part in parts)
    assert any("respiratory" in part for part in parts)
    assert any("all-cause" in part for part in parts)


def test_chinese_negative_cue_matches_inside_cjk_text() -> None:
    assert has_negative_cue("研究未观察到材料 A 对斑马鱼胚胎的显著急性毒性。")
    assert has_negative_cue("两组之间无显著差异。")


def test_unique_claim_ids_for_duplicate_candidates(tmp_path: Path) -> None:
    settings = get_settings()
    document = _document(tmp_path, "Treatment X increased biomass by 12% under nitrogen-limited conditions.")
    raw = {"text": "Treatment X increased biomass by 12% under nitrogen-limited conditions."}
    first = build_claim(raw, document, settings, 0)
    second = build_claim(raw, document, settings, 1)
    assert first["claim_id"] != second["claim_id"]


# --- evidence alignment ----------------------------------------------------


def test_minimum_sufficient_evidence_trims_broad_paragraph_quote(tmp_path: Path) -> None:
    document, settings = _alignment_setup(tmp_path)
    paragraph = next(item["text"] for item in document["paragraphs"] if "Treatment A increased" in item["text"])
    raw = {
        "text": "Treatment A increased removal efficiency by 18% under the tested conditions.",
        "evidence": [{"quote": paragraph}],
    }
    claim = build_claim(raw, document, settings, 0)
    evidence, _ = align_claim(claim, document, settings)
    assert evidence
    item = evidence[0]
    assert item["relationship"] == "direct_support"
    assert item["locator_verified"] is True
    assert len(item["text"]) < len(paragraph)
    assert "increased removal efficiency" in item["text"]
    assert document["text"][item["char_start"] : item["char_end"]] == item["text"]


def test_missing_supplied_quote_is_marked_not_silently_accepted(tmp_path: Path) -> None:
    document, settings = _alignment_setup(tmp_path)
    raw = {
        "text": "Treatment A eliminated all mortality under the tested conditions.",
        "evidence": [{"quote": "Treatment A eliminated all mortality under the tested conditions."}],
    }
    claim = build_claim(raw, document, settings, 0)
    evidence, _ = align_claim(claim, document, settings)
    assert evidence
    assert evidence[0]["provided_quote_found"] is False
    assert evidence[0]["relationship"] == "insufficient"


def test_quantitative_mismatch_is_a_conflict(tmp_path: Path) -> None:
    document, settings = _alignment_setup(tmp_path)
    raw = {
        "text": "Treatment A increased removal efficiency by 25% under the tested conditions.",
        "evidence": [{"quote": "Treatment A increased removal efficiency by 18% under the tested conditions."}],
    }
    claim = build_claim(raw, document, settings, 0)
    evidence, _ = align_claim(claim, document, settings)
    assert evidence
    assert evidence[0]["relationship"] == "contradicts"
    assert evidence[0]["support"]["missing_numbers"] == ["25%"]


def test_no_relevant_evidence_is_not_bound_as_direct(tmp_path: Path) -> None:
    document, settings = _alignment_setup(tmp_path)
    claim = build_claim({"text": "The catalyst surface area was 500 m2/g."}, document, settings, 0)
    evidence, _ = align_claim(claim, document, settings)
    assert evidence
    assert evidence[0]["relationship"] in {"contextual", "insufficient"}


def test_locator_page_and_offsets(tmp_path: Path) -> None:
    document, settings = _alignment_setup(tmp_path)
    claim = build_claim({"text": "Treatment A reduced operating energy consumption."}, document, settings, 0)
    evidence, _ = align_claim(claim, document, settings)
    item = evidence[0]
    assert item["page"] == 1
    assert item["section"] == "Results"
    assert item["char_start"] >= 0
    assert item["char_end"] > item["char_start"]


# --- schemas ---------------------------------------------------------------


def test_result_schema_is_valid_json_schema() -> None:
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "schemas" / "result.schema.json").read_text(encoding="utf-8"))
    from jsonschema import Draft202012Validator

    Draft202012Validator.check_schema(schema)
    assert schema["$id"].endswith("schemas/result.schema.json")
