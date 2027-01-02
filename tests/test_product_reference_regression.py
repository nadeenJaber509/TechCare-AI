import pytest

from backend.agent.product_context import is_product_followup


@pytest.mark.parametrize("question", [
    "Is it suitable for programming and AI development?",
    "Is this good for coding?",
    "Can it run Python?",
    "Is this laptop suitable for programming?",
    "Does it support gaming?",
    "Which one is better?",
    "Compare them",
    "هاد منيح للبرمجة؟",
])
def test_product_reference_followup(question):
    assert is_product_followup(question)


@pytest.mark.parametrize("question", [
    "Show me Samsung phones",
    "Find HP laptops under 4000 ILS",
    "I want a new gaming laptop",
    "Show available ASUS laptops",
    "What is the return policy?",
])
def test_new_request_not_product_followup(question):
    assert not is_product_followup(question)


def test_agent_preserves_previous_product():
    from decimal import Decimal
    from backend.agent.shop_agent import build_agent
    from backend.tools.products import Product

    product = Product(
        product_id="LAP-TEST",
        display_name="HP OmniBook X Flip",
        category="laptop",
        brand="HP",
        cpu="Core Ultra 5 226V",
        ram_gb=16,
        storage_gb=512,
        specs={},
        price=Decimal("3850"),
        currency="ILS",
        stock_qty=1,
    )

    def no_llm(*args, **kwargs):
        pytest.fail("Follow-up must not call the LLM")

    def no_search(*args, **kwargs):
        pytest.fail("Follow-up must not start a new search")

    def lookup(pid):
        return product if pid == product.product_id else None

    agent = build_agent(no_llm, no_search, lookup=lookup)

    result = agent.invoke({
        "question": "Is it suitable for programming and AI development?",
        "history": [
            {
                "role": "user",
                "content": "Show available HP laptops under 4000 ILS."
            },
            {
                "role": "assistant",
                "content": "HP OmniBook X Flip",
                "product_ids": ["LAP-TEST"]
            }
        ]
    })

    assert "HP OmniBook X Flip" in result["answer"]
    assert "16GB RAM" in result["answer"]
    assert "512GB storage" in result["answer"]


def test_single_laptop_suitability():
    from decimal import Decimal
    from backend.agent.product_context import recommend_from_context
    from backend.tools.products import Product

    product = Product(
        product_id="LAP-TEST",
        display_name="HP OmniBook X Flip",
        category="laptop",
        brand="HP",
        cpu="Core Ultra 5 226V",
        ram_gb=16,
        storage_gb=512,
        specs={},
        price=Decimal("3850"),
        currency="ILS",
        stock_qty=1,
    )

    answer = recommend_from_context(
        None,
        "Is it suitable for programming and AI development?",
        [product],
    )

    assert "everyday programming" in answer
    assert "heavy local model training is not confirmed" in answer
    assert "Cloud-based AI" in answer
