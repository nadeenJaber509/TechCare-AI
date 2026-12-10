# Model Testing Lab

Run a local comparison of Gemini Flash and a Groq-hosted model against the existing 30 independent scenarios. The lab uses the 40-record **research** catalog and proposed fictional policy Markdown. The 30 source-checked records and 10 candidates have no human approval; neither category establishes TechCare stock or an offer.

## Run

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run model_testing_lab.py
```

Offline demo works without keys. Its scripted calls show local lookup behavior and are **never benchmark observations**. For live runs, set `GEMINI_API_KEY` and/or `GROQ_API_KEY` in your shell or in a root `.env` copied from `.env.example`. Shell variables take precedence. `.env` is gitignored; never put real values in `.env.example` or another tracked file. The model IDs can be edited in the UI or set with `TECHCARE_GEMINI_MODEL` and `TECHCARE_GROQ_MODEL`.

As of 2026-12-10, defaults are [Google's stable `gemini-3.8-flash`](https://aistudio.google.com/docs/models/gemini-3.8-flash) and [Groq's production `openai/gpt-oss-120b`](https://console.groq.com/docs/models). The Gemini selector also offers [`gemini-4-hydrogen`](https://aistudio.google.com/docs/models/gemini-4-hydrogen), while retaining custom model IDs. Groq [supports local function calling](https://console.groq.com/docs/tool-use/local-tool-calling); Gemini uses its [Generate Content function calls](https://ai.google.dev/gemini-api/docs/function-calling). Both receive the same system instruction, JSON function schemas, question, temperature 0, and 1024 output-token cap. Provider internals, tokenizers, and sampling may still differ.

On 2026-12-10, this project's key accessed Hydrogen model metadata, which listed `generateContent`. One non-retried text generation request returned HTTP 503 `UNAVAILABLE` (high demand). No function-calling request was made, so live function-calling compatibility and available generation quota remain unconfirmed. This is an access diagnostic, not a benchmark result. The existing lab's 429/503 handling and **NOT EVALUATED** classification apply to Hydrogen as they do to Flash. AI Studio's tier limits may vary by project; check the project's rate-limit dashboard before live evaluation.

The **Check model access** button makes a read-only model-metadata request for each selected provider. It can help distinguish authentication, permissions, and unavailable IDs, but a successful metadata check does not prove generation or function calling will work. Live errors show sanitized provider code/message and guidance. A Groq 403 may identify an organization/project model block; it is not automatically an invalid-key finding. Gemini 503 generation calls retry twice after 0.5 and 1 second; other errors, including Groq 403, are not retried. Repeated 503s remain failures, not benchmark results.
The HTTP client identifies itself as `TechCare-AI-ModelLab/0.1`. If Cloudflare returns 403 with code 1010, the lab labels it a client-signature block; this is separate from Groq's JSON model-permission errors. If access remains blocked, contact the provider rather than treating the key as invalid.

The provisional tools are `search_products`, `get_product`, and `retrieve_policy`. They read local CSV and Markdown only, use bounded results, and perform no database writes or external retrieval. Product lookup is lexical and policy retrieval is a simple deterministic keyword search; these are lab fixtures, not final LangGraph tools or production RAG. The UI separates expected tools/facts, actual model calls and arguments, local tool execution results, final response, latency, and API errors. Two-tool scenarios can execute in multiple rounds. A run stops after four rounds.

## Evaluation

Choose a scenario or enter a custom question. Only scenario runs have expected-call checks. A batch is capped at five scenarios and pauses 1.5 seconds between live calls. If a provider hits a rate limit or exhausted/unclear quota, remaining cases for that provider are skipped while other provider results continue; completed rows remain available for export. Export full traces as JSON or summary rows as CSV. No results are saved by default.

For HTTP 429, the lab uses `Retry-After`, Gemini `RetryInfo.retryDelay`, or a provider message/reset hint when supplied. A clearly short per-minute limit gets at most two retries, each with a maximum 10-second wait. Explicit daily/billing exhaustion and ambiguous quota errors are not retried. Gemini 503 keeps its short bounded backoff. Live traces include reported input/output/total token usage summed across successful API rounds; failed requests may not report usage. Failed and skipped runs are **NOT EVALUATED**, excluded from tool-selection accuracy denominators, and never counted as wrong answers. [Gemini rate limits](https://aistudio.google.com/docs/rate-limits) and [Groq rate-limit headers](https://console.groq.com/docs/rate-limits) define provider-specific windows; a 1.5-second batch pause reduces bursts but cannot guarantee staying below TPM/RPD limits.

Automated checks report exact ordered **tool selection**, whether expected product/policy IDs appeared in **tool results**, whether returned products match expected brand/category, policy source IDs, latency, and a few simple grounding flags (tool errors, possible stock claims, possible currency claims). Scenario data does not specify literal tool arguments, so "argument anchors" measures what those arguments retrieved; it is not a strict argument-string score. These are diagnostics, not factual correctness scores. Natural-language claims, recommendation quality, policy interpretation, unsupported-query handling, and false positives from simple flags require human review. Tool result anchor matches do not prove the model used the right evidence in its answer.

Run offline tests with `.venv/bin/python -m pytest -q tests/test_model_testing_lab.py`. The full suite is `env -u TECHCARE_TEST_DATABASE_URL .venv/bin/python -m pytest -q tests`; database integration tests skip without a test MySQL URL. Tests use fake provider responses and do **not** establish live Gemini or Groq behavior. A real comparison still needs valid keys, provider access, and a human review of exported answers.

## Offline Agent Demo

The **Agent Demo** tab runs a real [LangGraph StateGraph](https://docs.langchain.com/oss/python/langgraph/graph-api) with route, read-only tool execution, and response nodes. It works without API keys or MySQL. The route uses simple keywords, catalog model names, and product/policy IDs; the response is a template assembled from tool results. The displayed trace is the graph's actual node updates, including planned calls, executed arguments, results, and the final response. It does not use an LLM, RAG, scenario expectations, customer approval, or live stock. Expect missed paraphrases and ambiguous variant matches; do not score this as model performance.

The graph is in `backend/agent_skeleton.py`. Its tool-executor argument is the seam for later approved product tools and RAG retrieval. Run its focused offline checks with `.venv/bin/python -m pytest -q tests/test_agent_skeleton.py`.
