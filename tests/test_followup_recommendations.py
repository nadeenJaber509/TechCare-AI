"""Production LangGraph follow-ups use fresh approved records and make a judgment."""
from decimal import Decimal

from backend.agent.shop_agent import build_agent
from backend.tools.products import Product
from evaluation import run_live
from evaluation.run_live import _comparative_check


def product(pid, name, *, ram=16, storage=512, stock=2, gpu=None, price="3600"):
    return Product(product_id=pid, display_name=name, category="laptop", brand="HP", cpu=None,
                   ram_gb=ram, storage_gb=storage, specs={"graphics": gpu} if gpu else {},
                   price=Decimal(price), currency="ILS", stock_qty=stock)


def agent_with_products(current):
    calls = []
    def model(messages, tools):
        calls.append("model")
        return {"tool_calls": [{"function": {"name": "search_products", "arguments": '{"category":"laptop"}'}}]}
    def lookup(pid):
        calls.append(("lookup", pid))
        return current.get(pid)
    agent = build_agent(model, lambda **kwargs: list(current.values()), lookup=lookup)
    return agent, calls


def first_and_followup(agent, question):
    first = agent.invoke({"question": "Show laptops", "history": []})
    ids = first["trace"]["results"]
    history = [{"role": "user", "content": "Show laptops"},
               {"role": "assistant", "content": first["answer"], "product_ids": ids}]
    second = agent.invoke({"question": question, "history": history})
    return first, second


def test_programming_followup_refetches_and_compares():
    products = {"A": product("A", "Study laptop", ram=32, stock=2),
                "B": product("B", "Gaming laptop", ram=16, stock=0, gpu="RTX 4050")}
    agent, calls = agent_with_products(products)
    _, second = first_and_followup(agent, "Which one of those is best for programming?")
    assert calls.count("model") == 1
    assert ("lookup", "A") in calls and ("lookup", "B") in calls
    assert second["trace"]["tool"] == "contextual_recommendation"
    assert _comparative_check(second, list(products.values()))
    assert "32GB RAM" in second["answer"] and "out of stock" not in second["answer"]


def test_gaming_followup_uses_gpu_when_available():
    products = {"A": product("A", "Office laptop", stock=2),
                "B": product("B", "Gaming laptop", stock=2, gpu="RTX 4050")}
    agent, _ = agent_with_products(products)
    _, second = first_and_followup(agent, "Which one is best for gaming?")
    assert "Gaming laptop" in second["answer"] and "RTX 4050" in second["answer"]
    assert _comparative_check(second, list(products.values()))


def test_arabic_and_arabizi_followups_keep_approved_context():
    products = {"A": product("A", "Office laptop", stock=2),
                "B": product("B", "Gaming laptop", stock=0, gpu="RTX 4050")}
    for question in ("أي واحد فيهم أحسن للألعاب؟", "Min feehom a7san lal gaming?"):
        agent, _ = agent_with_products(products)
        _, second = first_and_followup(agent, question)
        assert second["trace"]["tool"] == "contextual_recommendation"
        assert "Office laptop" in second["answer"]
        assert "- **" not in second["answer"]


def test_followup_drops_unapproved_product_and_uses_current_stock():
    current = {"A": product("A", "Current laptop", stock=0)}
    agent, calls = agent_with_products(current)
    history = [{"role": "assistant", "content": "Old offer", "product_ids": ["A", "REVOKED"]}]
    result = agent.invoke({"question": "Which one of those is best for programming?", "history": history})
    assert ("lookup", "REVOKED") in calls
    assert result["trace"]["results"] == ["A"]
    assert "out of stock in fictional demo inventory" in result["answer"]
    assert "REVOKED" not in result["answer"]


def test_battery_followup_states_uncertainty():
    products = {"A": product("A", "Current laptop")}
    agent, _ = agent_with_products(products)
    _, result = first_and_followup(agent, "Which one has better battery life?")
    assert "Battery life is not recorded" in result["answer"]


def test_repeated_listing_fails_live_comparative_check():
    products = [product("A", "Office laptop"), product("B", "Gaming laptop")]
    repeated = {"answer": "Here is what I found:\n- **Office laptop**: 3600 ILS\n- **Gaming laptop**: 3600 ILS"}
    assert not _comparative_check(repeated, products)


def test_live_03_scores_repeated_second_listing_as_failure(monkeypatch):
    products = [product("A", "Office laptop"), product("B", "Gaming laptop")]
    monkeypatch.setattr(run_live, "get_product", lambda engine, pid: next(p for p in products if p.product_id == pid))
    case = next(c for c in __import__("json").loads(run_live.CASES.read_text(encoding="utf-8")) if c["id"] == "TC-LIVE-03")
    listing = "Here is what I found:\n- **Office laptop**: 3600 ILS\n- **Gaming laptop**: 3600 ILS"
    turns = [{"answer": listing, "trace": {"tool": "search_products", "results": ["A", "B"]}},
             {"answer": listing, "trace": {"tool": "search_products", "results": ["A", "B"]}}]
    checks = run_live._checks(case, turns, object())
    assert checks["multi_turn_context"] is False
    assert checks["comparative_recommendation"] is False
    assert checks["tool_routing"] is False
