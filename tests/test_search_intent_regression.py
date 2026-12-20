"""Reproduce overconstrained model arguments against a strict approved-view fixture."""
import json
from decimal import Decimal

from backend.agent.shop_agent import build_agent
from backend.tools.products import Product


def product(pid, name, price, stock, ram, storage):
    return Product(product_id=pid, display_name=name, category="laptop", brand="HP",
                   cpu=None, ram_gb=ram, storage_gb=storage, specs={}, price=Decimal(price),
                   currency="ILS", stock_qty=stock)


CATALOG = [
    product("LAP-013", "HP OmniBook X Flip 14-fm0013dx", "3500", 1, 16, 512),
    product("LAP-002", "HP Victus 15-fa2082wm", "3600", 0, 16, 512),
    product("LAP-001", "HP OmniBook X Flip 16-as0023dx", "4950", 5, 16, 1024),
]


def strict_search(**args):
    rows = CATALOG
    for word in args.get("query", "").split():
        rows = [p for p in rows if word.casefold() in (p.brand + " " + p.display_name).casefold()]
    if args.get("category"):
        rows = [p for p in rows if p.category == args["category"]]
    if args.get("brand"):
        rows = [p for p in rows if p.brand.casefold() == args["brand"].casefold()]
    if args.get("max_price_ils") is not None:
        rows = [p for p in rows if p.price <= Decimal(str(args["max_price_ils"]))]
    if args.get("min_ram_gb") is not None:
        rows = [p for p in rows if p.ram_gb >= args["min_ram_gb"]]
    if args.get("min_storage_gb") is not None:
        rows = [p for p in rows if p.storage_gb >= args["min_storage_gb"]]
    if args.get("in_stock_only"):
        rows = [p for p in rows if p.stock_qty and p.stock_qty > 0]
    return rows


def ask(question, model_args):
    seen = []
    def search(**kwargs):
        seen.append(kwargs)
        return strict_search(**kwargs)
    def llm(messages, tools):
        return {"tool_calls": [{"function": {"name": "search_products", "arguments": json.dumps(model_args)}}]}
    result = build_agent(llm, search).invoke({"question": question, "history": []})
    return result, seen[0]


def test_mixed_arabizi_removes_only_unrequested_constraints():
    question = "Biddi HP laptop ta7t 4000 shekel للبرمجة"
    result, args = ask(question, {"query": "HP laptop ta7t 4000 shekel programming",
        "category": "laptop", "brand": "HP", "max_price_ils": 3000,
        "min_ram_gb": 32, "min_storage_gb": 1024, "in_stock_only": True})
    assert args["query"] == "HP"
    assert args["category"] == "laptop" and args["brand"] == "HP"
    assert args["max_price_ils"] == 4000
    assert args["min_ram_gb"] is None and args["min_storage_gb"] is None
    assert args["in_stock_only"] is False
    assert result["trace"]["results"] == ["LAP-013", "LAP-002"]
    assert "أنسب خيار" in result["answer"] and "ما لقيت" not in result["answer"]


def test_generic_university_availability_lists_options_without_best_claim():
    question = "بدي لابتوب HP للجامعة، شو المتوفر عندكم؟"
    result, args = ask(question, {"query": "HP university", "category": "laptop", "min_ram_gb": 32})
    assert args["query"] == "HP" and args["min_ram_gb"] is None
    assert args["in_stock_only"] is True
    assert result["trace"]["results"] == ["LAP-013", "LAP-001"]
    assert "3500 شيكل" in result["answer"] and "4950 شيكل" in result["answer"]
    assert "تخصص" in result["answer"] and "ميزانيت" in result["answer"]
    assert "أنسب خيار" not in result["answer"] and "Victus" not in result["answer"]


def test_explicit_model_and_minimum_specs_remain_binding():
    result, args = ask("HP OmniBook with at least 16GB RAM and at least 512GB storage",
                       {"query": "HP OmniBook programming", "category": "laptop", "min_ram_gb": 32})
    assert args["query"] == "HP OmniBook"
    assert args["min_ram_gb"] == 16 and args["min_storage_gb"] == 512
    assert result["trace"]["results"] == ["LAP-013", "LAP-001"]
