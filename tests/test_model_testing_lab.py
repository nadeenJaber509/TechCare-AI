"""Offline checks for lab tool execution, provider protocol, and scoring."""

import io
import json
from urllib.error import HTTPError

import pytest
from streamlit.testing.v1 import AppTest

from backend import evaluation_lab as lab


def test_gemini_selector_offers_flash_and_hydrogen_offline():
    app = AppTest.from_file(lab.ROOT / "model_testing_lab.py").run()
    assert not app.exception
    selector = next(item for item in app.selectbox if item.label == "Gemini model ID")
    assert {"gemini-3.8-flash", "gemini-4-hydrogen"} <= set(selector.options)
    selector.set_value("gemini-4-hydrogen")
    app.run()
    assert not app.exception
    assert next(item for item in app.selectbox if item.label == "Gemini model ID").value == "gemini-4-hydrogen"


def test_read_only_catalog_and_policy_results():
    product = lab.execute_tool("get_product", {"query": "PHN-002"})["products"][0]
    assert product["product_id"] == "PHN-002"
    assert product["team_approved"] is False
    assert product["local_listing_url"].startswith("https://")
    assert "TC-WAR-01" in lab.execute_tool("retrieve_policy", {"query": "TC-WAR-01"})["passages"][0]["source_ids"]
    assert lab.execute_tool("get_product", {"query": ""})["error"]
    assert lab.execute_tool("get_product", {"query": "PHN-002", "sql": "DROP TABLE"})["error"]


def test_unconfirmed_price_remains_raw():
    row = lab.execute_tool("get_product", {"query": "TAB-003"})["products"][0]
    assert row["listed_price_display"] == "2100.00 $"
    assert row["listed_currency"] == ""
    assert row["currency_status"] == "unconfirmed"


def test_groq_two_tool_rounds_and_comparable_definitions(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-secret")
    payloads = []

    def transport(url, headers, payload):
        assert url.endswith("/chat/completions")
        assert headers["Authorization"] == "Bearer test-secret"
        payloads.append(payload)
        if len(payloads) == 1:
            return {"usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
                    "choices": [{"message": {"role": "assistant", "tool_calls": [
                {"id": "a", "type": "function", "function": {"name": "get_product", "arguments": '{"query":"PHN-002"}'}},
                {"id": "b", "type": "function", "function": {"name": "retrieve_policy", "arguments": '{"query":"TC-WAR-01"}'}}
            ]}}]}
        return {"usage": {"prompt_tokens": 150, "completion_tokens": 20, "total_tokens": 170},
                "choices": [{"message": {"role": "assistant", "content": "PHN-002; TC-WAR-01 is proposed."}}]}

    run = lab.run_live("groq", "phone and warranty", transport=transport)
    assert run["error"] is None
    assert [call["name"] for call in run["calls"]] == ["get_product", "retrieve_policy"]
    assert len([message for message in payloads[1]["messages"] if message["role"] == "tool"]) == 2
    assert [item["function"]["name"] for item in payloads[0]["tools"]] == list(lab.PARAMETERS)
    assert [item["name"] for item in lab._definitions("gemini")[0]["functionDeclarations"]] == list(lab.PARAMETERS)
    assert run["token_usage"] == {"input_tokens": 250, "output_tokens": 30, "total_tokens": 280}
    assert run["evaluation_status"] == "EVALUATED"


def test_gemini_function_call_and_response_roundtrip(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    payloads = []

    def transport(url, headers, payload):
        assert url.endswith("/models/gemini-4-hydrogen:generateContent")
        assert headers["x-goog-api-key"] == "test-secret"
        payloads.append(payload)
        if len(payloads) == 1:
            return {"usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 5, "totalTokenCount": 55},
                    "candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "get_product", "args": {"query": "PHN-002"}}}
            ]}}]}
        return {"usageMetadata": {"promptTokenCount": 80, "candidatesTokenCount": 8,
                                  "thoughtsTokenCount": 2, "totalTokenCount": 90},
                "candidates": [{"content": {"role": "model", "parts": [{"text": "PHN-002 research record"}]}}]}

    run = lab.run_live("gemini", "Tell me about PHN-002", model="gemini-4-hydrogen", transport=transport)
    assert run["error"] is None
    assert run["model"] == "gemini-4-hydrogen"
    assert run["calls"][0]["result"]["products"][0]["product_id"] == "PHN-002"
    assert payloads[1]["contents"][-1]["parts"][0]["functionResponse"]["name"] == "get_product"
    assert run["token_usage"] == {"input_tokens": 130, "output_tokens": 13,
                                  "thinking_tokens": 2, "total_tokens": 145}


