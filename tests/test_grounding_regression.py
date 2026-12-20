from decimal import Decimal
from backend.agent.product_context import recommend_from_context, restore_product_ids
from backend.agent.shop_agent import build_agent
from backend.tools.products import Product
from evaluation.run_offline import run


def product(pid, stock, graphics=None):
    return Product(product_id=pid, display_name=pid, category="laptop", brand="HP", cpu=None,
                   ram_gb=16, storage_gb=512, specs={"graphics": graphics} if graphics else {},
                   price=Decimal("3600"), currency="ILS", stock_qty=stock)


def test_gaming_never_presents_out_of_stock_as_available():
    answer = recommend_from_context(None, "Which one for gaming?", [product("office", 2), product("gaming", 0, "RTX 4050")])
    assert "**office** is the best fit" in answer
    assert "**gaming**" in answer and "not in fictional demo stock" in answer


def test_comparison_does_not_repeat_invented_model_fact():
    answer = recommend_from_context(None, "Compare them for programming", [product("LAP-001", 2)])
    assert "FPS" not in answer and "battery" not in answer and "benchmark" in answer


def test_restore_filters_old_approval():
    history = [{"role": "assistant", "product_ids": ["LAP-001", "BAD"]}]
    assert restore_product_ids(history, lambda pid: product(pid, 1) if pid == "LAP-001" else None) == ["LAP-001"]


def test_multi_tool_response_handles_booking_and_support_without_saving():
    reply = {"tool_calls": [{"function": {"name": "start_repair_booking", "arguments": '{"problem":"broken"}'}},
                            {"function": {"name": "start_support_ticket", "arguments": "{}"}}]}
    agent = build_agent(lambda messages, tools: reply, lambda **kw: [])
    result = agent.invoke({"question": "My laptop is broken; can I book repair or talk to staff?", "history": []})
    assert len(result["trace"]["calls"]) == 2
    assert "saved" not in result["answer"].lower() or "nothing is saved" in result["answer"].lower()


def test_dataset_runner_executes():
    report = run()
    assert report["dataset_structural_validation"]["total"] == 180
    assert report["deterministic_behavioral_evaluation"]["total"] == 72
    assert len(report["structural_only_case_ids"]) == 108
