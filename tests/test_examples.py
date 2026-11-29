from __future__ import annotations

import json
from pathlib import Path

from claim2nano.claim_normalizer import build_claim
from claim2nano.config import get_settings
from claim2nano.document_reader import read_document
from claim2nano.evidence_aligner import align_claim

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "EXAMPLE_CLAIMS.json"


def test_twenty_four_examples_are_present_and_labeled() -> None:
    payload = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    assert "NOT official" in payload["label"]
    assert len(payload["examples"]) >= 20
    assert len(payload["examples"]) == 24
    ids = [item["example_id"] for item in payload["examples"]]
    assert len(ids) == len(set(ids))
    languages = {item["source_id"] for item in payload["examples"]}
    assert "zh-synthetic" in languages
    assert any(item["source_id"] == "resnet" for item in payload["examples"])


def test_all_examples_align_to_exact_source_evidence(tmp_path: Path) -> None:
    payload = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    settings = get_settings()
    sources = {source["source_id"]: source for source in payload["sources"]}
    documents = {}
    for source_id, source in sources.items():
        path = tmp_path / f"{source_id}.md"
        path.write_text(source["text"], encoding="utf-8")
        metadata = {key: source.get(key) for key in ("title", "authors", "year", "venue", "doi", "url")}
        documents[source_id] = read_document(path, metadata=metadata)
    failures = []
    for index, example in enumerate(payload["examples"]):
        source = sources[example["source_id"]]
        document = documents[example["source_id"]]
        raw = dict(example["claim"])
        raw["source_sentence"] = example["evidence_quote"]
        raw["evidence"] = [{"quote": example["evidence_quote"]}]
        claim = build_claim(raw, document, settings, index)
        evidence, trace = align_claim(claim, document, settings)
        direct = [item for item in evidence if item["relationship"] in {"direct_support", "indirect_support"}]
        if not direct:
            failures.append((example["example_id"], claim["predicate_id"], trace))
        for item in direct:
            assert document["text"][item["char_start"] : item["char_end"]] == item["text"]
    assert not failures, failures[:3]
