"""Support handoff behavior, with mocked LLM and disposable MySQL integration."""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from backend.agent.shop_agent import build_agent
from backend.agent.support_flow import OFFER_EN, support_intent
from backend.models.operations import SupportTicketForm
from backend.tools.tickets import create_support_ticket, ticket_from_form


def fake_llm(messages, tools):
    return {"content": "Hello."}


@pytest.mark.parametrize("phrase", ["بدي أفتح تذكرة دعم", "بدي أحكي مع موظف", "بدي حدا يتابع مشكلتي",
                                    "I need human support", "Create a support ticket",
                                    "biddi a7ki ma3 mowazaf", "bdi support"])
def test_explicit_ticket_intent(phrase):
    assert support_intent(phrase, []) == "open"


@pytest.mark.parametrize("phrase", ["I want to book a repair", "بدي أحجز صيانة",
                                    "What is the warranty policy?", "Show me HP laptops"])
def test_other_intents_are_not_tickets(phrase):
    assert support_intent(phrase, []) is None


def test_unresolved_issue_offers_before_opening():
    agent = build_agent(fake_llm, lambda **kw: [])
    first = agent.invoke({"question": "My HP laptop still won't turn on. I need someone to help me.", "history": []})
    assert first["answer"] == OFFER_EN and "support_ticket" not in first
    second = agent.invoke({"question": "Yes", "history": [
        {"role": "user", "content": "My HP laptop still won't turn on."},
        {"role": "assistant", "content": first["answer"]}]})
    assert second["support_ticket"] == {}
    assert "Nothing is saved" in second["answer"]


def test_explicit_request_opens_form_without_database_call():
    agent = build_agent(fake_llm, lambda **kw: [])
    assert agent.invoke({"question": "I need human support", "history": []})["support_ticket"] == {}
    assert "support_ticket" not in agent.invoke({"question": "I want to repair my phone", "history": []})


def test_required_fields():
    for data in ({"name": "", "contact": "0590000000", "issue": "Broken"},
                 {"name": "Test", "contact": "", "issue": "Broken"},
                 {"name": "Test", "contact": "0590000000", "issue": ""}):
        with pytest.raises(ValidationError):
            SupportTicketForm(**data)
    with pytest.raises(ValidationError):
        SupportTicketForm(name="Test", contact="not a contact", issue="Broken")


def test_streamlit_review_has_no_write(monkeypatch):
    from streamlit.testing.v1 import AppTest
    import ticket_form
    from backend.tools.tickets import TicketResult

    calls = []

    def save(engine, ticket, key):
        calls.append((ticket, key))
        return TicketResult(ok=True, reference="TC-T-00000042")

    monkeypatch.setattr(ticket_form, "create_support_ticket", save)

    def page():
        import streamlit as st
        from ticket_form import open_ticket, render_ticket
        if "ticket" not in st.session_state and "started" not in st.session_state:
            st.session_state["started"] = True
            open_ticket(False)
        render_ticket(None)

    app = AppTest.from_function(page).run()
    app.text_input[0].set_value("Test User")
    app.text_input[1].set_value("0590000000")
    app.text_area[0].set_value("Broken laptop")
    next(b for b in app.button if b.label == "Review ticket").click().run()
    assert calls == [] and not app.exception
    next(b for b in app.button if b.label == "Confirm submission").click().run()
    assert len(calls) == 1 and "TC-T-00000042" in app.session_state["history"][-1]["content"]
    app.run()
    assert len(calls) == 1

    other = AppTest.from_function(page).run()
    other.text_input[0].set_value("Other User")
    other.text_input[1].set_value("0591111111")
    other.text_area[0].set_value("Different issue")
    next(b for b in other.button if b.label == "Review ticket").click().run()
    next(b for b in other.button if b.label == "Confirm submission").click().run()
    assert len(calls) == 2
    assert calls[0][0].session_id != calls[1][0].session_id
    assert calls[0][1] != calls[1][1]


def test_database_failure_is_sanitized():
    class BrokenEngine:
        def begin(self):
            raise OperationalError("secret sql", {}, Exception("private"))

    form = SupportTicketForm(name="Test User", contact="0590000000", issue="Broken screen")
    result = create_support_ticket(BrokenEngine(), ticket_from_form(uuid.uuid4(), form), "a" * 32)
    assert not result.ok and result.reference is None and result.error == "database_unavailable"


def test_confirmed_ticket_is_real_and_idempotent(db):
    session = uuid.uuid4()
    form = SupportTicketForm(name="Test User", contact="0590000000", issue="Broken screen", device_or_order="HP")
    ticket = ticket_from_form(session, form)
    key = "a" * 32
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM staff_tickets")).scalar_one() == 0
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: create_support_ticket(db, ticket, key), range(2)))
    assert all(r.ok for r in results)
    assert len({r.reference for r in results}) == 1
    with db.connect() as conn:
        row = conn.execute(text("SELECT ticket_id, session_id, status, summary FROM staff_tickets")).one()
        assert row.status == "open" and row.session_id == str(session)
        assert "Test User" in row.summary and "Broken screen" in row.summary
    assert results[0].reference == f"TC-T-{row.ticket_id:08d}"
    assert create_support_ticket(db, ticket, key).already_saved


def test_ticket_keys_are_session_isolated(db):
    form = SupportTicketForm(name="Test User", contact="0590000000", issue="Broken screen")
    first = ticket_from_form(uuid.uuid4(), form)
    second = ticket_from_form(uuid.uuid4(), form)
    assert create_support_ticket(db, first, "x" * 32).ok
    assert create_support_ticket(db, second, "x" * 32).error == "key_reused"
    assert create_support_ticket(db, second, "y" * 32).ok
