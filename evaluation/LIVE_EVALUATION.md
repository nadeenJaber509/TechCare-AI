# Optional live Groq evaluation

`run_live.py` is inert without `--live`. The manifest contains 12 synthetic customer scenarios: 11 may contact Groq and one injects a local provider failure. Product searches read the current approved customer-facing MySQL views. Policy questions use the same E5 retriever and 0.80 confidence threshold as the Streamlit app. The runner sets MySQL sessions to read-only and never calls booking, ticket, or conversation write tools.

## Safe invocation

From the repository root, with your existing `GROQ_API_KEY` and `TECHCARE_DATABASE_URL` configured in the environment or `.env`:

```sh
PYTHONPATH=. .venv/bin/python evaluation/run_live.py --live --max-cases 3 --max-requests 4 --output /private/tmp/techcare-live-small.json
```

To attempt all 12 scenarios, explicitly raise the cap:

```sh
PYTHONPATH=. .venv/bin/python evaluation/run_live.py --live --max-cases 12 --max-requests 18 --output /private/tmp/techcare-live-full.json
```

To retest only the two-turn programming recommendation, select its exact ID. `--case-id` takes precedence over `--max-cases`; no other manifest case is executed. An unknown ID is rejected before credentials or database connections are opened.

```sh
PYTHONPATH=. .venv/bin/python evaluation/run_live.py --live --case-id TC-LIVE-03 --max-requests 3 --output /private/tmp/techcare-live-03.json
```

A single-turn scenario normally uses one Groq request. A policy answer usually uses two (routing and wording); the second turn of the comparison now uses a deterministic, freshly fetched recommendation and needs no additional Groq request. All 12 cases need roughly 14–17 requests if routed as expected. Actual usage may vary with model calls, so `--max-requests` is a hard ceiling. The runner does not retry 429s. It marks the current case rate-limited and leaves later cases unexecuted. A lower cap is suitable for a first smoke test. Policy embeddings may download on first use; that is separate from Groq API usage.

The runner writes both JSON and CSV, using the same base filename. Each row includes inputs, actual response, model ID, expectations, automated checks, sanitized tool arguments and returned product IDs (`tool_trace`), human-review flag, status, timestamp, and error status. The top-level automated pass rate counts only executed cases with applicable checks. Cases stopped by rate limits or budget are never passed. Language naturalness, recommendation usefulness, policy meaning, and citation relevance need human review even when factual checks pass.

## Privacy and limits

Use only the synthetic manifest. Do not replace its questions with real customer names, phone numbers, tickets, or chat history. Reports contain full prompts and responses, so choose a private output path, restrict access to it, and delete it according to your local retention policy. The runner never prints credentials or raw provider error bodies. It does not evaluate production customer conversations, save forms, or alter the demo database.

The automated grounding checks compare currency amounts and stock quantities against current approved view records and check that policy citations appear in retrieved source IDs. They cannot prove every natural-language claim is correct. Tool routing is scored from the production graph trace. The two-turn case passes prior messages to the graph, but the dashboard's separate contextual follow-up presentation still needs manual review.
