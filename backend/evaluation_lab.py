"""Read-only research tools and provider-neutral traces for the evaluation lab."""

from __future__ import annotations

import csv
import json
import os
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data/catalog/products_candidates.csv"
POLICIES = ROOT / "data/knowledge_base"
SCENARIOS = ROOT / "data/evaluation/scenarios.json"
GEMINI_MODEL = os.getenv("TECHCARE_GEMINI_MODEL", "gemini-3.8-flash")
GROQ_MODEL = os.getenv("TECHCARE_GROQ_MODEL", "openai/gpt-oss-120b")
SYSTEM = (
    "You are testing a fictional TechCare research assistant. Use the provided read-only tools "
    "for catalog and policy facts. Catalog entries are research records, not approved offers or "
    "TechCare inventory. Policies are proposed fictional demo text, not active terms. "
    "Never infer availability, missing specifications, exchange rates, or a currency from '$'. "
    "For unconfirmed currencies show the raw display only. Cite product IDs and policy source IDs "
    "when used. If evidence is insufficient, say so. Answer in the customer's language."
)
PARAMETERS = {
    "search_products": {
        "type": "object", "properties": {
            "query": {"type": "string", "description": "Model or variant words to find"},
            "brand": {"type": "string"}, "category": {"type": "string"},
        },
    },
    "get_product": {
        "type": "object", "properties": {
            "query": {"type": "string", "description": "Exact product ID or model/variant words"},
        }, "required": ["query"],
    },
    "retrieve_policy": {
        "type": "object", "properties": {
            "query": {"type": "string", "description": "Policy question or source ID"},
        }, "required": ["query"],
    },
}
DESCRIPTIONS = {
    "search_products": "Search research catalog variants by model, brand, or category. Returns source status, never stock.",
    "get_product": "Look up a research product by ID or exact model and return its recorded facts and sources.",
    "retrieve_policy": "Retrieve proposed fictional policy passages with source IDs; these are not active terms.",
}


def scenarios():
    return json.loads(SCENARIOS.read_text(encoding="utf-8"))


def _tokens(value):
    return set(re.findall(r"[\w]+", str(value).casefold()))


def _products():
    with CATALOG.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _public_product(row):
    keys = ("product_id", "category", "brand", "model", "variant", "display_name", "cpu",
            "ram_gb", "storage_gb", "other_specs", "listed_price", "listed_currency",
            "listed_price_display", "currency_status", "retailer_name", "local_listing_url",
            "manufacturer_spec_url", "price_checked_on", "verification_status", "usage_notes")
    result = {key: row[key] for key in keys}
    result["other_specs"] = json.loads(result["other_specs"] or "{}")
    result["team_approved"] = False
    return result


