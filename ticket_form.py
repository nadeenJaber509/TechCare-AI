"""Support ticket form: edit, review, explicitly confirm, then save."""
from __future__ import annotations

import uuid
from html import escape

import streamlit as st
from pydantic import ValidationError
from sqlalchemy import Engine

from backend.models.operations import SupportTicketForm
from backend.tools.booking import new_idempotency_key
from backend.tools.tickets import create_support_ticket, ticket_from_form


def open_ticket(arabic: bool) -> None:
    st.session_state["ticket"] = {"step": "form", "arabic": arabic}


def _say(arabic: bool, ar: str, en: str) -> str:
    return ar if arabic else en


def _review_card(form: SupportTicketForm, arabic: bool) -> str:
    fields = [(_say(arabic, "الاسم", "Name"), form.name),
              (_say(arabic, "التواصل", "Contact"), form.contact),
              (_say(arabic, "الجهاز / الطلب", "Device / order"), form.device_or_order),
              (_say(arabic, "المشكلة", "Issue"), form.issue)]
    rows = "".join(
        f'<div class="tc-ticket-row"><dt>{escape(label)}</dt>'
        f'<dd dir="auto">{escape(value)}</dd></div>'
        for label, value in fields if value
    )
    heading = _say(arabic, "راجع التفاصيل قبل الإرسال", "Review details before submission")
    return (f'<section class="tc-ticket-review" dir="{"rtl" if arabic else "ltr"}">'
            f'<h3>{heading}</h3><dl>{rows}</dl></section>')


def render_ticket(engine: Engine) -> None:
    state = st.session_state.get("ticket")
    if not state:
        return
    arabic = state["arabic"]
    with st.container(key=f"{'rtl' if arabic else 'ltr'}-ticket"):
        help_text = _say(arabic, "الحقول المعلّمة بـ * مطلوبة. بيانات التواصل تُحفظ للتواصل بخصوص التذكرة.",
                         "Fields marked * are required. Contact details are saved for ticket follow-up.")
        help_html = escape(help_text).replace("*", '<span class="tc-ticket-required">*</span>', 1)
        st.markdown(f'<p class="tc-ticket-help">{help_html}</p>', unsafe_allow_html=True)
        if state["step"] == "form":
            with st.form("ticket_form"):
                name = st.text_input(_say(arabic, "الاسم *", "Name *"), value=state.get("name", ""), max_chars=60)
                contact = st.text_input(_say(arabic, "هاتف أو بريد إلكتروني *", "Phone or email *"),
                                        value=state.get("contact", ""), max_chars=120)
                device = st.text_input(_say(arabic, "الجهاز أو رقم الطلب (اختياري)", "Device or order reference (optional)"),
                                       value=state.get("device", ""), max_chars=120)
                issue = st.text_area(_say(arabic, "وصف المشكلة *", "Issue description *"),
                                     value=state.get("issue", ""), max_chars=2000)
                review = st.form_submit_button(_say(arabic, "مراجعة التذكرة", "Review ticket"),
                                               key="ticket_review", use_container_width=True)
            if st.button(_say(arabic, "إلغاء", "Cancel"), key="ticket_cancel"):
                st.session_state.pop("ticket", None)
                st.rerun()
            if review:
                state.update(name=name, contact=contact, device=device, issue=issue)
                try:
                    form = SupportTicketForm(name=name, contact=contact, device_or_order=device or None, issue=issue)
                except ValidationError:
                    st.error(_say(arabic, "اكتب الاسم (حرفين على الأقل)، رقم هاتف أو بريد إلكتروني صحيح، ووصف المشكلة (3 أحرف على الأقل).",
                                  "Enter a name (at least 2 characters), a valid phone or email, and issue (at least 3 characters)."))
                    return
                state.update(step="confirm", form=form, key=new_idempotency_key())
                st.rerun()
        else:
            form: SupportTicketForm = state["form"]
            st.markdown(_review_card(form, arabic), unsafe_allow_html=True)
            yes, edit, cancel = st.columns([1.4, 1, .85], gap="small")
            confirm = yes.button(_say(arabic, "تأكيد الإرسال", "Confirm submission"),
                                 key="ticket_confirm", use_container_width=True)
            if edit.button(_say(arabic, "تعديل التفاصيل", "Edit details"),
                           key="ticket_edit", use_container_width=True):
                state["step"] = "form"
                st.rerun()
            if cancel.button(_say(arabic, "إلغاء", "Cancel"),
                             key="ticket_cancel", use_container_width=True):
                st.session_state.pop("ticket", None)
                st.rerun()
            if confirm:
                session_id = st.session_state.setdefault("session_id", uuid.uuid4())
                result = create_support_ticket(engine, ticket_from_form(session_id, form), state["key"])
                if result.ok:
                    st.session_state.pop("ticket", None)
                    message = _say(arabic, f"تم حفظ تذكرة الدعم. رقم المرجع: **{result.reference}**.",
                                   f"Support ticket saved. Reference: **{result.reference}**.")
                    st.session_state.setdefault("history", []).append({"role": "assistant", "content": message})
                    st.rerun()
                st.error(_say(arabic, "تعذر حفظ التذكرة. جرّب مرة ثانية.",
                              "Could not save the ticket. Please try again."))
