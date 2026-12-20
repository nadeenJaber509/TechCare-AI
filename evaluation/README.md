# TechCare deterministic evaluation

Run from the repository root:

```sh
.venv/bin/python evaluation/build_dataset.py
PYTHONPATH=. .venv/bin/python evaluation/run_offline.py
.venv/bin/python -m pytest -q
git diff --check
```

The requested `python` executable is absent in this shell; `.venv/bin/python` is the project interpreter. No Groq or other paid API is called by these commands. If `TECHCARE_TEST_DATABASE_URL` is set to the dedicated `techcare_test` database, the full test command runs MySQL integration tests. Its fixtures drop and recreate their target database. Never set that variable to `techcare_demo`.

## Coverage

`cases.json` has 180 records in 18 categories. `TC-GROUND-001` through `TC-GROUND-072` execute behavioral assertions: four distinct scenarios per category. The runner reports category counts and individual failed IDs. `TC-GROUND-073` through `TC-GROUND-180` (108 cases) remain `structural_only`; the JSON report lists all IDs. Structural validation and behavioral pass rates have separate denominators.

The 72 scenarios include 50 English, 10 Arabic or Palestinian dialect, 5 Arabizi, and 7 mixed-language inputs. Their language tags describe the text and are not a language accuracy score. The scenarios vary the fixture state and expected behavior: approved versus missing prices, positive versus zero versus unknown stock, refreshed product context, GPU availability, policy citation acceptance and rejection, booking and ticket offer versus form opening, cross-owner reads and writes, provider failures, and prompt injection. Expected values are fixed in `run_offline.py` and `variant_checks.py`; they are not computed from the agent's output.

The runner calls the production LangGraph graph with controlled model replies and tool fixtures, the production contextual recommendation function, real policy knowledge-base passages, and the production conversation repository with an isolated SQLite schema. It checks model-directed routing integration, not the live model's own tool selection. Product fixture prices and stock are controlled test values; they do not assert the state of the current MySQL customer views. The runner does not measure embedding retrieval ranking, real-model language quality, or end-to-end Streamlit behavior. Dedicated MySQL tests provide separate customer-view coverage when that database is configured.

The runner reports three distinct fields: `dataset_structural_validation`, `deterministic_behavioral_evaluation`, and `live_llm_evaluation`. The last is `not run` unless a separate, explicitly approved smoke test actually executes.
