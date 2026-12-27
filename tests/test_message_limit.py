"""The 1000-character limit in chat_app.py. Needs MySQL (TECHCARE_TEST_DATABASE_URL) like the other DB tests.

The limit is checked on the server, so it also covers voice text and shortcut buttons.
A message over the limit must never reach the agent, so no model and no key are needed here.
"""
from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1000


def open_page(db, monkeypatch):
    monkeypatch.setenv("TECHCARE_DATABASE_URL", db.url.render_as_string(hide_password=False))
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "chat_app.py"), default_timeout=120)
    at.run()
    assert not at.exception
    return at


def test_input_box_has_the_character_limit(db, monkeypatch):
    at = open_page(db, monkeypatch)
    assert at.chat_input[0].proto.max_chars == LIMIT


def test_queued_text_over_the_limit_is_refused_before_the_agent(db, monkeypatch):
    at = open_page(db, monkeypatch)
    at.session_state["queued_prompt"] = "x" * (LIMIT + 1)      # what a long voice text would do
    at.run()
    assert not at.exception
    assert any("too long" in w.value for w in at.warning)
    assert any("الرسالة طويلة" in w.value for w in at.warning)
    assert len(at.chat_message) == 0                          # nothing was sent as a question
