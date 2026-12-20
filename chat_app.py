"""Customer chat page. Run with:  streamlit run chat_app.py"""
from functools import partial
from html import escape
from pathlib import Path
import uuid
import os
import hashlib

import streamlit as st
from dotenv import load_dotenv
from sqlalchemy.exc import SQLAlchemyError

load_dotenv(Path(__file__).with_name(".env"))

from backend.agent.shop_agent import build_agent, groq_llm, is_arabic  # noqa: E402
from backend.agent.support_flow import support_intent  # noqa: E402
from backend.db.connection import get_engine  # noqa: E402
from backend.db.conversations import ConversationRepository, ConversationAccessError, new_owner_token  # noqa: E402
from backend.db.owner_identity import oidc_owner_token, InvalidIdentity  # noqa: E402
from backend.rag.retriever import E5Embedder, PolicyRetriever  # noqa: E402
from backend.tools.products import search_products, get_product  # noqa: E402
from backend.agent.product_context import (
    is_product_followup,
    recommend_from_context,
    restore_product_ids,
)
from booking_form import open_booking, render_booking  # noqa: E402
from ticket_form import open_ticket, render_ticket  # noqa: E402


MIN_SIMILARITY = 0.80   # chosen on the 30 development questions (scripts/eval_rag.py)


@st.cache_resource
def engine():
    return get_engine()


@st.cache_resource(show_spinner=False)
def load_agent():
    retriever = PolicyRetriever(E5Embedder(), min_similarity=MIN_SIMILARITY)
    return build_agent(groq_llm, partial(search_products, engine()),
                       partial(retriever.retrieve_policy, k=5), partial(get_product, engine()))


APP_CSS = Path(__file__).with_name("chat_theme.css").read_text()


def show(text: str, key: str) -> None:
    """Show text right-to-left when it is Arabic. The key gives the box a CSS class."""
    with st.container(key=f"{'rtl' if is_arabic(text) else 'ltr'}-{key}"):
        st.markdown(text)


def new_chat() -> None:
    """Start a fresh conversation without carrying recommendation or booking state."""
    for key in ("history", "last_product_ids", "trace", "booking", "ticket", "session_id",
                "voice_preview_open", "queued_prompt", "pending_question", "pending_turn_key",
                "conversation_page"):
        st.session_state.pop(key, None)


def resume_chat(sid: str) -> None:
    """Load only an owner-scoped thread; recheck saved product IDs against approved views."""
    loaded = repo.load(owner_token, sid)
    approved = restore_product_ids(loaded, lambda pid: get_product(engine(), pid))
    new_chat()
    st.session_state.update(history=loaded, session_id=sid, last_product_ids=approved)


def queue_prompt(prompt: str) -> None:
    """Use the same question path as typed chat input for UI shortcuts."""
    st.session_state["queued_prompt"] = prompt


def product_specs(product) -> str:
    """A short summary of fields returned by the approved customer product view."""
    specs = [product.cpu, f"{product.ram_gb} GB RAM" if product.ram_gb else None,
             f"{product.storage_gb} GB storage" if product.storage_gb else None]
    labels = {"display": "Display", "display_in": "Display", "graphics": "Graphics",
              "gpu": "GPU", "chip": "Chip", "connectivity": "Connectivity",
              "charging_case": "Charging case", "dpi_max": "Max DPI"}
    for key, label in labels.items():
        value = product.specs.get(key)
        if value is not None and isinstance(value, (str, int, float)):
            specs.append(f"{label}: {value}{' in' if key == 'display_in' else ''}")
    if isinstance(product.specs.get("anc"), bool):
        specs.append(f"Active noise cancellation: {'yes' if product.specs['anc'] else 'no'}")
    return " · ".join(str(spec) for spec in specs if spec) or "Specifications not listed"


