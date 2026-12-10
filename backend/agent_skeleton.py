"""Deterministic offline LangGraph workflow for the research catalog demo."""

from __future__ import annotations

import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from backend.evaluation_lab import _products, execute_tool


class AgentState(TypedDict, total=False):
    question: str
    route: str
    planned_calls: list[dict]
    calls: list[dict]
    response: str


PRODUCT_ID = re.compile(r"\b(?:LAP|PHN|TAB|ACC)-\d{3}\b", re.I)
POLICY_ID = re.compile(r"\bTC-[A-Z]+-\d+\b", re.I)
POLICY_WORDS = re.compile(r"warrant|return|refund|repair|policy|guarantee|ضمان|كفالة|إرجاع|ارجاع|استرجاع|صيانة|سياسة|daman|kafal|tarjee", re.I)
PRODUCT_WORDS = re.compile(r"laptop|phone|iphone|ipad|tablet|airpods|pencil|controller|mouse|pixel|سامسونج|آيفون|ايفون|آيباد|ايباد|لابتوب|موبايل|تلفون|تابلت|سماعة|ماوس|سعر|price|catalog|كتالوج", re.I)
CATEGORIES = {"laptop": "laptop", "لابتوب": "laptop", "phone": "smartphone", "موبايل": "smartphone",
              "tablet": "tablet", "تابلت": "tablet", "accessor": "accessory", "اكسسوار": "accessory"}


def _product_args(question: str) -> dict[str, str]:
    identifier = PRODUCT_ID.search(question)
    if identifier:
        return {"query": identifier.group().upper()}
    models = {row["model"] for row in _products()}
    matches = [model for model in models if model.casefold() in question.casefold()]
    if matches:
        return {"query": max(matches, key=len)}
    lowered = question.casefold()
    for word, category in CATEGORIES.items():
        if word in lowered:
            return {"category": category}
    return {"query": question.strip()}


def route(state: AgentState) -> AgentState:
    question = state["question"].strip()
    product_id = PRODUCT_ID.search(question)
    policy_id = POLICY_ID.search(question)
    wants_policy = bool(policy_id or POLICY_WORDS.search(question))
    wants_product = bool(product_id or PRODUCT_WORDS.search(question) or
                         any(row["model"].casefold() in question.casefold() for row in _products()))
    planned = []
    if wants_product:
        planned.append({"name": "get_product" if product_id else "search_products",
                        "arguments": _product_args(question)})
    if wants_policy:
        planned.append({"name": "retrieve_policy",
                        "arguments": {"query": policy_id.group().upper() if policy_id else question}})
    return {"route": "deterministic keyword/ID routing", "planned_calls": planned}


def respond(state: AgentState) -> AgentState:
    if not state["planned_calls"]:
        return {"response": "This offline demo handles research products and proposed policies only. Please clarify the request."}
    lines = []
    for call in state["calls"]:
        result = call["result"]
        if result.get("error"):
            lines.append(f"{call['name']} failed: {result['error']}")
        elif call["name"] == "retrieve_policy":
            passages = result.get("passages", [])
            if not passages:
                lines.append("No matching proposed policy passage was found.")
            for passage in passages:
                source = ", ".join(dict.fromkeys(passage["source_ids"]))
                body = passage["text"].split("**English:**", 1)[-1].split("**العربية:**", 1)[0].strip()
                lines.append(f"Proposed demo policy [{source}]: {body[:600]}")
        else:
            products = result.get("products", [])
            if not products:
                lines.append("No matching research catalog record was found; availability is unknown.")
            else:
                names = "; ".join(f"{row['product_id']} — {row['display_name']}" for row in products[:5])
                lines.append(f"Research catalog matches (not approved offers or stock): {names}.")
                if len(products) > 1:
                    lines.append("Please specify the exact variant for a closer lookup.")
    return {"response": "\n".join(lines)}


def build_graph(tool_executor=execute_tool):
    def execute(state: AgentState) -> AgentState:
        calls = []
        for planned in state["planned_calls"]:
            try:
                result = tool_executor(planned["name"], planned["arguments"])
            except Exception as error:
                result = {"error": f"Lookup failed ({type(error).__name__})"}
            calls.append({**planned, "result": result})
        return {"calls": calls}

    graph = StateGraph(AgentState)
    graph.add_node("route", route)
    graph.add_node("execute_tools", execute)
    graph.add_node("respond", respond)
    graph.add_edge(START, "route")
    graph.add_conditional_edges("route", lambda state: "execute_tools" if state["planned_calls"] else "respond")
    graph.add_edge("execute_tools", "respond")
    graph.add_edge("respond", END)
    return graph.compile()


def run_agent(question: str, graph=None) -> dict:
    """Return graph state and actual node updates; no model or scenario labels are read."""
    if not question.strip():
        raise ValueError("question must not be empty")
    state: AgentState = {"question": question.strip()}
    trace = []
    for update in (graph or build_graph()).stream(state, stream_mode="updates"):
        for node, changes in update.items():
            state.update(changes)
            trace.append({"node": node, "update": changes})
    return {**state, "trace": trace, "mode": "deterministic_offline", "llm_used": False}