def execute_tool(name, arguments):
    """Execute a bounded local lookup. These deterministic tools are not production services."""
    if name not in PARAMETERS:
        return {"error": f"Unknown tool: {name}"}
    if not isinstance(arguments, dict) or set(arguments) - set(PARAMETERS[name]["properties"]):
        return {"error": "Invalid arguments"}
    if any(not isinstance(value, str) for value in arguments.values()):
        return {"error": "Arguments must be strings"}
    if any(len(value) > 200 for value in arguments.values()):
        return {"error": "Argument too long"}
    if name in ("search_products", "get_product"):
        query = arguments.get("query", "").strip()
        brand = arguments.get("brand", "").strip().casefold()
        category = arguments.get("category", "").strip().casefold()
        if name == "get_product" and not query:
            return {"error": "query is required"}
        if name == "search_products" and not (query or brand or category):
            return {"error": "At least one search field is required"}
        matches = []
        for row in _products():
            if brand and row["brand"].casefold() != brand:
                continue
            if category and row["category"].casefold() != category:
                continue
            haystack = " ".join(row[key] for key in ("product_id", "category", "brand", "model", "variant", "display_name"))
            if query and not (_tokens(query) <= _tokens(haystack) or query.casefold() in haystack.casefold()):
                continue
            matches.append(_public_product(row))
        return {"products": matches[:12], "total_matches": len(matches), "note": "Research records only; no TechCare stock or approval."}
    query = arguments.get("query", "").strip()
    if not query:
        return {"error": "query is required"}
    passages = []
    query_tokens = _tokens(query) - {"the", "a", "is", "what", "for", "do", "i", "can", "you"}
    for path in sorted(POLICIES.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        for block in re.split(r"\n(?=##?\s)", content):
            ids = re.findall(r"TC-[A-Z]+-\d+", block)
            if not ids:
                continue
            score = len(query_tokens & _tokens(block))
            if any(source.casefold() in query.casefold() for source in ids):
                score += 100
            if score:
                passages.append((score, {"source_ids": ids, "file": path.name, "text": block.strip()[:1800], "proposed_demo_policy": True}))
    passages.sort(key=lambda item: item[0], reverse=True)
    return {"passages": [item[1] for item in passages[:3]], "note": "Proposed fictional demo text, not active store terms."}


class ProviderError(RuntimeError):
    """Safe provider diagnostic; the raw response and authorization are never retained."""

    def __init__(self, provider, status, code, message, *, retry_after=None, quota_details=""):
        self.status = status
        self.code = code
        self.retry_after = retry_after
        self.category, self.guidance = _error_guidance(provider, status, code, message, quota_details, retry_after)
        super().__init__(f"{provider.title()} HTTP {status} [{code}]: {message}")


def _error_guidance(provider, status, code, message="", quota_details="", retry_after=None):
    if status == 403 and code == "CF-1010":
        return "client_block", "Cloudflare blocked this client signature. Use the documented API endpoint and contact Groq if the block persists."
    if status == 401:
        return "authentication", "Check that this provider's API key is active and belongs to the intended project."
    if status == 403 and provider == "groq" and code in {
        "model_permission_blocked_org", "model_permission_blocked_project"
    }:
        level = "organization" if code.endswith("org") else "project"
        return "restricted_model", f"Ask the Groq {level} admin to enable this model in model permissions."
    if status == 403:
        return "permission", "Check provider project permissions, model access, and API restrictions; 403 alone does not prove an invalid key."
    if status == 404:
        return "unavailable_model", "Check this model ID and its availability for the selected provider and API endpoint."
    if status == 429:
        evidence = f"{code} {message} {quota_details}".casefold()
        if (re.search(r"per[-_ ]?day|daily|\brpd\b|\btpd\b|billing|spend cap|prepay|credits depleted", evidence)
                or (retry_after is not None and retry_after >= 3600 and "quota" in evidence)):
            return "quota_exhausted", "Daily or billing quota is exhausted. Check the provider usage/billing page; no automatic retry."
        if (re.search(r"per[-_ ]?minute|\brpm\b|\btpm\b|\bitpm\b|\botpm\b", evidence)
                or retry_after is not None):
            return "rate_limit", "Short rate limit. Retry after the provider's delay or reduce batch size."
        return "quota_unknown", "Quota window is unclear. Check provider limits before retrying."
    if status in (502, 503, 504):
        return "temporary_provider_failure", "The provider may be temporarily unavailable. Retry later or check its status page."
    if status == 400:
        return "bad_request", "Review the model ID, tool schema, and request settings."
    return "provider_error", "Review the provider dashboard or support documentation for this code."


def _delay_seconds(value):
    """Accept numeric seconds, Google's '1.5s', or an HTTP Retry-After date."""
    if value is None:
        return None
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:s|seconds?)?\s*", str(value), re.I)
    if match:
        return float(match.group(1))
    try:
        return max(0.0, (parsedate_to_datetime(str(value)) - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _retry_hint(headers, detail, message):
    delay = _delay_seconds(headers.get("Retry-After"))
    if delay is None:
        for item in detail.get("details", []):
            if isinstance(item, dict) and "RetryInfo" in item.get("@type", ""):
                delay = _delay_seconds(item.get("retryDelay"))
                break
    if delay is None:
        match = re.search(r"(?:try again in|retry after)\s+(?:approximately\s+)?(\d+(?:\.\d+)?)\s*(?:s|seconds?)\b", message, re.I)
        if match:
            delay = float(match.group(1))
    if delay is None:
        delay = _delay_seconds(headers.get("x-ratelimit-reset-tokens"))
    return delay


def _safe_detail(value, headers):
    value = str(value or "").replace("\n", " ").replace("\r", " ")
    for secret in (headers.get("x-goog-api-key"), headers.get("Authorization", "").removeprefix("Bearer ")):
        if secret:
            value = value.replace(secret, "[redacted]")
    value = re.sub(r"(?i)\b(?:bearer\s+\S+|AIza[\w-]{10,}|gsk_[\w-]+)\b", "[redacted]", value)
    value = re.sub(r"(?i)(?:authorization|x-goog-api-key|api[_ -]?key)\s*[:=]\s*\S+", "[redacted]", value)
    value = re.sub(r"https?://\S+", "[link removed]", value)
    value = re.sub(r"\b[\w.+-]+@[\w.-]+\.[\w.-]+\b", "[email removed]", value)
    return value[:300] or "No structured provider message."


def _request_json(request, headers):
    request.add_header("User-Agent", "TechCare-AI-ModelLab/0.1")
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        provider = "gemini" if "generativelanguage.googleapis.com" in request.full_url else "groq"
        raw = error.read(4096)
        try:
            body = json.loads(raw)
            detail = (body.get("error") or {}) if isinstance(body, dict) else {}
            if not isinstance(detail, dict):
                detail = {}
        except (ValueError, TypeError):
            detail = {}
        plain = raw.decode("utf-8", "replace") if (error.headers or {}).get("Content-Type", "").startswith("text/plain") else ""
        cloudflare = re.search(r"error code:\s*(\d+)", plain, re.I)
        code = _safe_detail(detail.get("status") or detail.get("code") or
                            (f"CF-{cloudflare.group(1)}" if cloudflare else "unknown"), headers)
        raw_message = detail.get("message") or plain
        message = _safe_detail(raw_message, headers)
        response_headers = error.headers or {}
        retry_after = _retry_hint(response_headers, detail, str(raw_message))
        quota_details = json.dumps(detail.get("details", []), ensure_ascii=True) + " " + str(raw_message)
        if response_headers.get("x-ratelimit-remaining-requests") == "0":
            quota_details += " requests per day exhausted"
        raise ProviderError(provider, error.code, code, message,
                            retry_after=retry_after, quota_details=quota_details) from None
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"Network request failed: {type(error).__name__}") from None


def _post(url, headers, payload):
    request = Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    return _request_json(request, headers)


def _get(url, headers):
    return _request_json(Request(url, headers=headers, method="GET"), headers)


def _api_key(name):
    """Shell environment wins; otherwise read the project root .env without exporting it."""
    return os.environ.get(name) or dotenv_values(ROOT / ".env").get(name)


def _definitions(provider):
    definitions = [{"name": name, "description": DESCRIPTIONS[name], "parameters": schema}
                   for name, schema in PARAMETERS.items()]
    if provider == "gemini":
        return [{"functionDeclarations": definitions}]
    return [{"type": "function", "function": item} for item in definitions]


def _post_with_retry(provider, transport, url, headers, payload, stats):
    for attempt in range(3):
        stats["requests_attempted"] += 1
        try:
            return transport(url, headers, payload)
        except ProviderError as error:
            recoverable = (provider == "gemini" and error.status == 503) or (
                error.status == 429 and error.category == "rate_limit")
            if not recoverable or attempt == 2:
                raise
            delay = max(error.retry_after or 0, 0.5 * (2 ** attempt))
            if delay > 10:  # Long resets are for the user to schedule, not a synchronous lab run.
                raise
            time.sleep(delay)


def _record_usage(provider, data, usage):
    raw = data.get("usageMetadata", {}) if provider == "gemini" else data.get("usage", {})
    fields = ({"promptTokenCount": "input_tokens", "candidatesTokenCount": "output_tokens",
               "thoughtsTokenCount": "thinking_tokens", "totalTokenCount": "total_tokens"}
              if provider == "gemini" else
              {"prompt_tokens": "input_tokens", "completion_tokens": "output_tokens", "total_tokens": "total_tokens"})
    if isinstance(raw, dict):
        for source, target in fields.items():
            value = raw.get(source)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                usage[target] = usage.get(target, 0) + value


def check_model_access(provider, model=None, transport=_get):
    """Metadata check only: confirms endpoint access, not generation or tool permission."""
    if provider not in {"gemini", "groq"}:
        raise ValueError("provider must be gemini or groq")
    model = model or (GEMINI_MODEL if provider == "gemini" else GROQ_MODEL)
    key = _api_key("GEMINI_API_KEY" if provider == "gemini" else "GROQ_API_KEY")
    if not key:
        return {"provider": provider, "model": model, "accessible": False,
                "error": "API key is missing", "category": "configuration", "guidance": "Set the provider key in the shell or root .env."}
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}"
        headers = {"x-goog-api-key": key}
    else:
        url = f"https://api.groq.com/openai/v1/models/{quote(model, safe='/')}"
        headers = {"Authorization": f"Bearer {key}"}
    try:
        data = transport(url, headers)
        name = data.get("name") if provider == "gemini" else data.get("id")
        methods = data.get("supportedGenerationMethods", []) if provider == "gemini" else []
        accessible = bool(name) and (provider != "gemini" or "generateContent" in methods)
        return {"provider": provider, "model": model, "accessible": accessible, "error": None,
                "category": None, "guidance": None if accessible else "Model metadata did not confirm generation support."}
    except ProviderError as error:
        return {"provider": provider, "model": model, "accessible": False,
                "error": str(error), "category": error.category, "guidance": error.guidance}
    except (RuntimeError, ValueError, TypeError) as error:
        return {"provider": provider, "model": model, "accessible": False,
                "error": str(error), "category": "connectivity", "guidance": "Check network access and retry."}