def render_product_cards(product_ids: list[str], arabic: bool, message_index: int) -> None:
    """Render cards only from approved products retrieved by ID from MySQL."""
    try:
        products = [get_product(engine(), product_id) for product_id in product_ids[:10]]
    except SQLAlchemyError:
        st.caption("Product cards are temporarily unavailable. / بطاقات المنتجات غير متاحة حالياً.")
        return
    products = [product for product in products if product is not None]
    if not products:
        return
    st.markdown(
        '<div class="tc-products-heading">نتائج المنتجات المعتمدة · Approved demo products</div>',
        unsafe_allow_html=True,
    )
    for index, product in enumerate(products):
        with st.container(key=f"product-card-{message_index}-{index}"):
            name, price = st.columns([3, 1], vertical_alignment="center")
            with name:
                st.markdown(f'<div class="tc-product-name">{escape(product.display_name)}</div>', unsafe_allow_html=True)
            with price:
                price_text = (f"{product.price:,.2f} ILS" if product.price is not None and product.currency == "ILS"
                              else ("السعر غير معتمد" if arabic else "Price not approved"))
                st.markdown(f'<div class="tc-product-price">{escape(price_text)}</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="tc-product-meta">{escape(product_specs(product))}</div>', unsafe_allow_html=True)
            if product.stock_qty is None:
                stock_text = "مخزون تجريبي افتراضي: غير معروف" if arabic else "Fictional demo stock: unknown"
            elif product.stock_qty == 0:
                stock_text = "مخزون تجريبي افتراضي: غير متوفر" if arabic else "Fictional demo stock: out of stock"
            else:
                stock_text = (f"مخزون تجريبي افتراضي: {product.stock_qty} متوفر" if arabic
                              else f"Fictional demo stock: {product.stock_qty} available")
            st.markdown(f'<div class="tc-product-stock">{escape(stock_text)}</div>', unsafe_allow_html=True)


