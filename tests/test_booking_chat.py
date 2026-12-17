"""The booking path in the chat: the agent opens the form, only "confirm" writes."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from sqlalchemy import text
from streamlit.testing.v1 import AppTest

from backend.agent.booking_flow import BookingDraft, check_draft, safety_warning, summary_text
from backend.agent.shop_agent import build_agent
from backend.db.connection import get_engine
from scripts.add_slots import LOCAL, add_slots

ROOT = str(Path(__file__).resolve().parents[1])


def agent_calling(name, arguments="{}"):
    def llm(messages, tools):
        return {"tool_calls": [{"function": {"name": name, "arguments": arguments}}]}
    return build_agent(llm, lambda **kw: [])


def test_agent_only_opens_the_form():
    agent = agent_calling("start_repair_booking", '{"category": "smartphone", "problem": "Broken screen"}')
    result = agent.invoke({"question": "I want to fix my phone screen", "history": []})
    assert result["booking"] == {"category": "smartphone", "problem": "Broken screen"}
    assert "Nothing is saved before you confirm" in result["answer"]


def test_dangerous_battery_gets_a_fixed_warning_first():
    result = agent_calling("start_repair_booking").invoke({"question": "بطارية تلفوني منفوخة", "history": []})
    assert result["answer"].startswith("⚠️") and "TC-SAFE-03" in result["answer"]
    assert safety_warning("The screen is cracked", False) is None


def test_form_checks_and_summary():
    assert len(check_draft(BookingDraft(), arabic=False)) == 5
    good = BookingDraft(name="Test", phone="059-000-0000", device="iPhone 13", problem="Screen", slot_id=1)
    assert check_draft(good, arabic=True) == []
    hostile = good.model_copy(update={"problem": "**bold** [link](http://x)"})
    assert "\\*\\*bold\\*\\*" in summary_text(hostile, "Tue", arabic=False)


def page(root, url):
    import sys
    sys.path.insert(0, root)
    import streamlit as st
    from backend.db.connection import get_engine
    from booking_form import open_booking, render_booking

    if "started" not in st.session_state:
        st.session_state["started"] = True
        open_booking({"category": "smartphone", "device": "iPhone 13"}, arabic=False)
    render_booking(get_engine(url))


def saved(db):
    with db.connect() as conn:
        return conn.execute(text("SELECT device_description, contact_reference FROM repair_requests")).all()


def button(app, label):
    return next(b for b in app.button if b.label == label)


def test_nothing_is_saved_until_confirm(db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO repair_services (service_name, category, expected_duration_min) "
                          "VALUES ('Phone', 'smartphone', 45)"))
    add_slots(db, date.today(), days=3)
    app = AppTest.from_function(page, args=(ROOT, db.url.render_as_string(hide_password=False)),
                                default_timeout=30).run()

    button(app, "Review booking").click().run()        # empty name and phone
    assert "Write your name." in app.error[0].value and saved(db) == []

    app.text_input[0].set_value("Test User")
    app.text_input[1].set_value("0590000000")
    app.text_area[0].set_value("Broken screen")
    button(app, "Review booking").click().run()
    assert saved(db) == []                              # the summary writes nothing

    button(app, "Confirm").click().run()
    assert not app.exception
    assert saved(db) == [("Phone: iPhone 13", "Test User | 0590000000")]
    assert "TC-" in app.session_state["history"][-1]["content"]


def test_form_keeps_the_customers_words():
    agent = agent_calling("start_repair_booking",
                          '{"category": "laptop", "device": "laptop battery", "problem": "battery swollen"}')
    result = agent.invoke({"question": "بدي أصلّح اللابتوب، البطارية منفوخة", "history": []})
    assert result["booking"] == {"category": "laptop", "problem": "بدي أصلّح اللابتوب، البطارية منفوخة"}


def test_a_problem_is_not_a_booking_request():
    agent = agent_calling("start_repair_booking", '{"category": "laptop", "problem": "swollen"}')
    first = agent.invoke({"question": "بطارية اللابتوب منفوخة", "history": []})
    assert "booking" not in first and "بدك أحجزلك" in first["answer"] and "TC-SAFE-03" in first["answer"]
    history = [{"role": "user", "content": "بطارية اللابتوب منفوخة"},
               {"role": "assistant", "content": first["answer"]}]
    then = agent.invoke({"question": "آه", "history": history})
    assert then["booking"] == {"category": "laptop", "problem": "بطارية اللابتوب منفوخة"}


def test_phone_is_read_as_smartphone():
    agent = agent_calling("start_repair_booking", '{"category": "phone"}')
    result = agent.invoke({"question": "I want to repair my phone", "history": []})
    assert result["booking"]["category"] == "smartphone"
