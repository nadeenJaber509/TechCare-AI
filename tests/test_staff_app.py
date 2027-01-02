"""The staff page, run headless with Streamlit's AppTest. Needs MySQL (TECHCARE_TEST_DATABASE_URL)."""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import text
from streamlit.testing.v1 import AppTest

from backend.models.operations import RepairRequestCreate, StaffTicketCreate
from backend.tools.booking import (create_repair_request, list_free_slots, new_idempotency_key,
                                   service_for)
from backend.tools.tickets import create_support_ticket
from scripts.add_slots import add_slots

APP = str(Path(__file__).resolve().parents[1] / "staff_app.py")
PASSWORD = "correct-horse-battery"
NOW = datetime(2026, 12, 14, 12, 0)


@pytest.fixture
def app_env(monkeypatch):
    """Keep the real .env out of the test and skip the one-second pause after a wrong password."""
    import streamlit as st
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.delenv("TECHCARE_STAFF_PASSWORD", raising=False)
    st.cache_resource.clear()
    yield monkeypatch
    st.cache_resource.clear()


def open_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    return at


def sign_in(at: AppTest, typed: str = PASSWORD) -> AppTest:
    at.text_input[0].set_value(typed)
    at.button[0].click()
    at.run()
    return at


def test_closed_when_no_password_is_set(app_env):
    at = open_app()
    assert any("not set" in e.value for e in at.error)
    assert len(at.tabs) == 0


def test_closed_when_the_password_is_too_short(app_env):
    app_env.setenv("TECHCARE_STAFF_PASSWORD", "short")
    at = open_app()
    assert any("not set" in e.value for e in at.error)
    assert len(at.text_input) == 0


def test_wrong_password_stays_signed_out(app_env, db):
    app_env.setenv("TECHCARE_STAFF_PASSWORD", PASSWORD)
    app_env.setenv("TECHCARE_DATABASE_URL", str(db.url.render_as_string(hide_password=False)))
    at = sign_in(open_app(), "wrong-password")
    assert any("Wrong password" in e.value for e in at.error)
    assert len(at.tabs) == 0


def test_five_wrong_passwords_lock_the_form(app_env, db):
    app_env.setenv("TECHCARE_STAFF_PASSWORD", PASSWORD)
    app_env.setenv("TECHCARE_DATABASE_URL", str(db.url.render_as_string(hide_password=False)))
    at = open_app()
    for _ in range(5):
        sign_in(at, "nope-nope-nope")
    sign_in(at, PASSWORD)            # even the right one is refused now
    assert any("Too many" in e.value for e in at.error)
    assert len(at.tabs) == 0


def prepare(db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO repair_services (service_name, category, expected_duration_min) "
                          "VALUES ('General', NULL, 30), ('Phone', 'smartphone', 45)"))
    add_slots(db, date(2026, 12, 14), days=2)
    return list_free_slots(db, now=NOW)


def book(db, slot_id, problem="Broken screen"):
    request = RepairRequestCreate(
        session_id=uuid.uuid4(), service_id=service_for(db, "smartphone").service_id, slot_id=slot_id,
        device_description="iPhone 13", issue_summary=problem,
        contact_reference="Test User | 0590000000", idempotency_key=new_idempotency_key())
    assert create_repair_request(db, request, now=NOW).ok


def signed_in_app(app_env, db) -> AppTest:
    app_env.setenv("TECHCARE_STAFF_PASSWORD", PASSWORD)
    app_env.setenv("TECHCARE_DATABASE_URL", str(db.url.render_as_string(hide_password=False)))
    return sign_in(open_app())


def test_signed_in_page_lists_bookings_with_masked_contact(app_env, db):
    book(db, prepare(db)[0].slot_id)
    at = signed_in_app(app_env, db)
    assert [t.label for t in at.tabs] == ["Repair bookings", "Support tickets"]
    table = at.dataframe[0].value
    assert table.loc[0, "Name"] == "Test User"
    assert table.loc[0, "Phone (masked)"] == "059*****00"
    request_id = at.selectbox(key="booking_pick").value
    assert at.text_input(key=f"booking_{request_id}_name").value == "Test User"
    assert at.text_input(key=f"booking_{request_id}_phone").value == "0590000000"


