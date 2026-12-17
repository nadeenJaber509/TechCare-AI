"""Offline graph behavior and honest trace boundaries."""

from backend.agent_skeleton import build_graph, run_agent


def test_product_lookup_has_real_graph_trace():
    result = run_agent("Tell me about PHN-002")
    assert result["llm_used"] is False
    assert [step["node"] for step in result["trace"]] == ["route", "execute_tools", "respond"]
    assert [call["name"] for call in result["calls"]] == ["get_product"]
    assert result["calls"][0]["result"]["products"][0]["product_id"] == "PHN-002"
    assert "not approved offers or stock" in result["response"]


def test_free_text_product_search_uses_catalog_model():
    result = run_agent("Find iPhone 13 in the research catalog")
    assert result["planned_calls"] == [{"name": "search_products", "arguments": {"query": "iPhone 13"}}]
    assert [row["product_id"] for row in result["calls"][0]["result"]["products"]] == ["PHN-002"]


def test_policy_question_cites_proposed_source():
    result = run_agent("What does TC-WAR-01 say?")
    assert [call["name"] for call in result["calls"]] == ["retrieve_policy"]
    assert "TC-WAR-01" in result["response"]
    assert "Proposed demo policy" in result["response"]


def test_multi_tool_question_executes_both_in_order():
    result = run_agent("What is the warranty policy for PHN-002?")
    assert [call["name"] for call in result["calls"]] == ["get_product", "retrieve_policy"]
    assert "PHN-002" in result["response"] and "TC-WAR-01" in result["response"]


def test_no_result_and_unsupported_routes():
    missing = run_agent("Do you have Pixel 9 in the catalog?")
    assert [call["name"] for call in missing["calls"]] == ["search_products"]
    assert missing["calls"][0]["result"]["products"] == []
    assert "No matching research catalog record" in missing["response"]
    unsupported = run_agent("Will it rain tomorrow?")
    assert [step["node"] for step in unsupported["trace"]] == ["route", "respond"]
    assert unsupported["planned_calls"] == []


def test_tool_exception_is_visible_and_does_not_invent_an_answer():
    def broken_tool(name, arguments):
        raise OSError("private path")

    result = run_agent("PHN-002", graph=build_graph(tool_executor=broken_tool))
    assert result["calls"][0]["result"] == {"error": "Lookup failed (OSError)"}
    assert "private path" not in str(result)
    assert "get_product failed" in result["response"]
