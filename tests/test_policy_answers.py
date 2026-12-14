"""Policy answers with a fake model and a fake retriever. No API key, no model download."""
from __future__ import annotations

from backend.agent.shop_agent import build_agent
from backend.rag.retriever import Passage, PolicyResult

PASSAGE = Passage(source_id="TC-WAR-01", lang="en", title="Warranty",
                  text="The proposed policy covers the same repaired fault for 30 days.", similarity=0.85)
CALL = {"tool_calls": [{"function": {"name": "retrieve_policy", "arguments": "{}"}}]}


def ask(written, found=True, question="How long is the repair warranty?"):
    asked = []

    def llm(messages, tools):
        if tools:                      # first call: choose the tool
            return CALL
        asked.append(messages)         # second call: write the answer
        return {"content": written}

    def retrieve(query):
        return PolicyResult(found=found, passages=[PASSAGE] if found else [])

    result = build_agent(llm, lambda **kw: [], retrieve).invoke({"question": question, "history": []})
    return result["answer"], result["trace"], asked


def test_good_answer_shows_its_source():
    answer, trace, _ = ask("The same fault is covered for 30 days. [TC-WAR-01]")
    assert answer == "The same fault is covered for 30 days.\n\nSource: TC-WAR-01"
    assert trace["cited"] == ["TC-WAR-01"]


def test_arabic_digits_match():
    answer, _, _ = ask("التغطية ٣٠ يوم. [TC-WAR-01]", question="كم مدة ضمان الصيانة؟")
    assert "المصدر: TC-WAR-01" in answer


def test_nothing_retrieved_means_no_second_call():
    answer, _, asked = ask("anything", found=False)
    assert asked == [] and "do not have confirmed information" in answer


def test_answers_without_a_good_source_are_refused():
    for written in ("NOT_FOUND", "Covered for 30 days.", "Covered. [TC-WAR-99]",
                    "Covered for 365 days. [TC-WAR-01]"):
        answer, trace, _ = ask(written)
        assert "do not have confirmed information" in answer and "refused" in trace


def test_one_message_can_ask_price_and_policy():
    def llm(messages, tools):
        if tools:
            return {"tool_calls": [{"function": {
                "name": "search_products",
                "arguments": '{"query": "iphone 13", "policy_question": "Can I return a phone?"}'}}]}
        return {"content": "Returns are not offered now. [TC-WAR-01]"}

    seen = []

    def search(**kwargs):
        seen.append(kwargs)
        return []

    def retrieve(query):
        seen.append(query)
        return PolicyResult(found=True, passages=[PASSAGE])

    result = build_agent(llm, search, retrieve).invoke(
        {"question": "How much is the iPhone 13 and can I return it?", "history": []})
    assert "policy_question" not in seen[0] and seen[1] == "Can I return a phone?"
    assert "Returns are not offered now." in result["answer"]
    assert [c["tool"] for c in result["trace"]["calls"]] == ["search_products", "retrieve_policy"]
