"""Gemini's spoken voices. Receives a reply that was already checked, and returns sound."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
from collections.abc import Iterator
from http.client import HTTPException
from time import monotonic
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from therapai.security.secrets import load_local_secrets

logger = logging.getLogger(__name__)

SPEECH_MODEL = "gemini-3.8-flash-tts"
SPEECH_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:streamGenerateContent?alt=sse"
SPEECH_RATE = 24_000
# What the person reads, and Google's name for that voice.
GEMINI_VOICES = (("Warm", "Sulafat"), ("Soft", "Achernar"), ("Gentle", "Vindemiatrix"))
# Sound normally begins after about a second. A longer silence is worse than the other voice.
LONGEST_WAIT_SECONDS = 6
REST_AFTER_FAILURE_SECONDS = 300
REST_AFTER_DAILY_LIMIT_SECONDS = 3_600


class VoiceUnavailable(RuntimeError):
    """Gemini could not speak. The message is a sentence for the person."""


class GeminiVoice:
    """Speaks one reply per request. After a failure it rests, so later replies do not wait."""

    def __init__(self, api_key: str, model: str = SPEECH_MODEL) -> None:
        self._key = api_key.strip()
        self._model = model
        self._rest_until = 0.0
        self._reason = ""

    @property
    def resting(self) -> bool:
        return monotonic() < self._rest_until

    def speak(self, text: str, voice: str) -> Iterator[bytes]:
        """Yield 16-bit mono sound at SPEECH_RATE while it is being made."""

        if self.resting:
            raise VoiceUnavailable(self._reason)
        # Angle brackets would be taken as directions such as <sigh>.
        body = {
            "contents": [
                {"role": "user", "parts": [{"text": text.replace("<", "").replace(">", "")}]}
            ],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
            },
        }
        request = Request(
            SPEECH_URL.format(self._model),
            data=json.dumps(body).encode("utf-8"),
            headers={"x-goog-api-key": self._key, "Content-Type": "application/json"},
        )
        finished = False
        try:
            with urlopen(request, timeout=LONGEST_WAIT_SECONDS) as response:  # noqa: S310
                for line in response:
                    if not line.startswith(b"data:"):
                        continue
                    sound, reason = _read(json.loads(line[5:]))
                    finished = finished or reason == "STOP"
                    if sound:
                        yield sound
        except HTTPError as exc:
            self._rest(*_explain(exc), exc)
        except (OSError, HTTPException, ValueError, TypeError, AttributeError) as exc:
            self._rest("Gemini's voice did not answer.", REST_AFTER_FAILURE_SECONDS, exc)
        if not finished:
            # Something about this reply, not about the service, so the next one may work.
            raise VoiceUnavailable("Gemini's voice did not finish.")

    def _rest(self, reason: str, seconds: float, cause: Exception) -> None:
        # The cause can hold the request, so only its kind is logged.
        logger.warning("Gemini's voice rests for %.0f s: %s", seconds, type(cause).__name__)
        self._reason = reason
        self._rest_until = monotonic() + seconds
        raise VoiceUnavailable(reason) from cause


def _read(event: dict[str, Any]) -> tuple[bytes, str]:
    sound, reason = b"", ""
    for candidate in event.get("candidates", []):
        reason = candidate.get("finishReason") or reason
        for part in (candidate.get("content") or {}).get("parts", []):
            if "inlineData" in part:
                try:
                    sound += base64.b64decode(part["inlineData"]["data"], validate=True)
                except (KeyError, binascii.Error) as exc:
                    raise ValueError("The sound could not be read.") from exc
    return sound, reason


def _explain(exc: HTTPError) -> tuple[str, float]:
    if exc.code in {400, 401, 403}:
        return "Gemini refused the voice request. Check your key.", REST_AFTER_FAILURE_SECONDS
    if exc.code != 429:
        return "Gemini's voice is not available right now.", REST_AFTER_FAILURE_SECONDS
    try:
        answer = exc.read().decode("utf-8", "replace")
        details = json.loads(answer)["error"].get("details", [])
        delays = [item["retryDelay"] for item in details if "retryDelay" in item]
        seconds = float(delays[0].rstrip("s")) if delays else 60.0
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
        answer, seconds = "", 60.0
    if "PerDay" in answer:
        return "Gemini's voice has reached its limit for today.", REST_AFTER_DAILY_LIMIT_SECONDS
    return "Gemini's voice has reached its limit for the moment.", min(max(seconds, 5.0), 300.0)


def gemini_voice_from_secrets() -> GeminiVoice | None:
    try:
        key = load_local_secrets().get("GEMINI_API_KEY")
    except RuntimeError:
        return None
    model = os.getenv("THERAPAI_GEMINI_SPEECH_MODEL", SPEECH_MODEL)
    return GeminiVoice(key, model) if key else None
