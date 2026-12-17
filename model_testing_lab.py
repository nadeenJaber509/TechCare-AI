"""Run with: streamlit run model_testing_lab.py"""

import csv
import io
import json

import streamlit as st

from backend.agent_skeleton import run_agent
from backend.evaluation_lab import GEMINI_MODEL, GROQ_MODEL, batch_runs, check_model_access, run_demo, run_live, scenarios, score


st.set_page_config(page_title="TechCare Model Testing Lab", layout="wide")
st.title("TechCare Model Testing Lab")
st.caption("Research catalog and proposed fictional policies. No TechCare stock or team-approved offers.")
cases = scenarios()
by_id = {case["id"]: case for case in cases}

mode = st.radio("Execution", ["Offline demo", "Live API"], horizontal=True)
selection = st.selectbox("Provider", ["Compare both", "Gemini", "Groq"], disabled=mode == "Offline demo")
with st.expander("Models and credentials", expanded=False):
    gemini_model = st.selectbox("Gemini model ID",
                                list(dict.fromkeys((GEMINI_MODEL, "gemini-3.8-flash", "gemini-4-hydrogen"))),
                                accept_new_options=True)
    groq_model = st.text_input("Groq model ID", GROQ_MODEL)
    st.caption("Live mode reads GEMINI_API_KEY and GROQ_API_KEY from the environment or root .env. Keys are never displayed.")
    if st.button("Check model access (metadata only)", disabled=mode != "Live API"):
        selected = ["gemini", "groq"] if selection == "Compare both" else [selection.lower()]
        st.session_state["model_access"] = [check_model_access(provider, gemini_model if provider == "gemini" else groq_model)
                                            for provider in selected]
    for check in st.session_state.get("model_access", []):
        st.write(f"{check['provider'].title()} · {check['model']}: {'metadata accessible' if check['accessible'] else 'check failed'}")
        if check["error"]:
            st.warning(check["error"])
        if check["guidance"]:
            st.caption(check["guidance"])
    if st.session_state.get("model_access"):
        st.caption("Metadata access does not prove generation, tool calling, or available quota.")

tab_single, tab_batch, tab_agent = st.tabs(["Question", "Small batch", "Agent Demo"])


def providers():
    return ["gemini", "groq"] if selection == "Compare both" else [selection.lower()]


def evaluate(case, question):
    if mode == "Offline demo":
        return [run_demo(question, case)]
    result = []
    for provider in providers():
        run = run_live(provider, question, gemini_model if provider == "gemini" else groq_model)
        if case:
            run["score"] = score(case, run)
        result.append(run)
    return result


def show(run, case):
    st.subheader(f"{run['provider'].title()} · {run['model'] or 'scripted fixture'}")
    if run["mode"] == "demo":
        st.info("Offline fixture preview. No provider was called; this is not a benchmark result.")
    if run["error"]:
        st.error(run["error"])
        if run.get("guidance"):
            st.caption(run["guidance"])
        st.warning("NOT EVALUATED — no model-quality score is assigned to this run.")
    st.write("Latency:", f"{run['latency_ms']} ms" if run["latency_ms"] is not None else "not measured")
    if run["mode"] == "live":
        st.write("API attempts:", run.get("requests_attempted", 0))
        st.write("Provider token usage:", run.get("token_usage") or "not reported")
        if run.get("retry_after_seconds") is not None:
            st.caption(f"Provider retry guidance: {run['retry_after_seconds']:.2f} seconds")
    if case:
        st.write("Expected tools:", case["expected_tool"])
        st.json({"expected_facts": case["expected_facts"], "expected_outcome": case["expected_outcome"]})
    st.write("Actual model tool calls:" if run["mode"] == "live" else "Scripted fixture calls:",
             [call["name"] for call in run["calls"]])
    for index, call in enumerate(run["calls"], 1):
        with st.expander(f"Call {index}: {call['name']}"):
            st.write("Arguments")
            st.json(call["arguments"])
            st.write("Tool execution result")
            st.json(call["result"])
    st.write("Final response")
    st.text(run["response"] or "(none)")
    if "score" in run:
        st.write("Automated checks (not a correctness verdict)")
        st.json(run["score"])
        st.caption("Argument anchors check returned IDs and explicit filters. Factual response quality requires human review.")


