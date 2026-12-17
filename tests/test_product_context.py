from decimal import Decimal

import pytest

from backend.agent.product_context import (
    is_product_followup,
    recommend_from_context,
)
from backend.tools.products import Product


@pytest.mark.parametrize("question", [
    "أي واحد فيهم أحسن للبرمجة؟",
    "قارن بينهم للألعاب",
    "شو الأرخص فيهم؟",
    "Which one is better?",
    "Compare them",
])
def test_detect_product_followup(question):
    assert is_product_followup(question)


def test_new_search_is_not_followup():
    assert not is_product_followup("بدي لابتوب HP")


def make_product(pid, name, price):
    return Product(
        product_id=pid,
        display_name=name,
        category="laptop",
        brand="HP",
        cpu=None,
        ram_gb=16,
        storage_gb=512,
        specs={},
        price=Decimal(price),
        currency="ILS",
        stock_qty=1,
    )


def test_cheapest_uses_database_price():
    products = [
        make_product("LAP-013", "HP OmniBook", "3500"),
        make_product("LAP-002", "HP Victus", "3600"),
    ]

    def no_llm(*args):
        pytest.fail("Cheapest selection must not call the LLM")

    answer = recommend_from_context(
        no_llm, "شو الأرخص فيهم؟", products
    )

    assert "HP OmniBook" in answer
    assert "3500" in answer
    assert "3600" not in answer


def test_empty_context():
    answer = recommend_from_context(
        None, "قارن بينهم", []
    )
    assert "ما عندي" in answer


def test_recommendation_receives_product_facts():
    products = [
        make_product("LAP-013", "HP OmniBook", "3500")
    ]

    def fake_llm(messages, tools):
        assert "HP OmniBook" in messages[-1]["content"]
        assert "3500" in messages[-1]["content"]
        assert tools == []
        return {"content": "HP OmniBook مناسب للبرمجة."}

    answer = recommend_from_context(
        fake_llm, "أي واحد فيهم أحسن للبرمجة؟", products
    )
    assert "HP OmniBook" in answer
