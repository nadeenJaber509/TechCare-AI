"""Speech to text for push-to-talk. Input only: replies stay text.

The recording is sent to Groq (Whisper) for transcription. This code does not store it.
Errors are returned, never raised, so the chat page keeps working when speech fails.
"""
from __future__ import annotations

import array
import io
import json
import os
import sys
import uuid
import wave
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import BaseModel

from backend.evaluation_lab import _api_key

STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
STT_MODEL = os.getenv("TECHCARE_STT_MODEL", "whisper-large-v3")
LANGUAGES = {"ar", "en"}
MAX_AUDIO_BYTES = 5 * 1024 * 1024   # about 2.5 minutes of 16 kHz mono WAV
MIN_SECONDS = 0.4
MIN_PEAK = 300                      # out of 32767. A clip quieter than this is silence.
TIMEOUT_SECONDS = 30
# Groq sits behind Cloudflare, which can block the default Python user agent.
USER_AGENT = "TechCare-AI-Voice/0.1"

Post = Callable[[str, dict, bytes], bytes]


class Transcript(BaseModel):
    ok: bool
    text: str = ""
    # empty | too_large | too_short | silent | no_key | bad_key | model_permission | rate_limit | network
    # | service_error | bad_response | no_speech
    error: str | None = None


def wav_stats(data: bytes) -> tuple[float, int] | None:
    """(seconds, loudest sample) of a 16-bit WAV. None if it is not one we can read."""
    try:
        with wave.open(io.BytesIO(data)) as clip:
            if clip.getsampwidth() != 2 or clip.getframerate() <= 0:
                return None
            frames = clip.getnframes()
            seconds = frames / clip.getframerate()
            raw = clip.readframes(frames)
    except (wave.Error, EOFError):
        return None
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    return seconds, max(map(abs, samples), default=0)


def _multipart(fields: dict[str, str], filename: str, content_type: str, data: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
             for name, value in fields.items()]
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                  f"Content-Type: {content_type}\r\n\r\n").encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _post(url: str, headers: dict, body: bytes) -> bytes:
    request = Request(url, data=body, headers=headers, method="POST")
    with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def transcribe(audio: bytes, language: str | None = "ar", post: Post = _post) -> Transcript:
    """Turn one recording into text. `language` is "ar", "en" or None (let the model guess)."""
    if not audio:
        return Transcript(ok=False, error="empty")
    if len(audio) > MAX_AUDIO_BYTES:
        return Transcript(ok=False, error="too_large")
    stats = wav_stats(audio)
    if stats is not None:
        seconds, peak = stats
        if seconds < MIN_SECONDS:
            return Transcript(ok=False, error="too_short")
        if peak < MIN_PEAK:      # Whisper invents words for silence, so do not send it
            return Transcript(ok=False, error="silent")
    key = _api_key("GROQ_API_KEY")
    if not key:
        return Transcript(ok=False, error="no_key")

    fields = {"model": STT_MODEL, "response_format": "json", "temperature": "0"}
    if language in LANGUAGES:
        fields["language"] = language
    body, content_type = _multipart(fields, "speech.wav", "audio/wav", audio)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": content_type,
               "Accept": "application/json", "User-Agent": USER_AGENT}
    try:
        raw = post(STT_URL, headers, body)
    except HTTPError as error:
        reason = {401: "bad_key", 429: "rate_limit"}.get(error.code, "service_error")
        if error.code == 403:
            # Only the provider's machine-readable code is used. Never show its raw response.
            try:
                payload = json.load(error)
                code = payload.get("error", {}).get("code")
            except (ValueError, TypeError, AttributeError, OSError):
                code = None
            reason = ("model_permission" if code == "model_permission_blocked_project" else
                      "bad_key" if code == "invalid_api_key" else "service_error")
        return Transcript(ok=False, error=reason)
    except (URLError, TimeoutError, OSError):
        return Transcript(ok=False, error="network")
    try:
        text = str(json.loads(raw)["text"]).strip()
    except (ValueError, KeyError, TypeError):
        return Transcript(ok=False, error="bad_response")
    if not text:
        return Transcript(ok=False, error="no_speech")
    return Transcript(ok=True, text=text)
