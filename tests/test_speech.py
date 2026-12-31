"""Gemini's voice, with stand-in answers instead of the internet."""

from __future__ import annotations

import base64
import json
from email.message import Message
from io import BytesIO
from typing import Any
from urllib.error import HTTPError

import pytest

from therapai.providers import speech
from therapai.providers.speech import GeminiVoice, VoiceUnavailable


def event(sound: bytes = b"", reason: str | None = None) -> bytes:
    data = {"mimeType": "audio/l16", "data": base64.b64encode(sound).decode()}
    parts = [{"inlineData": data}] if sound else [{"text": ""}]
    candidate: dict[str, Any] = {"content": {"parts": parts}}
    if reason:
        candidate["finishReason"] = reason
    return b"data: " + json.dumps({"candidates": [candidate]}).encode() + b"\n"


class Service:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.answer: bytes | Exception = event(b"\1\2") + b"\n" + event(b"\3\4") + event(reason="STOP")
        self.requests: list[Any] = []
        self.now = 1_000.0
        monkeypatch.setattr(speech, "urlopen", self._open)
        monkeypatch.setattr(speech, "monotonic", lambda: self.now)

    def _open(self, request: Any, timeout: float) -> BytesIO:
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return BytesIO(self.answer)

    def refuse(self, code: int, *details: dict[str, Any]) -> None:
        body = json.dumps({"error": {"code": code, "details": details}}).encode()
        self.answer = HTTPError("https://example.test", code, "", Message(), BytesIO(body))


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> Service:
    return Service(monkeypatch)


def test_sound_arrives_piece_by_piece(service: Service) -> None:
    assert list(GeminiVoice("key").speak("Hello <sigh> there.", "Sulafat")) == [b"\1\2", b"\3\4"]
    sent = json.loads(service.requests[0].data)
    assert sent["contents"] == [{"role": "user", "parts": [{"text": "Hello sigh there."}]}]
    assert "Sulafat" in json.dumps(sent["generationConfig"])
    assert "key" not in service.requests[0].full_url


def test_after_a_limit_it_waits_as_long_as_google_asks(service: Service) -> None:
    good = service.answer
    voice = GeminiVoice("key")
    service.refuse(429, {"retryDelay": "42.5s"})
    with pytest.raises(VoiceUnavailable, match="limit for the moment"):
        list(voice.speak("Hello.", "Sulafat"))

    service.answer = good
    service.now += 42
    with pytest.raises(VoiceUnavailable, match="limit for the moment"):
        list(voice.speak("Hello.", "Sulafat"))
    assert len(service.requests) == 1

    service.now += 1
    assert list(voice.speak("Hello.", "Sulafat"))


def test_a_daily_limit_rests_longer(service: Service) -> None:
    voice = GeminiVoice("key")
    service.refuse(429, {"violations": [{"quotaId": "RequestsPerDayPerProject"}]}, {"retryDelay": "9s"})
    with pytest.raises(VoiceUnavailable, match="limit for today"):
        list(voice.speak("Hello.", "Sulafat"))
    service.now += 600
    assert voice.resting


@pytest.mark.parametrize("problem", [TimeoutError(), OSError(), b"data: nonsense\n"])
def test_a_problem_is_explained(service: Service, problem: Exception | bytes) -> None:
    service.answer = problem
    voice = GeminiVoice("key")
    with pytest.raises(VoiceUnavailable, match="did not answer"):
        list(voice.speak("Hello.", "Sulafat"))
    assert voice.resting


def test_a_reply_cut_short_is_noticed_but_the_next_one_is_tried(service: Service) -> None:
    service.answer = event(b"\1\2")
    voice = GeminiVoice("key")
    with pytest.raises(VoiceUnavailable, match="did not finish"):
        list(voice.speak("Hello.", "Sulafat"))
    assert not voice.resting


def test_without_a_key_there_is_no_gemini_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(speech, "load_local_secrets", dict)
    assert speech.gemini_voice_from_secrets() is None
