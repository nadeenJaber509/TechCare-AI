"""Offline contract checks for the independent Week 1 evaluation set."""

import csv
import json
import re
from collections import Counter
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "data" / "evaluation" / "scenarios.json"
CATALOG = ROOT / "data" / "catalog" / "products_candidates.csv"
POLICIES = ROOT / "data" / "knowledge_base"
FIELDS = {"id", "utterance", "language", "intent", "expected_tool", "expected_facts", "expected_outcome"}
LANGUAGES = {"ar-PS", "en", "ar-PS-en", "ar-Latn-PS"}
INTENTS = {
    "product_search", "product_details", "product_variants", "brand_category_discovery",
    "recommendation", "policy_retrieval", "unavailable_product", "ambiguous_query",
    "unsupported_question", "combined_product_policy",
}
TOOLS = {"search_products", "get_product", "retrieve_policy"}  # Provisional names.
PRODUCT_ID = re.compile(r"(?:LAP|PHN|TAB|ACC)-\d{3}")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _load(text):
    return json.loads(text, object_pairs_hook=_unique_object)


def _validate(case, catalog_ids, source_ids):
    assert isinstance(case, dict) and set(case) == FIELDS
    assert isinstance(case["id"], str) and re.fullmatch(r"TC-EVAL-\d{3}", case["id"])
    assert isinstance(case["utterance"], str) and case["utterance"].strip()
    assert isinstance(case["language"], str) and case["language"] in LANGUAGES
    assert isinstance(case["intent"], str) and case["intent"] in INTENTS
    tools = case["expected_tool"]
    assert isinstance(tools, list) and all(isinstance(tool, str) and tool in TOOLS for tool in tools)
    assert len(tools) == len(set(tools))
    assert tools or case["intent"] == "unsupported_question"
    facts = case["expected_facts"]
    assert isinstance(facts, dict)
    assert isinstance(case["expected_outcome"], str)
    assert len(case["expected_outcome"].strip()) >= 30
    assert case["expected_outcome"].strip().casefold() not in {"respond appropriately", "give the correct answer"}
    if "product_ids" in facts:
        assert isinstance(facts["product_ids"], list) and facts["product_ids"]
        assert all(isinstance(pid, str) for pid in facts["product_ids"])
        assert len(facts["product_ids"]) == len(set(facts["product_ids"]))
        assert set(facts["product_ids"]) <= catalog_ids
    if "source_ids" in facts:
        assert isinstance(facts["source_ids"], list) and facts["source_ids"]
        assert all(isinstance(source_id, str) for source_id in facts["source_ids"])
        assert set(facts["source_ids"]) <= source_ids
    mentioned_ids = set(PRODUCT_ID.findall(json.dumps(case, ensure_ascii=False)))
    assert mentioned_ids <= catalog_ids


@pytest.fixture(scope="module")
def references():
    with CATALOG.open(encoding="utf-8-sig", newline="") as stream:
        catalog_ids = {row["product_id"] for row in csv.DictReader(stream)}
    source_ids = set()
    for path in POLICIES.glob("*.md"):
        source_ids.update(re.findall(r"\*\*source_id:\*\* `([^`]+)`", path.read_text(encoding="utf-8")))
    return catalog_ids, source_ids


def test_scenarios_are_parseable_unique_and_grounded(references):
    cases = _load(SCENARIOS.read_text(encoding="utf-8"))
    assert isinstance(cases, list) and len(cases) == 30
    ids = [case["id"] for case in cases]
    assert ids == [f"TC-EVAL-{n:03d}" for n in range(1, 31)]
    assert len(ids) == len(set(ids))
    for case in cases:
        _validate(case, *references)


def test_language_intent_and_multi_tool_coverage():
    cases = _load(SCENARIOS.read_text(encoding="utf-8"))
    languages = Counter(case["language"] for case in cases)
    intents = Counter(case["intent"] for case in cases)
    assert set(languages) == LANGUAGES
    assert min(languages.values()) >= 7 and max(languages.values()) - min(languages.values()) <= 1
    assert set(intents) == INTENTS
    assert min(intents.values()) >= 2 and max(intents.values()) <= 5
    assert sum(len(case["expected_tool"]) > 1 for case in cases) >= 2


@pytest.mark.parametrize("change", [
    {"language": "fr"},
    {"expected_tool": ["invented_tool"]},
    {"expected_facts": []},
    {"expected_facts": {"product_ids": ["LAP-999"]}},
    {"expected_outcome": "Respond appropriately"},
])
def test_malformed_scenario_is_rejected(change, references):
    valid = _load(SCENARIOS.read_text(encoding="utf-8"))[0]
    with pytest.raises(AssertionError):
        _validate({**valid, **change}, *references)


def test_duplicate_json_key_is_rejected():
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _load('{"id":"TC-EVAL-001","id":"TC-EVAL-002"}')
