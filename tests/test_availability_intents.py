"""Availability constraints and use-case fulfillment through the production graph."""
import json
from decimal import Decimal
import pytest

from backend.agent.shop_agent import build_agent
from backend.agent.product_context import wants_available
from backend.tools.products import Product
from evaluation import run_live


def item(pid, name, *, stock, price="3600", ram=16, gpu=None):
    return Product(product_id=pid, display_name=name, category="laptop", brand="HP", cpu=None,
                   ram_gb=ram, storage_gb=512, specs={"graphics": gpu} if gpu else {},
                   price=Decimal(price) if price else None, currency="ILS" if price else None,
                   stock_qty=stock)


@pytest.mark.parametrize("question", [
    "Compare available laptops", "Show in-stock phones", "شو المتوفر عندكم؟",
    "بدي لابتوب موجود بالمخزون", "Fi laptop motawfer?", "Biddi HP mawjud hal2",
])
def test_explicit_availability_languages(question):
    assert wants_available(question)


def test_out_of_stock_request_is_not_positive_stock_filter():
    assert not wants_available("Show out of stock laptops")


def ask(question, rows, model_args):
    seen = []
    def llm(messages, tools):
        return {"tool_calls": [{"function": {"name": "search_products", "arguments": json.dumps(model_args)}}]}
    def search(**kwargs):
        seen.append(kwargs)
        # Simulate the tool's approved price and category filters; the graph also guards stock.
        return [p for p in rows if (kwargs.get("max_price_ils") is None or
                (p.price is not None and p.price <= Decimal(str(kwargs["max_price_ils"]))))]
    result = build_agent(llm, search).invoke({"question": question, "history": []})
    return result, seen[0]


def test_available_gaming_compares_two_eligible_products():
    rows = [item("A", "Office model", stock=2), item("B", "Gaming model", stock=1, gpu="RTX 4050"),
            item("C", "Unavailable model", stock=0, gpu="RTX 4060")]
    result, args = ask("Compare available laptops for gaming.", rows, {"category": "laptop"})
    assert args["in_stock_only"] is True
    assert result["trace"]["results"] == ["A", "B"]
    assert "Gaming model" in result["answer"] and "Office model" in result["answer"]
    assert "Unavailable model" not in result["answer"]
    assert "best fit" in result["answer"] and "Compared with" in result["answer"]


def test_generic_comparison_discards_model_invented_brand_filter():
    rows = [item("A", "Office model", stock=2), item("B", "Gaming model", stock=1, gpu="RTX 4050")]
    result, args = ask("Compare available laptops for gaming.", rows,
                       {"query": "ASUS TUF", "brand": "ASUS", "category": "laptop"})
    assert args["query"] == "" and args["brand"] is None
    assert result["trace"]["results"] == ["A", "B"]


def test_comparison_with_one_available_explains_limit():
    rows = [item("A", "Only stocked model", stock=2), item("B", "Sold out model", stock=0)]
    result, _ = ask("Compare available laptops for gaming.", rows, {"category": "laptop"})
    assert result["trace"]["results"] == ["A"]
    assert "Fewer than two" in result["answer"]
    assert "Sold out model" not in result["answer"]


def test_arabic_available_university_filters_zero_and_unknown():
    rows = [item("A", "HP stocked", stock=3), item("B", "HP sold out", stock=0),
            item("C", "HP unknown", stock=None)]
    result, args = ask("بدي لابتوب HP للجامعة، شو المتوفر عندكم؟", rows, {"category": "laptop"})
    assert args["in_stock_only"] is True and args["brand"] == "HP"
    assert result["trace"]["results"] == ["A"]
    assert "HP stocked" in result["answer"]
    assert "HP sold out" not in result["answer"] and "HP unknown" not in result["answer"]
    assert "سعر بيع تجريبي" in result["answer"]
    assert "تخصص" in result["answer"] and "أنسب خيار" not in result["answer"]


def test_mixed_arabizi_budget_yields_programming_recommendation():
    rows = [item("A", "HP work model", stock=2, price="3500", ram=32),
            item("B", "HP basic model", stock=1, price="3800", ram=8),
            item("C", "HP over budget", stock=2, price="4500")]
    result, args = ask("Biddi HP laptop ta7t 4000 shekel للبرمجة", rows, {"category": "laptop"})
    assert args["brand"] == "HP" and args["max_price_ils"] == 4000
    assert result["trace"]["results"] == ["A", "B"]
    assert "HP work model" in result["answer"] and "32GB RAM" in result["answer"]
    assert "أنسب خيار" in result["answer"] and "HP over budget" not in result["answer"]


def test_explicit_ram_storage_filters_are_preserved():
    _, args = ask("Available HP laptop with at least 16GB RAM and at least 512GB storage",
                  [item("A", "HP model", stock=1)], {"category": "laptop", "min_ram_gb": 8})
    assert args["in_stock_only"] is True
    assert args["min_ram_gb"] == 16 and args["min_storage_gb"] == 512
    assert args["brand"] == "HP"


def test_live_checks_reject_out_of_stock_and_listing_only(monkeypatch):
    rows = {"A": item("A", "HP sold out", stock=0), "B": item("B", "HP available", stock=2)}
    monkeypatch.setattr(run_live, "get_product", lambda engine, pid: rows[pid])
    monkeypatch.setattr(run_live, "search_products", lambda engine, **kwargs: [rows["B"]])
    manifest = {c["id"]: c for c in json.loads(run_live.CASES.read_text(encoding="utf-8"))}
    listing = {"answer": "Here is what I found: HP sold out, HP available", "trace": {
        "tool": "search_products", "results": ["A", "B"]}}
    gaming = run_live._checks(manifest["TC-LIVE-04"], [listing], object())
    arabic = run_live._checks(manifest["TC-LIVE-05"], [listing], object())
    mixed = run_live._checks(manifest["TC-LIVE-06"], [listing], object())
    assert gaming["available_only"] is False and gaming["valid_comparison"] is False
    assert arabic["available_only"] is False
    assert mixed["use_case_recommendation"] is False


def test_live_check_rejects_false_no_match_when_approved_view_has_eligible_product(monkeypatch):
    available = item("A", "Approved option", stock=1, price="3500")
    monkeypatch.setattr(run_live, "search_products", lambda engine, **kwargs: [available])
    case = next(c for c in json.loads(run_live.CASES.read_text(encoding="utf-8"))
                if c["category"] == "arabizi_mixed")
    empty = {"answer": "ما لقيت منتج مطابق عنا.", "trace": {
        "tool": "search_products", "results": [],
        "arguments": {"category": "laptop", "brand": "HP", "max_price_ils": 4000}}}
    checks = run_live._checks(case, [empty], object())
    assert checks["no_false_no_match"] is False
