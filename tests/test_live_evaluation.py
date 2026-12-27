"""Live runner safety tests. All provider calls are replaced locally."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from backend.evaluation_lab import ProviderError
from evaluation import run_live

ROOT = Path(__file__).resolve().parents[1]


def test_live_flag_required_and_no_report_written(tmp_path):
    output = tmp_path / "report.json"
    done = subprocess.run([sys.executable, "evaluation/run_live.py", "--case-id", "TC-LIVE-03",
                           "--output", str(output)],
                          cwd=ROOT, capture_output=True, text=True, env={"PYTHONPATH": str(ROOT), **{k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "USERPROFILE", "HOMEDRIVE", "HOMEPATH")}})
    assert done.returncode == 2
    assert "--live" in done.stderr
    assert not output.exists()


def test_exact_case_selection_keeps_all_turns():
    selected = run_live.select_cases("TC-LIVE-03", 1)
    assert len(selected) == 1
    assert selected[0]["id"] == "TC-LIVE-03"
    assert len(selected[0]["messages"]) == 2
    assert run_live.select_cases(None, 2)[-1]["id"] == "TC-LIVE-02"


def test_unknown_case_rejected_before_credentials_or_api(monkeypatch, tmp_path):
    monkeypatch.setattr(run_live, "_api_key", lambda name: pytest.fail("credentials must not be read"))
    with pytest.raises(ValueError, match="Unknown live evaluation case ID: TC-LIVE-999"):
        run_live.run_live(3, 12, tmp_path / "report.json", case_id="TC-LIVE-999")
    assert not (tmp_path / "report.json").exists()


def test_selected_local_case_writes_only_one_result_without_api(monkeypatch, tmp_path):
    monkeypatch.setenv("TECHCARE_DATABASE_URL", "mysql+pymysql://example:example@localhost/techcare_test")
    monkeypatch.setattr(run_live, "_api_key", lambda name: "fixture-key")
    monkeypatch.setattr(run_live, "_post", lambda *args: pytest.fail("Groq must not be called"))
    monkeypatch.setattr(run_live, "get_engine", lambda url: create_engine("sqlite+pysqlite:///:memory:"))
    monkeypatch.setattr(run_live, "E5Embedder", lambda: object())
    monkeypatch.setattr(run_live, "PolicyRetriever", lambda *args, **kwargs: type(
        "Retriever", (), {"retrieve_policy": lambda self, query, k=5: None})())
    output = tmp_path / "single.json"
    report = run_live.run_live(3, 1, output, case_id="TC-LIVE-12")
    assert report["selected_case_id"] == "TC-LIVE-12"
    assert report["requests_attempted"] == 0
    assert [row["case_id"] for row in report["results"]] == ["TC-LIVE-12"]
    assert json.loads(output.read_text())["selected_case_id"] == "TC-LIVE-12"


def test_12_distinct_manifest_cases():
    cases = json.loads(run_live.CASES.read_text(encoding="utf-8"))
    assert len(cases) == 12
    assert len({case["id"] for case in cases}) == 12
    assert len({tuple(case["messages"]) for case in cases}) == 12
    assert cases[-1]["local_fault"] is True


def test_request_budget_blocks_second_call(monkeypatch):
    sent = []
    monkeypatch.setattr(run_live, "_post", lambda url, headers, payload: (sent.append(payload) or
                          {"choices": [{"message": {"content": "ok"}}]}))
    llm = run_live.LimitedGroq("secret", 1)
    assert llm([{"role": "user", "content": "hi"}], []) == {"content": "ok"}
    with pytest.raises(RuntimeError, match="budget"):
        llm([{"role": "user", "content": "again"}], [])
    assert len(sent) == 1 and llm.budget_exhausted


def test_429_stops_without_retry(monkeypatch):
    attempts = []
    def limited(url, headers, payload):
        attempts.append(1)
        raise ProviderError("groq", 429, "rate_limit", "try later", retry_after=30)
    monkeypatch.setattr(run_live, "_post", limited)
    llm = run_live.LimitedGroq("secret", 5)
    with pytest.raises(RuntimeError, match="rate limited"):
        llm([{"role": "user", "content": "hi"}], [])
    with pytest.raises(RuntimeError, match="stopped"):
        llm([{"role": "user", "content": "again"}], [])
    assert len(attempts) == 1 and llm.rate_limited and llm.attempted == 1