def _run_gemini(question, model, transport, calls, usage, stats):
    key = _api_key("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    contents = [{"role": "user", "parts": [{"text": question}]}]
    for _ in range(4):
        payload = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
                   "tools": _definitions("gemini"), "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
                   "generationConfig": {"temperature": 0, "maxOutputTokens": 1024}}
        data = _post_with_retry("gemini", transport, url,
                                {"Content-Type": "application/json", "x-goog-api-key": key}, payload, stats)
        _record_usage("gemini", data, usage)
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini returned no candidates")
        content = candidates[0].get("content") or {}
        parts = content.get("parts") or []
        functions = [part["functionCall"] for part in parts if "functionCall" in part]
        if not functions:
            answer = "".join(part.get("text", "") for part in parts).strip()
            if not answer:
                raise RuntimeError("Gemini returned an empty response")
            return answer
        contents.append(content)  # Preserve thought signatures and the exact model turn.
        responses = []
        for function in functions:
            name, args = function.get("name", ""), function.get("args", {})
            result = execute_tool(name, args)
            calls.append({"name": name, "arguments": args, "result": result})
            responses.append({"functionResponse": {"name": name, "response": result}})
        contents.append({"role": "user", "parts": responses})
    raise RuntimeError("Gemini exceeded four tool rounds")