with tab_single:
    case_id = st.selectbox("Scenario (optional)", ["Custom question"] + list(by_id))
    case = by_id.get(case_id)
    question = st.text_area("Customer question", value=case["utterance"] if case else "", key=f"question-{case_id}")
    if mode == "Offline demo" and not case:
        st.caption("Custom text is sent to a local lexical catalog search only; no model interprets it.")
    if st.button("Run question", disabled=not question.strip()):
        st.session_state["single"] = (case_id, evaluate(case, question.strip()))
    if "single" in st.session_state:
        saved_id, runs = st.session_state["single"]
        saved_case = by_id.get(saved_id)
        columns = st.columns(len(runs))
        for column, run in zip(columns, runs):
            with column:
                show(run, saved_case)
        st.download_button("Export run JSON", json.dumps(runs, ensure_ascii=False, indent=2),
                           "techcare-lab-run.json", "application/json")

with tab_batch:
    chosen = st.multiselect("Scenarios (maximum 5 per run)", list(by_id), default=list(by_id)[:3],
                            format_func=lambda ident: f"{ident} · {by_id[ident]['intent']}")
    if st.button("Run batch", disabled=not chosen or len(chosen) > 5):
        st.session_state["batch"] = []
        if mode == "Offline demo":
            st.session_state["batch"] = [(ident, run_demo(by_id[ident]["utterance"], by_id[ident])) for ident in chosen]
        else:
            models = [(provider, gemini_model if provider == "gemini" else groq_model) for provider in providers()]
            try:
                for ident, run in batch_runs([by_id[ident] for ident in chosen], models):
                    run["score"] = score(by_id[ident], run)
                    st.session_state["batch"].append((ident, run))
            except Exception:
                st.error("Batch stopped after a local error. Earlier results remain available below.")
    if len(chosen) > 5:
        st.warning("Select at most five scenarios to limit API use and rate-limit errors.")
    if "batch" in st.session_state:
        batch = st.session_state["batch"]
        rows = []
        for ident, run in batch:
            checks = run.get("score", {})
            usage = run.get("token_usage") or {}
            rows.append({"scenario_id": ident, "mode": run["mode"], "provider": run["provider"],
                         "model": run["model"], "status": run.get("evaluation_status", "NOT EVALUATED"),
                         "tool_selection": checks.get("tool_selection"),
                         "argument_anchors": checks.get("argument_anchors"),
                         "policy_sources": checks.get("policy_sources"),
                         "latency_ms": run["latency_ms"], "api_attempts": run.get("requests_attempted"),
                         "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                         "total_tokens": usage.get("total_tokens"), "error": run["error"],
                         "error_category": run.get("error_category"), "guidance": run.get("guidance"),
                         "grounding_flags": ", ".join(checks.get("grounding_flags", []))})
        if not rows:
            st.info("No batch results were produced.")
            st.stop()
        st.dataframe(rows, use_container_width=True)
        if mode == "Offline demo":
            st.info("Fixture rows are previews only and excluded from benchmark metrics.")
        else:
            completed = [row for row in rows if row["status"] == "EVALUATED"]
            st.write(f"Evaluated: {len(completed)}/{len(rows)} · NOT EVALUATED: {len(rows) - len(completed)}")
            if completed:
                st.write(f"Exact tool selection: {sum(row['tool_selection'] is True for row in completed)}/{len(completed)}")
                st.write("All response facts and policy interpretations still require human review.")
        st.download_button("Export batch JSON", json.dumps(batch, ensure_ascii=False, indent=2),
                           "techcare-lab-batch.json", "application/json")
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
        st.download_button("Export summary CSV", output.getvalue(), "techcare-lab-summary.csv", "text/csv")

with tab_agent:
    st.caption("Deterministic offline LangGraph routing and response; no LLM, API key, MySQL, or benchmark score.")
    agent_case_id = st.selectbox("Agent demo scenario (optional)", ["Custom question"] + list(by_id))
    agent_case = by_id.get(agent_case_id)
    agent_question = st.text_area("Agent demo question", value=agent_case["utterance"] if agent_case else "",
                                  key=f"agent-question-{agent_case_id}")
    if st.button("Run Agent Demo", disabled=not agent_question.strip()):
        st.session_state["agent_demo"] = run_agent(agent_question)
    if "agent_demo" in st.session_state:
        result = st.session_state["agent_demo"]
        st.write("Deterministic route:", result["route"])
        st.write("Planned calls:")
        st.json(result["planned_calls"])
        st.write("Actual graph node updates and tool results:")
        st.json(result["trace"])
        st.write("Template response:")
        st.text(result["response"])