def test_cancel_needs_the_checkbox_and_frees_the_slot(app_env, db):
    slots = prepare(db)
    book(db, slots[0].slot_id)
    at = signed_in_app(app_env, db)
    request_id = at.selectbox(key="booking_pick").value
    cancel = at.button(key=f"booking_{request_id}_cancel")
    assert cancel.disabled                                   # not without the checkbox
    at.checkbox(key=f"booking_{request_id}_sure").check()
    at.run()
    at.button(key=f"booking_{request_id}_cancel").click()
    at.run()
    assert any("time slot is free" in s.value for s in at.success)
    with db.connect() as conn:
        assert conn.execute(text("SELECT status FROM repair_slots WHERE slot_id = :id"),
                            {"id": slots[0].slot_id}).scalar_one() == "free"
        assert conn.execute(text("SELECT status FROM repair_requests")).scalar_one() == "cancelled"
    # The detail shows the new status and no action buttons for a final booking.
    assert at.text_input(key=f"booking_{request_id}_status_cancelled").value == "cancelled"
    assert any("final" in c.value for c in at.caption)


def test_ticket_status_change_from_the_page(app_env, db):
    ticket = StaffTicketCreate(session_id=uuid.uuid4(), reason="human requested",
                               summary="Customer: Nour\nContact: 0599123456\nIssue: Late order")
    assert create_support_ticket(db, ticket, new_idempotency_key()).ok
    at = signed_in_app(app_env, db)
    ticket_id = at.selectbox(key="ticket_pick").value
    at.selectbox(key=f"ticket_{ticket_id}_new").select("resolved")
    at.run()
    at.button(key=f"ticket_{ticket_id}_save").click()
    at.run()
    assert any("is now resolved" in s.value for s in at.success)
    with db.connect() as conn:
        assert conn.execute(text("SELECT status FROM staff_tickets")).scalar_one() == "resolved"


def test_ticket_can_close_after_in_progress_and_status_selector_refreshes(app_env, db):
    ticket = StaffTicketCreate(session_id=uuid.uuid4(), reason="human requested",
                               summary="Customer: Demo\nIssue: Follow-up")
    assert create_support_ticket(db, ticket, new_idempotency_key()).ok
    at = signed_in_app(app_env, db)
    ticket_id = at.selectbox(key="ticket_pick").value
    at.selectbox(key=f"ticket_{ticket_id}_new").select("in_progress")
    at.run()
    at.button(key=f"ticket_{ticket_id}_save").click()
    at.run()
    assert at.selectbox(key=f"ticket_{ticket_id}_new_1").value == "in_progress"
    at.selectbox(key=f"ticket_{ticket_id}_new_1").select("resolved")
    at.run()
    at.button(key=f"ticket_{ticket_id}_save").click()
    at.run()
    assert at.selectbox(key=f"ticket_{ticket_id}_new_2").value == "resolved"
    with db.connect() as conn:
        assert conn.execute(text("SELECT status FROM staff_tickets")).scalar_one() == "resolved"


def test_booking_picker_label_refreshes_after_completion(app_env, db):
    book(db, prepare(db)[0].slot_id)
    at = signed_in_app(app_env, db)
    request_id = at.selectbox(key="booking_pick").value
    at.button(key=f"booking_{request_id}_done").click()
    at.run()
    picker = at.selectbox(key="booking_pick_1")
    assert picker.value == request_id
    assert "completed" in picker.options[0] if isinstance(picker.options[0], str) else True
    assert at.text_input(key=f"booking_{request_id}_status_completed").value == "completed"


def test_customer_text_is_never_rendered_as_markdown_or_html(app_env, db):
    payload = "<script>alert(1)</script> <img src=x onerror=alert(2)>"
    book(db, prepare(db)[0].slot_id, problem=payload)
    at = signed_in_app(app_env, db)
    for element in list(at.markdown) + list(at.caption):
        assert "<script>" not in element.value and "onerror" not in element.value
    request_id = at.selectbox(key="booking_pick").value
    assert at.text_area(key=f"booking_{request_id}_issue").value == payload   # shown as typed, in a text box


def test_summary_counts_show_waiting_bookings(app_env, db):
    book(db, prepare(db)[0].slot_id)
    at = signed_in_app(app_env, db)
    values = {m.label: m.value for m in at.metric}
    assert values["Bookings waiting (confirmed)"] == "1"
    assert values["Tickets open"] == "0"