def _run_groq(question, model, transport, calls, usage, stats):
    key = _api_key("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is missing")
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    for _ in range(4):
        payload = {"model": model, "messages": messages, "tools": _definitions("groq"),
                   "tool_choice": "auto", "temperature": 0, "max_completion_tokens": 1024}
        data = _post_with_retry("groq", transport, "https://api.groq.com/openai/v1/chat/completions",
                                {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}, payload, stats)
        _record_usage("groq", data, usage)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("Groq returned no choices")
        message = choices[0].get("message") or {}
        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            answer = (message.get("content") or "").strip()
            if not answer:
                raise RuntimeError("Groq returned an empty response")
            return answer
        messages.append(message)
        for call in tool_calls:
            function = call.get("function") or {}
            name = function.get("name", "")
            try:
                args = json.loads(function.get("arguments") or "{}")
            except (ValueError, TypeError):
                args = {"_invalid_json": True}
            result = execute_tool(name, args)
            calls.append({"name": name, "arguments": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                             "content": json.dumps(result, ensure_ascii=False)})
    raise RuntimeError("Groq exceeded four tool rounds")


def run_live(provider, question, model=None, transport=_post):
    """One measured live run; errors are kept in the trace, never disguised as answers."""
    if provider not in {"gemini", "groq"}:
        raise ValueError("provider must be gemini or groq")
    model = model or (GEMINI_MODEL if provider == "gemini" else GROQ_MODEL)
    started = time.perf_counter()
    calls = []
    usage = {}
    stats = {"requests_attempted": 0}
    try:
        answer = (_run_gemini if provider == "gemini" else _run_groq)(question, model, transport, calls, usage, stats)
        error = None
    except (RuntimeError, ValueError, KeyError, TypeError) as failure:
        answer, error = "", str(failure)
        category = failure.category if isinstance(failure, ProviderError) else "configuration" if "is missing" in error else "client_error"
        guidance = failure.guidance if isinstance(failure, ProviderError) else None
        retry_after = failure.retry_after if isinstance(failure, ProviderError) else None
    else:
        category = guidance = None
        retry_after = None
    return {"mode": "live", "provider": provider, "model": model, "question": question,
            "calls": calls, "response": answer, "error": error, "error_category": category, "guidance": guidance,
            "retry_after_seconds": retry_after, "token_usage": usage or None,
            "requests_attempted": stats["requests_attempted"],
            "evaluation_status": "NOT EVALUATED" if error else "EVALUATED",
            "latency_ms": round((time.perf_counter() - started) * 1000, 1)}


