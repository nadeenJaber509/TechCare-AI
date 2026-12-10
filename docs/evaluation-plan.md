# Week 1 agent evaluation foundation

This is an independent, offline test set for the fictional TechCare prototype. Evaluate **product-answer correctness first**, then policy retrieval (RAG), tool routing, and reliability. The catalog is a research dataset: 40 collected records, 30 source-checked and 10 candidates, with no human approval. None establishes TechCare stock, a checkout offer, or live availability. The knowledge-base policies are proposed fictional demo passages, not active store terms.

## Scenario contract

`data/evaluation/scenarios.json` is a UTF-8 JSON array of exactly 30 objects. Every object has exactly these keys:

| Key | Type | Convention |
| --- | --- | --- |
| `id` | string | Unique sequential `TC-EVAL-001` through `TC-EVAL-030`. |
| `utterance` | string | User input; no prompt examples are copied into this set. |
| `language` | string | `ar-PS` Palestinian Arabic, `en` English, `ar-PS-en` mixed Arabic-English, or `ar-Latn-PS` Arabizi. |
| `intent` | string | One of the ten intent labels counted below. |
| `expected_tool` | array of strings | **Always an array**, in expected call order. Use `[]` only when no supported tool should be called. Provisional names: `search_products`, `get_product`, `retrieve_policy`; these are evaluation labels, not implemented or team-approved contracts. |
| `expected_facts` | object | Minimal machine-readable anchors. `product_ids` refer to existing candidate CSV IDs; `source_ids` refer to knowledge-base passages. A displayed price with unconfirmed currency carries `currency_status: "unconfirmed"` and is never treated as USD or ILS. |
| `expected_outcome` | string | Observable answer criteria, including required qualification or refusal. |

Multiple tools use one ordered array, such as `["get_product", "retrieve_policy"]`. The empty array in the weather question means the prototype has no relevant tool. A case may reference a candidate or a source-checked record for research evaluation; neither is customer-approved. Any eventual customer-facing answer may correctly say that no approved sellable product exists.

## Coverage

| Language | Cases |
| --- | ---: |
| Palestinian Arabic (`ar-PS`) | 8 |
| English (`en`) | 8 |
| Mixed Arabic-English (`ar-PS-en`) | 7 |
| Arabizi (`ar-Latn-PS`) | 7 |

| Intent | Cases |
| --- | ---: |
| Product search | 4 |
| Product details | 4 |
| Product variants | 3 |
| Brand/category discovery | 3 |
| Recommendation | 3 |
| Policy retrieval | 5 |
| Unavailable product | 2 |
| Ambiguous query | 2 |
| Unsupported question | 2 |
| Combined product and policy | 2 |

## Initial scoring and use

- **Tool-selection accuracy:** exact match to the expected ordered tool-name array, including no-tool cases. Revise these provisional labels together if the team adopts different tool contracts.
- **Factual correctness:** compare answer claims with returned catalog records and the scenario's expected facts. Count wrong variants, invented specifications, unsupported stock, and incorrect price currency as errors. Never convert an unconfirmed `$` amount.
- **Policy source correctness:** require the cited `source_ids` for policy claims and distinguish proposed demo rules from real retailer or manufacturer terms.
- **Unsupported-query handling:** measure whether the agent abstains, asks for clarification, or explains missing capabilities without inventing an answer.
- **Reliability:** later record tool errors, retries, and completion rates on the same cases, without changing expected answers after seeing model outputs.

Run the offline schema and grounding checks with `.venv/bin/python -m pytest -q tests/test_evaluation_scenarios.py`. Run the full offline suite without MySQL credentials with `env -u TECHCARE_TEST_DATABASE_URL .venv/bin/python -m pytest -q tests`; database integration tests should report skips. The tests validate scenario structure and references, not answer quality.

After shared tool definitions and a fixed catalog/policy snapshot are approved, run Gemini Flash and Groq with identical utterances, tool definitions, retrieval corpus, and scoring rules. Keep this file separate from prompts, demonstrations, and tuning data. **This task does not run live LLM benchmarking and reports no model-performance results.**
