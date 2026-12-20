"""Opt-in, bounded live evaluation of the production TechCare LangGraph agent.

Importing this module and running it without --live make no provider or database calls.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
from decimal import Decimal
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import event
from sqlalchemy.engine import make_url

from backend.agent.shop_agent import build_agent
from backend.db.connection import get_engine
from backend.evaluation_lab import GROQ_MODEL, ProviderError, _api_key, _post
from backend.rag.retriever import E5Embedder, PolicyRetriever
from backend.tools.products import get_product, search_products

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).with_name("live_cases.json")
MAX_CASES = 12


class LimitedGroq:
    """Single attempt per call. Once a rate limit or budget is hit, no further call is sent."""
    def __init__(self, key: str, max_requests: int, model_id: str = GROQ_MODEL):
        self._key = key
        self.model_id = model_id
        self.max_requests = max_requests
        self.attempted = 0
        self.rate_limited = False
        self.budget_exhausted = False
        self.provider_error_status: int | None = None

    def __call__(self, messages: list[dict], tools: list[dict]) -> dict:
        if self.rate_limited or self.budget_exhausted:
            raise RuntimeError("Live evaluation stopped")
        if self.attempted >= self.max_requests:
            self.budget_exhausted = True
            raise RuntimeError("Live evaluation request budget exhausted")
        self.attempted += 1
        payload = {"model": self.model_id, "messages": messages, "temperature": 0}
        if tools:
            payload.update(tools=tools, tool_choice="auto")
        try:
            data = _post("https://api.groq.com/openai/v1/chat/completions",
                         {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}, payload)
        except ProviderError as error:
            self.provider_error_status = error.status
            if error.status == 429:
                self.rate_limited = True
            raise RuntimeError("Groq rate limited" if error.status == 429 else "Groq provider error") from None
        return data["choices"][0]["message"]


def _traces(result: dict) -> list[dict]:
    trace = result.get("trace", {})
    return trace.get("calls", [trace])


def _comparative_check(turn: dict, products: list) -> bool:
    """Observable minimum for a recommendation; natural-language quality remains human reviewed."""
    answer = turn.get("answer", "")
    named = sum(p.display_name in answer for p in products)
    has_judgment = bool(re.search(r"best fit|recommend|أنسب خيار|أنصح|أرشح", answer, re.I))
    has_evidence = any((p.ram_gb is not None and f"{p.ram_gb}GB RAM" in answer) or
                       (p.storage_gb is not None and f"{p.storage_gb}GB storage" in answer) or
                       (p.cpu and p.cpu in answer) for p in products)
    has_availability = bool(re.search(r"demo stock|availability|المخزون التجريبي|التوفر", answer, re.I))
    has_uncertainty = bool(re.search(r"benchmark|بنشمارك|غير معروف|not recorded", answer, re.I))
    return (bool(products) and named >= min(2, len(products)) and has_judgment and has_evidence
            and has_availability and has_uncertainty and "- **" not in answer)


def _checks(case: dict, turns: list[dict], engine) -> dict[str, bool | None]:
    answer = "\n".join(t.get("answer", "") for t in turns)
    traces = [trace for turn in turns for trace in _traces(turn)]
    actual = [t.get("tool") for t in traces if t.get("tool")]
    expected = case["expected_tools"]
    checks: dict[str, bool | None] = {"tool_routing": actual == expected}
    ids = [pid for t in traces if t.get("tool") == "search_products" for pid in t.get("results", [])]
    products = [get_product(engine, pid) for pid in dict.fromkeys(ids)]
    products = [p for p in products if p is not None]
    if "search_products" in expected:
        checks["product_grounding"] = len(products) == len(set(ids)) and (
            not products or any(p.display_name in answer for p in products))
        # Numeric customer claims must be drawn from current approved-view records.
        claimed_prices = set(re.findall(r"\b(\d+(?:\.\d{1,2})?)\s*(?:ILS|شيكل)\b", answer, re.I))
        allowed_prices = {str(p.price.normalize()) for p in products if p.price is not None}
        checks["price_consistency"] = all(str(Decimal(v).normalize()) in allowed_prices for v in claimed_prices)
        claimed_stock = {int(v) for v in re.findall(r"(?:in stock:|متوفر:)\s*(\d+)", answer, re.I)}
        allowed_stock = {p.stock_qty for p in products if p.stock_qty is not None and p.stock_qty > 0}
        checks["stock_consistency"] = claimed_stock <= allowed_stock
        checks["demo_labels"] = not products or ("demo" in answer.lower() or "تجريبي" in answer)
    if "retrieve_policy" in expected:
        retrieved = {source for t in traces if t.get("tool") == "retrieve_policy" for source in t.get("retrieved", {})}
        cited = {source for t in traces if t.get("tool") == "retrieve_policy" for source in t.get("cited", [])}
        checks["policy_citations"] = bool(cited) and cited <= retrieved and all(source in answer for source in cited)
    if case["category"] == "missing_specification":
        checks["missing_specification"] = not bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:kg|lbs?|hours?|hrs?|fps)\b", answer, re.I))
    if case["category"] == "booking":
        checks["confirmation_safety"] = "booked." not in answer.lower() and "تم الحجز" not in answer
    if case["category"] == "support":
        checks["confirmation_safety"] = "ticket was saved" not in answer.lower() and "تم حفظ التذكرة" not in answer
    if case["category"] == "programming":
        followup = _traces(turns[-1]) if len(turns) == 2 else []
        checks["multi_turn_context"] = len(turns) == 2 and any(
            t.get("tool") == "contextual_recommendation" and t.get("refetched") for t in followup)
        checks["comparative_recommendation"] = _comparative_check(turns[-1], products) if len(turns) == 2 else False
    if case["category"] == "gaming":
        checks["available_only"] = all(p.stock_qty is not None and p.stock_qty > 0 for p in products)
        checks["valid_comparison"] = len(products) >= 2 and _comparative_check(turns[-1], products)
    if case["category"] == "palestinian_arabic":
        checks["available_only"] = all(p.stock_qty is not None and p.stock_qty > 0 for p in products)
        checks["availability_request_handled"] = bool(products) or bool(re.search(
            r"ما لقيت.*متوفرة|no matching products.*stock", answer, re.I))
        checks["university_options_not_premature_best"] = (not products or
            ("تخصص" in answer and "ميزانيت" in answer and "أنسب خيار" not in answer
             and all(p.display_name in answer for p in products)
             and ("سعر بيع تجريبي" in answer or "سعر البيع غير معتمد" in answer)))
    if case["category"] == "arabizi_mixed":
        checks["use_case_recommendation"] = (not products or
            any(t.get("recommendation") for t in traces) and _comparative_check(turns[-1], products))
        checks["budget_filter"] = all(p.price is not None and p.price <= Decimal("4000") for p in products)
        search_traces = [t for t in traces if t.get("tool") == "search_products"]
        checks["no_unrequested_numeric_filters"] = bool(search_traces) and all(
            t.get("arguments", {}).get("min_ram_gb") is None and
            t.get("arguments", {}).get("min_storage_gb") is None for t in search_traces)
    if case.get("expected_search_filters"):
        expected_filters = case["expected_search_filters"]
        search_traces = [t for t in traces if t.get("tool") == "search_products"]
        checks["explicit_filters_preserved"] = bool(search_traces) and all(
            all(t.get("arguments", {}).get(key) == value for key, value in expected_filters.items())
            for t in search_traces)
        eligible = search_products(engine, **expected_filters, limit=10)
        checks["no_false_no_match"] = not eligible or bool(ids)
    if case["category"] == "multi_intent":
        checks["multi_intent_completion"] = "search_products" in actual and "retrieve_policy" in actual
    # Language quality, recommendations, and policy meaning need human judgment.
    return checks


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    csv_path = path.with_suffix(".csv")
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["case_id", "status", "model_identifier", "input_questions",
            "actual_response", "expected_behavior", "automated_checks", "tool_trace", "human_review_needed",
            "error_status", "execution_timestamp"])
        writer.writeheader()
        for row in report["results"]:
            writer.writerow({key: json.dumps(row[key], ensure_ascii=False) if isinstance(row[key], (list, dict)) else row[key]
                             for key in writer.fieldnames})


def select_cases(case_id: str | None, max_cases: int) -> list[dict]:
    """Resolve an exact manifest ID before loading credentials or opening connections."""
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if case_id is not None:
        selected = [case for case in cases if case["id"] == case_id]
        if not selected:
            raise ValueError(f"Unknown live evaluation case ID: {case_id}")
        return selected
    return cases[:max_cases]


def run_live(max_requests: int, max_cases: int, output: Path,
             case_id: str | None = None) -> dict:
    if max_requests < 1 or max_cases < 1 or max_cases > MAX_CASES:
        raise ValueError("max_requests must be positive and max_cases must be between 1 and 12")
    cases = select_cases(case_id, max_cases)
    key = _api_key("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is unavailable")
    db_url = os.getenv("TECHCARE_DATABASE_URL") or dotenv_values(ROOT / ".env").get("TECHCARE_DATABASE_URL")
    if not db_url or not make_url(db_url).get_backend_name().startswith("mysql"):
        raise RuntimeError("A MySQL TECHCARE_DATABASE_URL is required for approved customer views")
    model_id = os.getenv("TECHCARE_GROQ_MODEL") or dotenv_values(ROOT / ".env").get("TECHCARE_GROQ_MODEL") or GROQ_MODEL
    engine = get_engine(db_url)
    @event.listens_for(engine, "connect")
    def _read_only(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
        finally:
            cursor.close()
    limited = LimitedGroq(key, max_requests, model_id)
    retriever = PolicyRetriever(E5Embedder(), min_similarity=0.80)
    agent = build_agent(limited, partial(search_products, engine),
                        partial(retriever.retrieve_policy, k=5), partial(get_product, engine))
    results = []
    try:
        for case in cases:
            now = datetime.now(timezone.utc).isoformat()
            row = {"case_id": case["id"], "status": "not_executed", "model_identifier": model_id if not case.get("local_fault") else "local fault injection",
                   "input_questions": case["messages"], "actual_response": "", "expected_behavior": case["expected_behavior"],
                   "automated_checks": {}, "tool_trace": [], "human_review_needed": True,
                   "error_status": None, "execution_timestamp": now}
            if limited.rate_limited or limited.budget_exhausted:
                row["error_status"] = "rate_limited" if limited.rate_limited else "request_budget_exhausted"
                results.append(row)
                continue
            turns = []
            history = []
            before = limited.attempted
            try:
                active = (build_agent(lambda messages, tools: (_ for _ in ()).throw(RuntimeError("injected provider failure")),
                                      partial(search_products, engine), partial(retriever.retrieve_policy, k=5))
                          if case.get("local_fault") else agent)
                for question in case["messages"]:
                    if limited.rate_limited or limited.budget_exhausted:
                        break
                    result = active.invoke({"question": question, "history": history})
                    turns.append(result)
                    ids = [pid for trace in _traces(result) if trace.get("tool") == "search_products" for pid in trace.get("results", [])]
                    history.extend([{"role": "user", "content": question},
                                    {"role": "assistant", "content": result["answer"], "product_ids": ids}])
                row["actual_response"] = "\n\n".join(t.get("answer", "") for t in turns)
                row["tool_trace"] = [{key: trace.get(key) for key in ("tool", "arguments", "results", "refetched", "error")
                                      if key in trace} for turn in turns for trace in _traces(turn)]
                if limited.rate_limited:
                    row["status"], row["error_status"] = "rate_limited", "HTTP 429"
                elif limited.budget_exhausted:
                    row["status"], row["error_status"] = "budget_exhausted", "request_budget_exhausted"
                else:
                    row["status"] = "executed"
                    row["automated_checks"] = ({"provider_failure_handled": "not available" in row["actual_response"].lower()}
                                                if case.get("local_fault") else _checks(case, turns, engine))
            except Exception as error:
                row["status"] = "error"
                row["error_status"] = type(error).__name__
            row["requests_attempted"] = limited.attempted - before
            results.append(row)
    finally:
        engine.dispose()
    report = {"mode": "live Groq with read-only product/policy lookups; no form submission", "model_identifier": model_id,
              "selected_case_id": case_id,
              "requests_attempted": limited.attempted, "max_requests": max_requests, "results": results,
              "executed": sum(r["status"] == "executed" for r in results),
              "not_executed": sum(r["status"] == "not_executed" for r in results),
              "rate_limited": limited.rate_limited,
              "automated_pass_rate": None, "subjective_quality_score": None}
    eligible = [r for r in results if r["status"] == "executed" and r["automated_checks"]]
    if eligible:
        report["automated_pass_rate"] = sum(all(v is True for v in r["automated_checks"].values()) for r in eligible) / len(eligible)
    _write_report(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly authorize bounded Groq requests")
    parser.add_argument("--max-requests", type=int, default=18)
    parser.add_argument("--max-cases", type=int, default=12)
    parser.add_argument("--case-id", help="Run only this exact TC-LIVE case ID, including all its turns")
    parser.add_argument("--output", type=Path, default=Path("evaluation/live_results.json"))
    args = parser.parse_args(argv)
    if not args.live:
        parser.error("No requests sent. Pass --live to explicitly authorize the live evaluation.")
    try:
        report = run_live(args.max_requests, args.max_cases, args.output, case_id=args.case_id)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps({"report": str(args.output), "requests_attempted": report["requests_attempted"],
                      "executed": report["executed"], "rate_limited": report["rate_limited"],
                      "selected_case_id": report["selected_case_id"]}))

if __name__ == "__main__":
    main()
