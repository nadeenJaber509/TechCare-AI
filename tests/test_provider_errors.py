"""Real HTTP failures from the model provider, replaced by fakes at the network call.

test_negative_cases.py already shows the agent copes when the model raises RuntimeError.
These tests check the step before it: that groq_llm turns real-looking HTTP errors into
RuntimeError, retries only what it should, and never leaks the key.
"""
from __future__ import annotations

import io
import json
from email.message import Message
from urllib.error import HTTPError, URLError

import pytest

from backend import evaluation_lab
from backend.agent.shop_agent import build_agent, groq_llm

KEY = "gsk_TESTKEY1234567890"


def http_error(status, body, headers=None):
    message = Message()
    for name, value in (headers or {}).items():
        message[name] = value
    return HTTPError("https://api.groq.com/openai/v1/chat/completions", status, "err", message,
                     io.BytesIO(json.dumps(body).encode()))


class FakeNetwork:
    """Replaces urlopen. Each call raises the next error in the list, or returns the final reply."""

    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def __call__(self, request, timeout=None):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return io.BytesIO(json.dumps(outcome).encode())


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(evaluation_lab, "_api_key", lambda name: KEY)
    monkeypatch.setattr(evaluation_lab.time, "sleep", lambda seconds: None)   # no real waiting


def use(monkeypatch, *outcomes):
    network = FakeNetwork(*outcomes)
    monkeypatch.setattr(evaluation_lab, "urlopen", network)
    return network


RATE_LIMIT = {"error": {"message": f"Rate limit reached. Authorization: Bearer {KEY}", "type": "tokens",
                        "code": "rate_limit_exceeded"}}
OK_REPLY = {"choices": [{"message": {"role": "assistant", "content": "Hello"}}]}


def test_a_good_reply_is_returned(monkeypatch):
    network = use(monkeypatch, OK_REPLY)
    assert groq_llm([{"role": "user", "content": "hi"}], [])["content"] == "Hello"
    assert network.calls == 1


def test_429_is_retried_and_then_becomes_a_runtime_error_without_the_key(monkeypatch):
    network = use(monkeypatch, *[http_error(429, RATE_LIMIT, {"retry-after": "1"}) for _ in range(3)])
    with pytest.raises(RuntimeError) as caught:
        groq_llm([{"role": "user", "content": "hi"}], [])
    assert network.calls == 3
    assert KEY not in str(caught.value)


def test_429_that_clears_on_the_second_try_succeeds(monkeypatch):
    network = use(monkeypatch, http_error(429, RATE_LIMIT, {"retry-after": "1"}), OK_REPLY)
    assert groq_llm([{"role": "user", "content": "hi"}], [])["content"] == "Hello"
    assert network.calls == 2


def test_a_long_rate_limit_wait_is_not_retried(monkeypatch):
    network = use(monkeypatch, http_error(429, RATE_LIMIT, {"retry-after": "3600"}))
    with pytest.raises(RuntimeError):
        groq_llm([{"role": "user", "content": "hi"}], [])
    assert network.calls == 1


@pytest.mark.parametrize("status", [401, 500, 503])
def test_other_http_errors_are_not_retried(monkeypatch, status):
    network = use(monkeypatch, http_error(status, {"error": {"message": f"Bearer {KEY}", "code": "x"}}))
    with pytest.raises(RuntimeError) as caught:
        groq_llm([{"role": "user", "content": "hi"}], [])
    assert network.calls == 1
    assert KEY not in str(caught.value)


def test_network_failure_becomes_a_runtime_error(monkeypatch):
    use(monkeypatch, URLError("offline"))
    with pytest.raises(RuntimeError):
        groq_llm([{"role": "user", "content": "hi"}], [])


def test_missing_key_is_a_runtime_error(monkeypatch):
    monkeypatch.setattr(evaluation_lab, "_api_key", lambda name: None)
    with pytest.raises(RuntimeError):
        groq_llm([{"role": "user", "content": "hi"}], [])


@pytest.mark.parametrize("question, expected", [
    ("شو الفرق بين الايفون والسامسونج؟", "مش متاحة"),
    ("Compare the iPhone and the Samsung", "not available"),
])
def test_the_customer_sees_a_calm_message_when_the_provider_is_limited(monkeypatch, question, expected):
    use(monkeypatch, *[http_error(429, RATE_LIMIT, {"retry-after": "1"}) for _ in range(3)])
    agent = build_agent(groq_llm, lambda **kwargs: [])
    answer = agent.invoke({"question": question, "history": []})["answer"]
    assert expected in answer
    assert "429" not in answer and KEY not in answer and "Rate limit" not in answer
