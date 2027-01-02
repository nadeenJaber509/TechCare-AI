"""Push-to-talk panel for the chat page: record, check the text, send it as a normal question.

Input only. The recording goes to Groq (Whisper) and is not saved. The text then follows the
same path as a typed question, so a booking or a ticket still needs its confirm button.
"""
from __future__ import annotations

import hashlib
from typing import Callable

import streamlit as st

from backend.voice.stt import transcribe

MESSAGES = {   # error -> (English, Arabic)
    "empty": ("No audio was recorded.", "ما انسجل صوت."),
    "too_large": ("The recording is too long. Record a shorter question.", "التسجيل طويل. سجّل سؤال أقصر."),
    "too_short": ("The recording is too short. Say a full sentence.", "التسجيل قصير. قل جملة كاملة."),
    "silent": ("I could not hear anything. Check the microphone.", "ما سمعت صوت. تأكد من المايكروفون."),
    "no_key": ("Voice input is not set up on this computer.", "الصوت غير مفعّل على هذا الجهاز."),
    "bad_key": ("Voice input is not set up on this computer.", "الصوت غير مفعّل على هذا الجهاز."),
    "model_permission": ("Voice input is unavailable because this project's speech model is not enabled. Ask the project administrator to enable it.",
                         "الإدخال الصوتي غير متاح لأن نموذج تحويل الصوت غير مفعّل للمشروع. اطلب من مسؤول المشروع تفعيله."),
    "rate_limit": ("Too many requests. Wait a minute and try again.", "طلبات كثيرة. استنى دقيقة وجرّب."),
    "network": ("Could not reach the speech service.", "ما قدرت أوصل لخدمة الصوت."),
    "service_error": ("The speech service had a problem.", "صار خلل بخدمة الصوت."),
    "bad_response": ("The speech service had a problem.", "صار خلل بخدمة الصوت."),
    "no_speech": ("No words were found. Try again.", "ما لقيت كلام. جرّب مرة ثانية."),
}


def _reset() -> None:
    st.session_state["voice_round"] = st.session_state.get("voice_round", 0) + 1
    st.session_state.pop("voice_transcript", None)


def render_voice_panel(queue_prompt: Callable[[str], None]) -> None:
    """Draw the panel. The checked text is passed to queue_prompt when the user presses Send."""
    round_no = st.session_state.get("voice_round", 0)
    with st.container(key="voice-panel"):
        st.markdown(
            '<div class="tc-voice-label">Voice input · push to talk</div>'
            '<div class="tc-voice-title">Speak your question</div>'
            '<p class="tc-voice-copy">Record, check the text, then send. Replies are text.'
            '<span dir="rtl">سجّل سؤالك، راجع النص، ثم أرسل. الردود نصية.</span></p>',
            unsafe_allow_html=True)
        language = st.radio("Language / اللغة", ["ar", "en"], horizontal=True, key="voice_language",
                            format_func=lambda code: "العربية" if code == "ar" else "English")
        audio = st.audio_input("Record your question / سجّل سؤالك", key=f"voice_audio_{round_no}")

        transcript, digest = None, ""
        if audio is not None:
            data = audio.getvalue()
            digest = hashlib.sha256(data + language.encode()).hexdigest()[:16]
            cached = st.session_state.get("voice_transcript")
            if cached and cached[0] == digest:
                transcript = cached[1]
            else:
                with st.spinner("Listening / عم أسمع"):
                    transcript = transcribe(data, language)
                st.session_state["voice_transcript"] = (digest, transcript)

        if transcript is not None and transcript.ok:
            text = st.text_area("Check the text before sending / راجع النص قبل الإرسال",
                                value=transcript.text, key=f"voice_text_{round_no}_{digest}")
            send, discard = st.columns(2)
            if send.button("Send / أرسل", key="voice-send", disabled=not text.strip(), width="stretch"):
                queue_prompt(text.strip())
                _reset()
            if discard.button("Discard / تجاهل", key="voice-discard", width="stretch"):
                _reset()
                st.rerun()
        elif transcript is not None:
            english, arabic = MESSAGES.get(transcript.error, MESSAGES["service_error"])
            st.warning(f"{english}\n\n{arabic}\n\nYou can still type your question. / ممكن تكتب سؤالك.")

        st.caption("Your recording is sent to Groq to turn it into text. It is not saved here. "
                   "Speech recognition can make mistakes, so always check the text. / "
                   "التسجيل بينرسل لـ Groq لتحويله لنص ولا بينحفظ عنا. التعرف على الكلام ممكن يغلط، راجع النص دايماً.")
        if st.button("Close / إغلاق", key="voice-close"):
            st.session_state["voice_preview_open"] = False
            st.rerun()