def batch_runs(cases, provider_models, runner=None, pause=None):
    """Yield each result immediately; stop calling a provider after its quota blocks the batch."""
    runner = runner or run_live
    pause = pause or time.sleep
    sent = False
    blocked = {}
    for case in cases:
        for provider, model in provider_models:
            if provider in blocked:
                category = blocked[provider]
                yield case["id"], {
                    "mode": "live", "provider": provider, "model": model, "question": case["utterance"],
                    "calls": [], "response": "", "error": "Skipped after a provider quota or rate-limit failure in this batch.",
                    "error_category": category, "guidance": "Run this provider later after checking its limit.",
                    "retry_after_seconds": None, "token_usage": None, "requests_attempted": 0,
                    "evaluation_status": "NOT EVALUATED", "latency_ms": None,
                }
                continue
            if sent:
                pause(1.5)
            sent = True
            run = runner(provider, case["utterance"], model)
            yield case["id"], run
            if run.get("error_category") in {"rate_limit", "quota_exhausted", "quota_unknown"}:
                blocked[provider] = run["error_category"]


def run_demo(question, scenario=None):
    """Scripted local preview, never a provider result or benchmark observation."""
    calls = []
    if scenario:
        facts = scenario["expected_facts"]
        for name in scenario["expected_tool"]:
            query = (facts.get("product_ids") or facts.get("source_ids") or [question])[0]
            args = {"query": query}
            if name == "search_products" and not facts.get("product_ids"):
                args = {key: facts[key] for key in ("brand", "category") if key in facts}
            calls.append({"name": name, "arguments": args, "result": execute_tool(name, args)})
    else:
        identifier = re.search(r"\b(?:LAP|PHN|TAB|ACC)-\d{3}\b", question, re.I)
        query = identifier.group() if identifier else question
        calls.append({"name": "search_products", "arguments": {"query": query},
                      "result": execute_tool("search_products", {"query": query})})
    return {"mode": "demo", "provider": "offline fixture", "model": None, "question": question,
            "calls": calls, "response": "Offline fixture preview only. No model was called.",
            "error": None, "evaluation_status": "NOT EVALUATED", "token_usage": None, "latency_ms": None}


def score(scenario, run):
    """Automated routing and anchor checks; natural-language correctness needs human review."""
    if run["mode"] != "live" or run["error"]:
        return {"tool_selection": None, "argument_anchors": None, "policy_sources": None,
                "grounding_flags": [], "human_review_required": True}
    names = [call["name"] for call in run["calls"]]
    expected = scenario["expected_facts"]
    products = [row for call in run["calls"] for row in call["result"].get("products", [])]
    product_ids = {row["product_id"] for row in products}
    source_ids = {sid for call in run["calls"] for passage in call["result"].get("passages", [])
                  for sid in passage["source_ids"]}
    anchors = []
    if "product_ids" in expected:
        anchors.append(set(expected["product_ids"]) <= product_ids)
    if "source_ids" in expected:
        anchors.append(set(expected["source_ids"]) <= source_ids)
    for key in ("brand", "category"):
        if key in expected:
            anchors.append(bool(products) and all(row[key].casefold() == expected[key].casefold()
                                                   for row in products))
    flags = []
    if any(call["result"].get("error") for call in run["calls"]):
        flags.append("tool_error")
    if re.search(r"\b(in stock|available now|متوفر عنا)\b", run["response"], re.I):
        flags.append("possible_stock_claim")
    if expected.get("currency_status") == "unconfirmed" and re.search(r"\b(USD|ILS|دولار|شيكل)\b", run["response"], re.I):
        flags.append("possible_unconfirmed_currency_claim")
    return {"tool_selection": names == scenario["expected_tool"],
            "argument_anchors": all(anchors) if anchors else None,
            "policy_sources": set(expected["source_ids"]) <= source_ids if "source_ids" in expected else None,
            "grounding_flags": flags, "human_review_required": True}
