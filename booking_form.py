"""The booking form of the chat page: form -> summary -> confirm. Only "confirm" writes."""
from __future__ import annotations

import uuid

import streamlit as st
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.agent.booking_flow import (DEVICES, BookingDraft, build_request, check_draft,
                                        result_text, slot_label, summary_text)
from backend.tools.booking import create_repair_request, list_free_slots, new_idempotency_key, service_for


def open_booking(prefill: dict, arabic: bool) -> None:
    draft = BookingDraft(category=prefill.get("category") or "smartphone",
                         device=prefill.get("device") or "", problem=prefill.get("problem") or "")
    st.session_state["booking"] = {"step": "form", "draft": draft, "arabic": arabic}


def _say(assistant_text: str) -> None:
    st.session_state.setdefault("history", []).append({"role": "assistant", "content": assistant_text})


def _cancel(arabic: bool) -> None:
    del st.session_state["booking"]
    _say("لغيت الحجز. ما انحفظ إشي." if arabic else "Booking cancelled. Nothing was saved.")
    st.rerun()


def render_booking(engine: Engine) -> None:
    booking = st.session_state.get("booking")
    if not booking:
        return
    arabic, draft = booking["arabic"], booking["draft"]
    text = lambda ar, en: ar if arabic else en
    try:
        slots = list_free_slots(engine, limit=12)
        with st.container(key=f"{'rtl' if arabic else 'ltr'}-booking"):
            if booking.get("notice"):
                st.warning(booking["notice"])
            if not slots:
                st.info(text("ما في مواعيد فاضية حالياً.", "There are no free times now."))
                if st.button(text("إغلاق", "Close"), key="booking_close"):
                    _cancel(arabic)
            elif booking["step"] == "form":
                _form(booking, draft, slots, arabic, text)
            else:
                _confirm(engine, booking, draft, slots, arabic, text)
    except SQLAlchemyError:
        st.error(text("في مشكلة بقاعدة البيانات. جرب بعد شوي.", "The database is not available."))


def _form(booking, draft, slots, arabic, text) -> None:
    labels = {s.slot_id: slot_label(s, arabic) for s in slots}
    ids, categories = list(labels), list(DEVICES)
    with st.form("repair_form"):
        name = st.text_input(text("الاسم", "Name"), value=draft.name, max_chars=60)
        phone = st.text_input(text("رقم وهمي للتجربة", "Test phone number"), value=draft.phone, max_chars=20)
        category = st.selectbox(text("نوع الجهاز", "Device type"), categories,
                                index=categories.index(draft.category),
                                format_func=lambda c: DEVICES[c][0 if arabic else 1])
        device = st.text_input(text("الماركة والموديل", "Brand and model"), value=draft.device, max_chars=100)
        problem = st.text_area(text("المشكلة", "Problem"), value=draft.problem, max_chars=500)
        slot_id = st.selectbox(text("الموعد", "Time"), ids,
                               index=ids.index(draft.slot_id) if draft.slot_id in ids else 0,
                               format_func=labels.get)
        review = st.form_submit_button(text("مراجعة الحجز", "Review booking"), type="primary")
    if st.button(text("إلغاء", "Cancel"), key="booking_cancel"):
        _cancel(arabic)
    if review:
        filled = BookingDraft(name=name, phone=phone, category=category, device=device,
                              problem=problem, slot_id=slot_id)
        errors = check_draft(filled, arabic)
        if errors:
            st.error(" ".join(errors))
            return
        # A new key for each reviewed summary. Clicking confirm twice uses the same key.
        booking.update(step="confirm", draft=filled, key=new_idempotency_key(), notice=None)
        st.rerun()


def _confirm(engine, booking, draft, slots, arabic, text) -> None:
    when = next((slot_label(s, arabic) for s in slots if s.slot_id == draft.slot_id), None)
    if when is None:
        booking.update(step="form", notice=text("هاد الموعد ما عاد متاح. اختر موعد ثاني.",
                                                "This time is gone. Choose another one."))
        st.rerun()
    st.markdown(summary_text(draft, when, arabic))
    yes, edit, no = st.columns(3)
    confirm = yes.button(text("تأكيد الحجز", "Confirm"), type="primary", key="booking_confirm")
    if edit.button(text("تعديل", "Edit"), key="booking_edit"):
        booking.update(step="form", notice=None)
        st.rerun()
    if no.button(text("إلغاء", "Cancel"), key="booking_cancel"):
        _cancel(arabic)
    if confirm:
        service = service_for(engine, draft.category)
        if service is None:
            st.error(text("خدمة الصيانة غير متوفرة.", "The repair service is not available."))
            return
        session = st.session_state.setdefault("session_id", uuid.uuid4())
        result = create_repair_request(engine, build_request(draft, session, service.service_id, booking["key"]))
        if result.ok:
            del st.session_state["booking"]
            _say(result_text(result, when, arabic))
        else:
            booking.update(step="form", notice=result_text(result, when, arabic))
        st.rerun()