st.set_page_config(page_title="TechCare AI | Support", page_icon="✦", layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(f"<style>{APP_CSS}</style>", unsafe_allow_html=True)  # static local stylesheet

auth_mode = os.getenv("TECHCARE_AUTH_MODE", "demo").lower()
if auth_mode not in ("demo", "oidc"):
    st.error("Invalid authentication mode. / إعداد تسجيل الدخول غير صالح.")
    st.stop()
if auth_mode == "oidc":
    try:
        auth_configured = "auth" in st.secrets
    except FileNotFoundError:
        auth_configured = False
    if not auth_configured:
        st.error("OIDC is not configured. / تسجيل الدخول غير مهيأ.")
        st.stop()
    if not st.user.is_logged_in:
        st.info("Sign in to access saved conversations. / سجل الدخول للوصول إلى المحادثات المحفوظة.")
        if st.button("Sign in / تسجيل الدخول"):
            st.login()
        st.stop()
    try:
        owner_token = oidc_owner_token(st.user.to_dict(), os.getenv("TECHCARE_OWNER_SECRET", ""))
    except InvalidIdentity:
        st.error("Your sign-in has expired or is incomplete. / انتهت صلاحية تسجيل الدخول أو أنه غير مكتمل.")
        if st.button("Sign out / تسجيل الخروج"):
            st.logout()
        st.stop()
else:
    owner_token = st.session_state.setdefault("conversation_owner_token", new_owner_token())
owner_fingerprint = hashlib.sha256(owner_token.encode("utf-8")).hexdigest()
if st.session_state.get("active_owner_fingerprint") not in (None, owner_fingerprint):
    new_chat()
st.session_state["active_owner_fingerprint"] = owner_fingerprint
try:
    repo = ConversationRepository(engine())
except (RuntimeError, SQLAlchemyError):
    st.error("Conversation database is unavailable. / قاعدة بيانات المحادثات غير متاحة.")
    st.stop()
history = st.session_state.setdefault("history", [])
with st.sidebar:
    st.markdown(
        '<div class="tc-logo"><span class="tc-logo-mark">✦</span><div>'
        '<div class="tc-logo-name">TechCare <span>AI</span></div>'
        '<div class="tc-logo-sub">Customer support</div></div></div>',
        unsafe_allow_html=True,
    )
    if st.button("＋  New Chat", key="new-chat", use_container_width=True):
        new_chat()
        st.rerun()
    st.markdown('<div class="tc-side-label">Conversation</div>', unsafe_allow_html=True)
    conversation_page = st.session_state.setdefault("conversation_page", 0)
    try:
        conversation_rows = repo.list(owner_token, limit=51, offset=conversation_page * 50)
        conversations = conversation_rows[:50]
    except SQLAlchemyError:
        conversation_rows = []
        conversations = []
        st.error("Could not load conversations. / تعذر تحميل المحادثات.")
    if not conversations:
        st.caption("No saved chats for this account or browser session. / لا توجد محادثات محفوظة لهذا الحساب أو جلسة المتصفح.")
    for conversation in conversations:
        sid = conversation["session_id"]
        active = sid == str(st.session_state.get("session_id", ""))
        with st.container(key="active-conversation" if active else f"saved-conversation-{sid}"):
            if st.button(("●  " if active else "○  ") + conversation["title"][:44],
                         key=f"conversation-{sid}", use_container_width=True):
                try:
                    resume_chat(sid)
                    st.rerun()
                except (SQLAlchemyError, ConversationAccessError):
                    st.error("Could not open conversation. / تعذر فتح المحادثة.")
    if conversation_page > 0 and st.button("← Previous / السابق", key="conversation-previous"):
        st.session_state["conversation_page"] -= 1
        st.rerun()
    if len(conversation_rows) > 50 and st.button("Next / التالي →", key="conversation-next"):
        st.session_state["conversation_page"] += 1
        st.rerun()
    if auth_mode == "oidc":
        st.caption("Saved chats follow this signed-in account. / المحادثات المحفوظة مرتبطة بهذا الحساب.")
        if st.button("Sign out / تسجيل الخروج", key="conversation-sign-out"):
            st.logout()
    else:
        st.caption("Chats can be resumed during this browser session. / يمكن استئناف المحادثات خلال جلسة المتصفح هذه.")
    st.markdown('<div class="tc-side-label">Explore with chat</div>', unsafe_allow_html=True)
    with st.container(key="side-shortcuts"):
        if st.button("▦  Products", key="shortcut-products", use_container_width=True):
            queue_prompt("Help me find a product. What products can you recommend?")
        if st.button("▤  Store Policies", key="shortcut-policies", use_container_width=True):
            queue_prompt("What are your store policies?")
        if st.button("◇  Repair Booking", key="shortcut-booking", use_container_width=True):
            queue_prompt("I want to book a repair. Please help me get started.")
        if st.button("✧  Support Ticket", key="shortcut-ticket", use_container_width=True):
            queue_prompt("I need human support. Please open a support ticket.")
    st.markdown(
        '<div class="tc-side-note">Shortcuts ask the assistant directly.</div>'
        '<div class="tc-side-status"><div><i class="tc-dot"></i><b>Demo workspace</b></div>'
        '<div>English &nbsp;·&nbsp; العربية</div></div>',
        unsafe_allow_html=True,
    )

header, status, voice_action = st.columns([4, 1.5, 1.8], vertical_alignment="center")
with header:
    st.markdown(
        '<div class="tc-overline">TechCare / Customer support</div>'
        '<h1 class="tc-title">AI Assistant</h1>'
        '<div class="tc-subtitle">Product guidance, store policies, repairs and human support</div>',
        unsafe_allow_html=True,
    )
with status:
    st.markdown('<div class="tc-status"><i></i>Demo · Text chat</div>', unsafe_allow_html=True)
with voice_action:
    with st.container(key="voice-action"):
        if st.button("🎙 Start Voice Call", use_container_width=True):
            st.session_state["voice_preview_open"] = True
st.markdown('<div class="tc-header-divider"></div>', unsafe_allow_html=True)

if st.session_state.get("voice_preview_open"):
    with st.container(key="voice-panel"):
        st.markdown(
            '<div class="tc-voice-label">Voice call preview · Not connected</div>'
            '<div class="tc-voice-title">Voice workspace</div>'
            '<p class="tc-voice-copy">The voice backend is not connected yet. No audio is being captured or processed.'
            '<span dir="rtl">الخدمة الصوتية غير متصلة بعد. لا يتم التقاط الصوت أو معالجته.</span></p>'
            '<span class="tc-voice-state">○ Call status: preview only</span>',
            unsafe_allow_html=True,
        )
        mic, speaker, end = st.columns([1, 1, 1])
        mic.button("🎙 Microphone · Off", disabled=True, use_container_width=True)
        speaker.button("🔊 Speaker · Off", disabled=True, use_container_width=True)
        with end:
            with st.container(key="end-call"):
                if st.button("End Call", use_container_width=True):
                    st.session_state["voice_preview_open"] = False
                    st.rerun()

with st.container(key="conversation-panel"):
    st.markdown('<div class="tc-thread-label">Conversation / المحادثة</div>', unsafe_allow_html=True)
    # These containers reserve real positions in the panel. They can be populated after
    # chat_input returns, so a pending reply never escapes to the page below.
    thread = st.container(key="conversation-thread")
    actions = st.container(key="conversation-actions")
    typed_question = st.chat_input("اكتب سؤالك / Ask a question")

    question = st.session_state.pop("queued_prompt", None) or typed_question
    if question:
        if st.session_state.get("pending_question") != question:
            st.session_state["pending_question"] = question
            st.session_state["pending_turn_key"] = str(uuid.uuid4())
        with thread:
            with st.container(key="pending-user-message"):
                with st.chat_message("user", avatar="👤"):
                    show(question, f"msg{len(history)}")
            st.markdown(
                '<div class="tc-loading" role="status" aria-live="polite">'
                '<span class="tc-loading-dots" aria-hidden="true"><i></i><i></i><i></i></span>'
                'Thinking / لحظات من فضلك</div>',
                unsafe_allow_html=True,
            )
        previous_ids = st.session_state.get("last_product_ids", [])
        product_ids = []

        policy_words = ("warranty", "return", "repair", "delivery", "payment", "hours",
                        "ضمان", "إرجاع", "صيانة", "توصيل", "دفع", "دوام")
        if previous_ids and is_product_followup(question) and not support_intent(question, list(history)) and not any(word in question.lower() for word in policy_words):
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
                product_ids = [p.product_id for p in products]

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
        try:
            sid = st.session_state.get("session_id")
            if not sid:
                sid = repo.create_with_exchange(owner_token, question, result["answer"],
                                                list(dict.fromkeys(product_ids)),
                                                st.session_state["pending_turn_key"])
                st.session_state["session_id"] = sid
            else:
                repo.save_exchange(owner_token, str(sid), question, result["answer"],
                                   list(dict.fromkeys(product_ids)), st.session_state["pending_turn_key"])
        except (SQLAlchemyError, ConversationAccessError, ValueError):
            st.error("Message could not be saved. Please retry. / تعذر حفظ الرسالة. حاول مرة أخرى.")
            st.stop()
        history.append({"role": "user", "content": question})
        history.append({"role": "assistant", "content": result["answer"],
                        "product_ids": list(dict.fromkeys(product_ids)), "arabic": is_arabic(question)})
        st.session_state["trace"] = result.get("trace", {})
        st.session_state.pop("pending_question", None)
        st.session_state.pop("pending_turn_key", None)
        if result.get("booking") is not None:
            open_booking(result["booking"], is_arabic(question))
        if result.get("support_ticket") is not None:
            open_ticket(is_arabic(question))
        st.rerun()

    with thread:
        if not history:
            st.markdown(
                '<div class="tc-welcome"><div class="tc-welcome-mark">✦</div>'
                '<div class="tc-welcome-title">How can I help today?</div>'
                '<div class="tc-welcome-copy">Explore products, check store policies, or arrange a repair.'
                '<span dir="rtl">اسألني عن المنتجات أو سياسات المتجر أو حجز الصيانة.</span></div></div>',
                unsafe_allow_html=True,
            )
            with st.container(key="suggestion-grid"):
                left, right = st.columns(2, gap="small")
                with left:
                    if st.button("Find a laptop under 4000 ILS ↗", key="suggest-laptops", use_container_width=True):
                        queue_prompt("Show me laptops under 4000 ILS.")
                    if st.button("Ask about returns ↗", key="suggest-returns", use_container_width=True):
                        queue_prompt("What is your return policy?")
                with right:
                    if st.button("Book a repair ↗", key="suggest-repair", use_container_width=True):
                        queue_prompt("I want to book a repair. Please help me get started.")
                    if st.button("نصائح لاختيار هاتف ↗", key="suggest-arabic", use_container_width=True):
                        queue_prompt("ساعدني أختار هاتف مناسب.")
        for index, message in enumerate(history):
            with st.container(key=f"{message['role']}-message-{index}"):
                with st.chat_message(message["role"], avatar="🤖" if message["role"] == "assistant" else "👤"):
                    product_listing = (message["role"] == "assistant" and message.get("product_ids")
                                       and message["content"].startswith(("Here is what I found:", "هاد اللي لقيته عنا:")))
                    if product_listing:
                        st.markdown("Approved products / المنتجات المعتمدة")
                        with st.expander("Original reply / الرد الأصلي"):
                            show(message["content"], f"msg{index}")
                    else:
                        show(message["content"], f"msg{index}")
                    if message["role"] == "assistant" and message.get("product_ids"):
                        st.caption("Past reply; current product details appear below. / رد سابق؛ التفاصيل الحالية أدناه.")
                        render_product_cards(message["product_ids"], message.get("arabic", False), index)

    with actions:
        if st.session_state.get("booking"):
            with st.container(key="booking-panel"):
                st.markdown('<div class="tc-booking-heading">Repair booking / حجز الصيانة</div>'
                            '<div class="tc-booking-copy">Review the details before confirming your request.</div>',
                            unsafe_allow_html=True)
                render_booking(engine())
        if st.session_state.get("ticket"):
            with st.container(key="ticket-panel"):
                st.markdown('<div class="tc-booking-heading">Support ticket / تذكرة دعم</div>'
                            '<div class="tc-booking-copy">A store team member can follow up using your contact details.</div>',
                            unsafe_allow_html=True)
                render_ticket(engine())