def test_errors_and_demo_are_not_scored(monkeypatch, tmp_path):
    monkeypatch.setattr(lab, "ROOT", tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    case = lab.scenarios()[0]
    run = lab.run_live("groq", case["utterance"])
    assert run["error"] == "GROQ_API_KEY is missing"
    assert run["evaluation_status"] == "NOT EVALUATED"
    assert lab.score(case, run)["tool_selection"] is None
    demo = lab.run_demo(case["utterance"], case)
    assert demo["mode"] == "demo"
    assert demo["latency_ms"] is None
    assert lab.score(case, demo)["tool_selection"] is None
    assert lab.run_demo("What about PHN-002?")["calls"][0]["result"]["products"][0]["product_id"] == "PHN-002"


def test_root_dotenv_keys_and_environment_precedence(monkeypatch, tmp_path):
    monkeypatch.setattr(lab, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=fixture-gemini\nGROQ_API_KEY=fixture-groq\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    headers_seen = []

    def gemini_transport(url, headers, payload):
        headers_seen.append(headers)
        return {"candidates": [{"content": {"parts": [{"text": "fixture answer"}]}}]}

    gemini = lab.run_live("gemini", "test", transport=gemini_transport)
    assert gemini["error"] is None
    assert headers_seen[0]["x-goog-api-key"] == "fixture-gemini"
    assert "fixture-gemini" not in str(gemini)

    monkeypatch.setenv("GROQ_API_KEY", "shell-groq")

    def groq_transport(url, headers, payload):
        headers_seen.append(headers)
        return {"choices": [{"message": {"content": "fixture answer"}}]}

    groq = lab.run_live("groq", "test", transport=groq_transport)
    assert groq["error"] is None
    assert headers_seen[1]["Authorization"] == "Bearer shell-groq"
    assert "shell-groq" not in str(groq)


def test_malformed_arguments_and_empty_provider_response(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-secret")
    replies = iter([
        {"choices": [{"message": {"role": "assistant", "tool_calls": [{
            "id": "a", "function": {"name": "get_product", "arguments": "{bad"}}]}}]},
        {"choices": [{"message": {"role": "assistant", "content": ""}}]},
    ])
    run = lab.run_live("groq", "example", transport=lambda *_: next(replies))
    assert run["error"] == "Groq returned an empty response"
    assert run["calls"][0]["result"]["error"] == "Invalid arguments"


def test_scoring_separates_routing_anchors_and_human_review():
    case = next(item for item in lab.scenarios() if item["id"] == "TC-EVAL-029")
    calls = [
        {"name": "get_product", "arguments": {"query": "PHN-002"},
         "result": lab.execute_tool("get_product", {"query": "PHN-002"})},
        {"name": "retrieve_policy", "arguments": {"query": "TC-WAR-01"},
         "result": lab.execute_tool("retrieve_policy", {"query": "TC-WAR-01"})},
    ]
    run = {"mode": "live", "error": None, "calls": calls, "response": "PHN-002 and TC-WAR-01"}
    result = lab.score(case, run)
    assert result["tool_selection"] is True
    assert result["argument_anchors"] is True
    assert result["policy_sources"] is True
    assert result["human_review_required"] is True
    run["calls"] = calls[::-1]
    assert lab.score(case, run)["tool_selection"] is False


@pytest.mark.parametrize("status,code,category", [
    (401, "invalid_api_key", "authentication"),
    (403, "model_permission_blocked_org", "restricted_model"),
    (403, "forbidden", "permission"),
    (404, "model_not_found", "unavailable_model"),
    (429, "rate_limit_exceeded", "quota_unknown"),
    (503, "UNAVAILABLE", "temporary_provider_failure"),
])
def test_provider_error_parsing_and_redaction(monkeypatch, status, code, category):
    secret = "gsk_fixture_secret"
    body = json.dumps({"error": {"code": code, "message": f"Blocked; Authorization: Bearer {secret}"}}).encode()

    def fail(request, timeout):
        assert request.get_header("User-agent") == "TechCare-AI-ModelLab/0.1"
        raise HTTPError(request.full_url, status, "error", {}, io.BytesIO(body))

    monkeypatch.setattr(lab, "urlopen", fail)
    with pytest.raises(lab.ProviderError) as caught:
        lab._post("https://api.groq.com/openai/v1/chat/completions",
                  {"Authorization": f"Bearer {secret}"}, {"model": "x"})
    error = caught.value
    assert error.status == status
    assert error.category == category
    assert code in str(error)
    assert secret not in str(error)
    assert "Bearer" not in str(error)


def test_plain_cloudflare_1010_is_not_misreported_as_bad_key(monkeypatch):
    def fail(request, timeout):
        raise HTTPError(request.full_url, 403, "Forbidden", {"Content-Type": "text/plain"},
                        io.BytesIO(b"error code: 1010"))

    monkeypatch.setattr(lab, "urlopen", fail)
    with pytest.raises(lab.ProviderError) as caught:
        lab._get("https://api.groq.com/openai/v1/models", {"Authorization": "Bearer fixture-key"})
    assert caught.value.code == "CF-1010"
    assert caught.value.category == "client_block"
    assert "fixture-key" not in str(caught.value)


def test_gemini_503_retries_with_bounded_backoff(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    delays = []
    monkeypatch.setattr(lab.time, "sleep", delays.append)
    attempts = []

    def transport(*args):
        attempts.append(1)
        if len(attempts) < 3:
            raise lab.ProviderError("gemini", 503, "UNAVAILABLE", "High demand")
        return {"candidates": [{"content": {"parts": [{"text": "Ready"}]}}]}

    run = lab.run_live("gemini", "hello", transport=transport)
    assert run["error"] is None
    assert run["response"] == "Ready"
    assert len(attempts) == 3
    assert delays == [0.5, 1.0]


def test_gemini_503_stops_after_three_attempts(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    monkeypatch.setattr(lab.time, "sleep", lambda _: None)
    attempts = []

    def transport(*args):
        attempts.append(1)
        raise lab.ProviderError("gemini", 503, "UNAVAILABLE", "High demand")

    run = lab.run_live("gemini", "hello", transport=transport)
    assert len(attempts) == 3
    assert run["error_category"] == "temporary_provider_failure"
    assert "UNAVAILABLE" in run["error"]
    assert run["evaluation_status"] == "NOT EVALUATED"


def test_groq_403_is_not_retried(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key")
    attempts = []

    def transport(*args):
        attempts.append(1)
        raise lab.ProviderError("groq", 403, "model_permission_blocked_project", "Model blocked")

    run = lab.run_live("groq", "hello", transport=transport)
    assert len(attempts) == 1
    assert run["error_category"] == "restricted_model"
    assert "project admin" in run["guidance"]


def test_metadata_check_reports_access_without_claiming_generation(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    result = lab.check_model_access("gemini", "gemini-3.8-flash",
                                    transport=lambda *_: {"name": "models/gemini-3.8-flash",
                                                          "supportedGenerationMethods": ["generateContent"]})
    assert result["accessible"] is True
    assert "response" not in result
    denied = lab.check_model_access("gemini", "missing",
                                    transport=lambda *_: (_ for _ in ()).throw(
                                        lab.ProviderError("gemini", 404, "NOT_FOUND", "Not found")))
    assert denied["category"] == "unavailable_model"


def test_groq_metadata_url_keeps_model_namespace(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key")
    urls = []

    def transport(url, headers):
        urls.append(url)
        return {"id": "openai/gpt-oss-120b"}

    result = lab.check_model_access("groq", transport=transport)
    assert result["accessible"] is True
    assert urls[0].endswith("/models/openai/gpt-oss-120b")


def test_groq_minute_limit_uses_retry_after_and_reports_usage(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key")
    delays = []
    monkeypatch.setattr(lab.time, "sleep", delays.append)
    attempts = []

    def transport(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise lab.ProviderError("groq", 429, "rate_limit_exceeded",
                                    "tokens-per-minute limit 8000, used 7788, requested 405",
                                    retry_after=1.45)
        return {"choices": [{"message": {"content": "Ready"}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50}}

    run = lab.run_live("groq", "hello", transport=transport)
    assert len(attempts) == 2
    assert delays == [1.45]
    assert run["error"] is None
    assert run["token_usage"]["total_tokens"] == 50
    assert run["requests_attempted"] == 2


def test_daily_quota_with_retry_hint_is_not_retried(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    attempts = []

    def transport(*args):
        attempts.append(1)
        raise lab.ProviderError("gemini", 429, "RESOURCE_EXHAUSTED", "Quota exceeded",
                                retry_after=1.0,
                                quota_details="GenerateRequestsPerDayPerProjectPerModel")

    run = lab.run_live("gemini", "hello", transport=transport)
    assert len(attempts) == 1
    assert run["error_category"] == "quota_exhausted"
    assert run["evaluation_status"] == "NOT EVALUATED"
    assert run["retry_after_seconds"] == 1.0
    assert run["token_usage"] is None


def test_ambiguous_or_long_quota_delay_is_not_retried(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key")
    attempts = []

    def ambiguous(*args):
        attempts.append(1)
        raise lab.ProviderError("groq", 429, "rate_limit_exceeded", "Quota exceeded")

    run = lab.run_live("groq", "hello", transport=ambiguous)
    assert len(attempts) == 1 and run["error_category"] == "quota_unknown"

    def long_wait(*args):
        attempts.append(1)
        raise lab.ProviderError("groq", 429, "rate_limit_exceeded", "tokens per minute", retry_after=45)

    run = lab.run_live("groq", "hello", transport=long_wait)
    assert len(attempts) == 2 and run["error_category"] == "rate_limit"


def test_http_retry_headers_and_gemini_retry_info_are_parsed(monkeypatch):
    cases = [
        ("https://api.groq.com/openai/v1/chat/completions",
         {"error": {"code": "rate_limit_exceeded", "message": "tokens per minute"}},
         {"Retry-After": "1.45"}, 1.45, "rate_limit"),
        ("https://generativelanguage.googleapis.com/v1beta/models/x:generateContent",
         {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota exceeded", "details": [
             {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
                 {"quotaId": "GenerateRequestsPerDayPerProjectPerModel"}]},
             {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "1.2s"}]}},
         {}, 1.2, "quota_exhausted"),
    ]
    for url, body, headers, delay, category in cases:
        def fail(request, timeout):
            raise HTTPError(request.full_url, 429, "Too Many Requests", headers,
                            io.BytesIO(json.dumps(body).encode()))

        monkeypatch.setattr(lab, "urlopen", fail)
        with pytest.raises(lab.ProviderError) as caught:
            lab._post(url, {}, {})
        assert caught.value.retry_after == delay
        assert caught.value.category == category


def test_batch_paces_calls_and_skips_limited_provider_without_losing_results():
    cases = [{"id": "a", "utterance": "one"}, {"id": "b", "utterance": "two"}]
    calls, delays = [], []

    def runner(provider, question, model):
        calls.append((provider, question))
        category = "rate_limit" if provider == "groq" else None
        return {"mode": "live", "provider": provider, "model": model, "question": question,
                "error": "limited" if category else None, "error_category": category,
                "evaluation_status": "NOT EVALUATED" if category else "EVALUATED"}

    results = list(lab.batch_runs(cases, [("groq", "g"), ("gemini", "m")],
                                  runner=runner, pause=delays.append))
    assert len(results) == 4
    assert calls == [("groq", "one"), ("gemini", "one"), ("gemini", "two")]
    assert delays == [1.5, 1.5]
    assert results[2][1]["evaluation_status"] == "NOT EVALUATED"
    assert results[2][1]["requests_attempted"] == 0
    assert results[3][1]["evaluation_status"] == "EVALUATED"
