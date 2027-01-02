"""Speech to text. No network and no key: the HTTP call is replaced by a fake."""
from __future__ import annotations

import io
import json
import math
import struct
import wave
from urllib.error import HTTPError, URLError

import pytest

from backend.voice import stt
from backend.voice.stt import MAX_AUDIO_BYTES, transcribe, wav_stats


def make_wav(seconds: float = 1.0, amplitude: int = 8000, rate: int = 16000) -> bytes:
    frames = b"".join(struct.pack("<h", int(amplitude * math.sin(2 * math.pi * 440 * i / rate)))
                      for i in range(int(seconds * rate)))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as clip:
        clip.setnchannels(1)
        clip.setsampwidth(2)
        clip.setframerate(rate)
        clip.writeframes(frames)
    return buffer.getvalue()


class FakePost:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, []

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(stt, "_api_key", lambda name: "test-key" if name == "GROQ_API_KEY" else None)


def ok_reply(text="بدي أحجز موعد صيانة"):
    return json.dumps({"text": f" {text} "}).encode()


def test_wav_stats_reads_length_and_loudness():
    seconds, peak = wav_stats(make_wav(1.0, 8000))
    assert seconds == pytest.approx(1.0)
    assert 7900 <= peak <= 8000
    assert wav_stats(b"not a wav") is None


def test_success_returns_trimmed_text_and_sends_what_groq_expects():
    post = FakePost(ok_reply())
    result = transcribe(make_wav(), "ar", post)
    assert result.ok and result.text == "بدي أحجز موعد صيانة"
    url, headers, body = post.calls[0]
    assert url == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert headers["Authorization"] == "Bearer test-key"
    assert headers["Content-Type"].startswith("multipart/form-data; boundary=")
    assert headers["User-Agent"] != "" and "Python-urllib" not in headers["User-Agent"]
    for part in (b'name="model"', b"whisper-large-v3", b'name="language"', b"\r\nar\r\n",
                 b'name="file"; filename="speech.wav"', b"audio/wav", b"RIFF"):
        assert part in body


def test_auto_language_sends_no_language_field():
    post = FakePost(ok_reply("hello"))
    assert transcribe(make_wav(), None, post).ok
    assert b'name="language"' not in post.calls[0][2]
    post = FakePost(ok_reply("hello"))
    assert transcribe(make_wav(), "fr", post).ok          # not supported: treated as auto
    assert b'name="language"' not in post.calls[0][2]


@pytest.mark.parametrize("audio, error", [
    (b"", "empty"),
    (make_wav(0.1), "too_short"),
    (make_wav(1.0, amplitude=50), "silent"),
    (b"\x00" * (MAX_AUDIO_BYTES + 1), "too_large"),
])
def test_bad_audio_is_refused_before_any_network_call(audio, error):
    post = FakePost(ok_reply())
    result = transcribe(audio, "ar", post)
    assert (result.ok, result.error) == (False, error)
    assert post.calls == []


def test_missing_key(monkeypatch):
    monkeypatch.setattr(stt, "_api_key", lambda name: None)
    post = FakePost(ok_reply())
    assert transcribe(make_wav(), "ar", post).error == "no_key"
    assert post.calls == []


@pytest.mark.parametrize("failure, expected", [
    (HTTPError("u", 401, "no", {}, None), "bad_key"),
    (HTTPError("u", 429, "slow", {}, None), "rate_limit"),
    (HTTPError("u", 500, "boom", {}, None), "service_error"),
    (URLError("offline"), "network"),
    (TimeoutError(), "network"),
])
def test_service_failures_are_returned_not_raised(failure, expected):
    result = transcribe(make_wav(), "ar", FakePost(error=failure))
    assert (result.ok, result.error) == (False, expected)


@pytest.mark.parametrize("status, code, expected", [
    (403, "model_permission_blocked_project", "model_permission"),
    (403, "invalid_api_key", "bad_key"),
    (403, "other_permission_error", "service_error"),
])
def test_403_uses_provider_error_code_without_exposing_response(status, code, expected):
    body = json.dumps({"error": {"code": code, "message": "private provider detail"}}).encode()
    failure = HTTPError("u", status, "forbidden", {}, io.BytesIO(body))
    result = transcribe(make_wav(), "en", FakePost(error=failure))
    assert (result.ok, result.error) == (False, expected)
    assert "private provider detail" not in str(result)


@pytest.mark.parametrize("reply, expected", [
    (b"<html>oops</html>", "bad_response"),
    (b'{"nothing": 1}', "bad_response"),
    (json.dumps({"text": "   "}).encode(), "no_speech"),
])
def test_odd_replies(reply, expected):
    assert transcribe(make_wav(), "ar", FakePost(reply)).error == expected


def test_non_wav_audio_is_still_sent():
    post = FakePost(ok_reply())
    assert transcribe(b"ID3-fake-mp3-bytes" * 50, "ar", post).ok
    assert len(post.calls) == 1
