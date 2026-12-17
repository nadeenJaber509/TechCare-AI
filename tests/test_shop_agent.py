"""Agent tests with a fake model and a fake catalog. No API key, no database."""
from __future__ import annotations

import json
from decimal import Decimal

from backend.agent.shop_agent import build_agent
from backend.tools.products import Product

IPHONE = Product(product_id="PHN-002", display_name="Apple iPhone 13 128GB", category="smartphone",
                 brand="Apple", cpu=None, ram_gb=None, storage_gb=128, specs={},
                 price=Decimal("2000.00"), currency="ILS", stock_qty=2)


def tool_call(arguments, name="search_products"):
    body = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return {"content": None, "tool_calls": [{"function": {"name": name, "arguments": body}}]}


def ask(reply, question="كم سعر الايفون 13؟", products=(IPHONE,)):
    seen = []

    def search(**kwargs):
        seen.append(kwargs)
        return list(products)

    agent = build_agent(lambda messages, tools: reply, search)
    return agent.invoke({"question": question, "history": []}), seen


def test_price_comes_from_the_tool():
    result, seen = ask(tool_call({"query": "iphone 13"}))
    assert seen[0]["query"] == "iphone 13"
    assert "2000 شيكل" in result["answer"] and "متوفر: 2" in result["answer"]


def test_english_question_gets_english_answer():
    result, _ = ask(tool_call({"query": "iphone 13"}), question="How much is the iPhone 13?")
    assert "TechCare demo selling price: 2000 ILS" in result["answer"]
    assert "fictional demo inventory: in stock: 2" in result["answer"]
    assert "128GB storage" in result["answer"]


def test_missing_selling_price_is_not_filled_from_reference_evidence():
    product = IPHONE.model_copy(update={"price": None, "currency": None,
                                        "specs": {"display": "OLED", "display_in": 6.1, "anc": True}})
    answer = build_agent(lambda messages, tools: tool_call({"query": "iphone"}),
                         lambda **kwargs: [product]).invoke(
                             {"question": "Tell me about this phone", "history": []})["answer"]
    assert "selling price not approved" in answer
    assert "Display: OLED" in answer and "Display: 6.1 in" in answer
    assert "Active noise cancellation: yes" in answer
    assert "ILS" not in answer


def test_no_match():
    result, _ = ask(tool_call({"query": "nokia"}), products=())
    assert "ما لقيت" in result["answer"]


def test_invented_price_in_free_text_is_blocked():
    result, seen = ask({"content": "سعره 1500 شيكل"})
    assert seen == [] and "1500" not in result["answer"]


def test_greeting_is_passed_through():
    result, _ = ask({"content": "أهلاً، كيف بقدر أساعدك؟"}, question="مرحبا")
    assert result["answer"] == "أهلاً، كيف بقدر أساعدك؟"


def test_bad_arguments_do_not_reach_the_database():
    for reply in (tool_call("{not json"), tool_call({"sql": "DROP TABLE products"}),
                  tool_call({"query": "x"}, name="delete_all")):
        result, seen = ask(reply)
        assert seen == [] and "error" in result["trace"]


def test_model_failure_gives_a_safe_message():
    def broken(messages, tools):
        raise RuntimeError("rate limit")

    agent = build_agent(broken, lambda **kwargs: [])
    result = agent.invoke({"question": "hi", "history": []})
    assert "not available" in result["answer"] and result["trace"]["error"] == "rate limit"
