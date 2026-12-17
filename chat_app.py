"""Customer chat page. Run with:  streamlit run chat_app.py"""
from functools import partial
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

from backend.agent.shop_agent import build_agent, groq_llm, is_arabic  # noqa: E402
from backend.db.connection import get_engine  # noqa: E402
from backend.rag.retriever import E5Embedder, PolicyRetriever  # noqa: E402
from backend.tools.products import search_products, get_product  # noqa: E402
from backend.agent.product_context import (
    is_product_followup,
    recommend_from_context,
)
from booking_form import open_booking, render_booking  # noqa: E402


MIN_SIMILARITY = 0.80   # chosen on the 30 development questions (scripts/eval_rag.py)


@st.cache_resource
def engine():
    return get_engine()


@st.cache_resource(show_spinner="Loading...")
def load_agent():
    retriever = PolicyRetriever(E5Embedder(), min_similarity=MIN_SIMILARITY)
    return build_agent(groq_llm, partial(search_products, engine()), partial(retriever.retrieve_policy, k=5))


RTL_CSS = """<style>
[class*="st-key-rtl"] [data-testid="stMarkdownContainer"],
[class*="st-key-rtl"] [data-testid="stCaptionContainer"] { direction: rtl; text-align: right; }
[class*="st-key-rtl"] li { text-align: right; margin: 0.2em 1.2em 0.2em 0 !important; padding: 0 0.4em 0 0 !important; }
[class*="st-key-rtl"] ul { padding: 0; }
[class*="st-key-rtl"] [data-testid="stWidgetLabel"] { direction: rtl; justify-content: flex-start; }
[class*="st-key-rtl"] input, [class*="st-key-rtl"] textarea, [class*="st-key-rtl"] [data-baseweb="select"] { direction: rtl; }
[data-testid="stChatInput"] textarea { unicode-bidi: plaintext; }
</style>"""


def show(text: str, key: str) -> None:
    """Show text right-to-left when it is Arabic. The key gives the box a CSS class."""
    with st.container(key=f"{'rtl' if is_arabic(text) else 'ltr'}-{key}"):
        st.markdown(text)


st.set_page_config(page_title="TechCare")
st.markdown(RTL_CSS, unsafe_allow_html=True)   # fixed CSS only, never user text
st.title("TechCare")
with st.container(key="rtl-about"):
    st.caption("مساعد آلي لمتجر تجريبي.")
st.caption("AI assistant of a demo store.")

history = st.session_state.setdefault("history", [])
for index, message in enumerate(history):
    with st.chat_message(message["role"]):
        show(message["content"], f"msg{index}")
if st.session_state.get("trace"):
    with st.expander("Trace"):
        st.json(st.session_state["trace"])
render_booking(engine())

question = st.chat_input("اكتب سؤالك / Ask a question")
if question:
    with st.chat_message("user"):
        show(question, f"msg{len(history)}")
    with st.spinner("..."):
        previous_ids = st.session_state.get("last_product_ids", [])

        if previous_ids and is_product_followup(question):
            try:
                products = [
                    get_product(engine(), pid)
                    for pid in previous_ids
                ]
                products = [p for p in products if p is not None]

                answer = recommend_from_context(
                    groq_llm, question, products
                )

                result = {
                    "answer": answer or (
                        "ممكن توضح طلبك؟"
                        if is_arabic(question)
                        else "Could you clarify your request?"
                    ),
                    "trace": {
                        "tool": "contextual_recommendation",
                        "results": [p.product_id for p in products]
                    }
                }

            except Exception:
                result = {
                    "answer": (
                        "تعذر إكمال المقارنة حالياً."
                        if is_arabic(question)
                        else "Unable to complete the comparison right now."
                    ),
                    "trace": {"error": "contextual_recommendation_failed"}
                }

        else:
            result = load_agent().invoke({
                "question": question,
                "history": list(history)
            })

            trace = result.get("trace", {})
            calls = trace.get("calls", [trace])

            product_ids = [
                pid
                for call in calls
                if call.get("tool") == "search_products"
                for pid in call.get("results", [])
            ]

            if any(c.get("tool") == "search_products" for c in calls):
                st.session_state["last_product_ids"] = list(
                    dict.fromkeys(product_ids)
                )
    history.append({"role": "user", "content": question})
    history.append({"role": "assistant", "content": result["answer"]})
    st.session_state["trace"] = result.get("trace", {})
    if result.get("booking") is not None:
        open_booking(result["booking"], is_arabic(question))
    st.rerun()
