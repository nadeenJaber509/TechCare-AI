"""The voice panel, run headless. The recording and the transcription are replaced by fakes."""
from __future__ import annotations

from streamlit.testing.v1 import AppTest


def harness(reply_ok: bool = True, text: str = "بدي أحجز موعد صيانة"):
    import streamlit as st
    import voice_panel
    from backend.voice.stt import Transcript

    class FakeAudio:
        def getvalue(self):
            return b"fake-recording"

    st.audio_input = lambda *args, **kwargs: FakeAudio()
    voice_panel.transcribe = lambda data, language: (
        Transcript(ok=True, text=text) if reply_ok else Transcript(ok=False, error="rate_limit"))
    queued = []
    voice_panel.render_voice_panel(queued.append)
    st.session_state["queued_for_test"] = list(queued)


def run(**kwargs) -> AppTest:
    at = AppTest.from_function(harness, kwargs=kwargs, default_timeout=60)
    at.run()
    return at


def test_transcript_is_shown_in_an_editable_box():
    at = run()
    assert not at.exception
    box = at.text_area[0]
    assert box.value == "بدي أحجز موعد صيانة"
    assert not box.disabled
    assert any("not saved" in c.value for c in at.caption)      # the privacy note is on the page


def test_send_passes_the_edited_text_on():
    at = run()
    at.text_area[0].set_value("بدي أحجز موعد صيانة لجهاز iPhone")
    at.run()
    at.button(key="voice-send").click()
    at.run()
    assert at.session_state["queued_for_test"] == ["بدي أحجز موعد صيانة لجهاز iPhone"]
    assert at.session_state["voice_round"] == 1                  # the panel is ready for the next question


def test_empty_text_cannot_be_sent():
    at = run()
    at.text_area[0].set_value("   ")
    at.run()
    assert at.button(key="voice-send").disabled


def test_discard_sends_nothing():
    at = run()
    at.button(key="voice-discard").click()
    at.run()
    assert at.session_state["queued_for_test"] == []


def test_a_failed_transcription_shows_a_warning_and_no_send_button():
    at = run(reply_ok=False)
    assert any("Too many requests" in w.value for w in at.warning)
    assert len(at.text_area) == 0
    assert "type your question" in at.warning[0].value


def test_close_button_closes_the_panel():
    at = run()
    at.session_state["voice_preview_open"] = True
    at.button(key="voice-close").click()
    at.run()
    assert at.session_state["voice_preview_open"] is False
