from __future__ import annotations

import json
from email.message import Message
from http.client import IncompleteRead
from typing import Any
from urllib.error import HTTPError, URLError

import pytest
from pytest import MonkeyPatch

from therapai.providers import chat
from therapai.providers.prompts import THERAPAI_SYSTEM_PROMPT


class FakeResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")


class FakeStreamingResponse:
    def __init__(self, events: list[dict[str, Any] | str]) -> None:
        self._events = events

    def __enter__(self) -> FakeStreamingResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def __iter__(self):  # type: ignore[no-untyped-def]
        for event in self._events:
            value = event if isinstance(event, str) else json.dumps(event)
            yield f"data: {value}\n".encode()


class FakeGatewayStreamResponse:
    def __enter__(self) -> FakeGatewayStreamResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def __iter__(self):  # type: ignore[no-untyped-def]
        yield b"event: status\n"
        yield b'data: {"stage": "generating"}\n'
        yield b"\n"
        yield b"event: final\n"
        yield b'data: {"content": "I am here with you.", "safety_routed": false}\n'
        yield b"\n"


def test_gemini_compatible_provider_sends_context_history_and_current_message(
    monkeypatch: MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: int) -> FakeResponse:
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse(
            {"choices": [{"message": {"content": "Let us take this one step at a time."}}]}
        )

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    provider = chat.OpenAICompatibleChatProvider.from_values(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "test-key",
        "gemini-3.7-flash",
    )

    reply = provider.reply(
        "What should I do next?",
        "Latest check-in: stress 4/5. Latest expression estimate: sad.",
        (("user", "Today was difficult."), ("assistant", "What happened?")),
    )

    assert reply.content == "Let us take this one step at a time."
    assert captured["url"].endswith("/v1beta/openai/chat/completions")
    assert captured["payload"]["model"] == "gemini-3.7-flash"
    assert captured["payload"]["messages"][0]["content"] == THERAPAI_SYSTEM_PROMPT
    assert [item["role"] for item in captured["payload"]["messages"]] == [
        "system",
        "system",
        "user",
        "assistant",
        "user",
    ]
    assert "Latest expression estimate" in captured["payload"]["messages"][1]["content"]


def test_direct_gemini_stream_uses_low_thinking_and_bounded_output(
    monkeypatch: MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: float) -> FakeStreamingResponse:
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeStreamingResponse(
            [
                {"choices": [{"delta": {"role": "assistant"}}]},
                {"choices": [{"delta": {"content": "I hear "}}]},
                {"choices": [{"delta": {"content": "you."}}]},
                "[DONE]",
            ]
        )

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    provider = chat.gemini_chat_provider("test-key")

    chunks = list(provider.stream_reply("Hi", "Single expression snapshot: neutral."))

    assert chunks == ["I hear ", "you."]
    assert captured["timeout"] == 12
    assert captured["payload"]["model"] == "gemini-helium"
    assert captured["payload"]["stream"] is True
    assert captured["payload"]["max_completion_tokens"] == 1_024
    assert captured["payload"]["extra_body"] == {
        "google": {
            "thinking_config": {
                "thinking_level": "low",
                "include_thoughts": False,
            }
        }
    }


def test_direct_gemini_retries_transient_failure_before_streaming(
    monkeypatch: MonkeyPatch,
) -> None:
    calls = 0
    delays: list[float] = []

    def fake_urlopen(_request: Any, timeout: float) -> FakeStreamingResponse:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise HTTPError("https://example.test", 503, "unavailable", Message(), None)
        return FakeStreamingResponse(
            [
                {"choices": [{"delta": {"content": "Ready."}}]},
                "[DONE]",
            ]
        )

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    monkeypatch.setattr(chat, "sleep", lambda delay: delays.append(delay))
    provider = chat.gemini_chat_provider("test-key")

    assert list(provider.stream_reply("Hello")) == ["Ready."]
    assert calls == 2
    assert delays == [1.0]


def test_gemini_stream_continues_once_when_token_limit_interrupts_answer(
    monkeypatch: MonkeyPatch,
) -> None:
    payloads: list[dict[str, Any]] = []
    responses = iter(
        (
            FakeStreamingResponse(
                [
                    {"choices": [{"delta": {"content": "The first part "}}]},
                    {"choices": [{"delta": {}, "finish_reason": "length"}]},
                    "[DONE]",
                ]
            ),
            FakeStreamingResponse(
                [
                    {"choices": [{"delta": {"content": "finishes here."}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                    "[DONE]",
                ]
            ),
        )
    )

    def fake_urlopen(request: Any, timeout: float) -> FakeStreamingResponse:
        payloads.append(json.loads(request.data.decode("utf-8")))
        return next(responses)

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    provider = chat.gemini_chat_provider("test-key")

    chunks = list(provider.stream_reply("Help me think this through."))

    assert "".join(chunks) == "The first part finishes here."
    assert len(payloads) == 2
    assert payloads[1]["messages"][-2] == {
        "role": "assistant",
        "content": "The first part ",
    }
    assert "without repeating" in payloads[1]["messages"][-1]["content"]


def test_gemini_quota_error_is_actionable(monkeypatch: MonkeyPatch) -> None:
    calls = 0

    def fake_urlopen(_request: Any, timeout: float) -> FakeResponse:
        nonlocal calls
        calls += 1
        raise HTTPError("https://example.test", 429, "quota", Message(), None)

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    monkeypatch.setattr(chat, "sleep", lambda _delay: None)
    provider = chat.gemini_chat_provider("test-key")

    try:
        list(provider.stream_reply("Hello"))
    except RuntimeError as exc:
        assert "quota" in str(exc).casefold()
    else:
        raise AssertionError("Quota errors must not be reported as generic failures.")
    # The free limit resets daily, so asking the same model again only delays the backup.
    assert calls == 1


def test_desktop_gateway_forwards_multimodal_context_to_cloud_api(
    monkeypatch: MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: int) -> FakeResponse:
        captured["url"] = request.full_url
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse(
            {"content": "I am here with you.", "safety_routed": False, "reason": None}
        )

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    gateway = chat.VercelChatGateway.from_values("https://therapai.example", "desktop-token")

    reply = gateway.reply(
        "Can we talk?",
        "Latest expression estimate: neutral.",
        (("user", "Hello"), ("assistant", "Hi there")),
    )

    assert reply.content == "I am here with you."
    assert captured["url"] == "https://therapai.example/v1/cloud-chat"
    assert captured["payload"] == {
        "content": "Can we talk?",
        "context_summary": "Latest expression estimate: neutral.",
        "history": [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there"},
        ],
    }


def test_desktop_gateway_consumes_validated_vercel_stream(monkeypatch: MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: int) -> FakeGatewayStreamResponse:
        captured["url"] = request.full_url
        captured["accept"] = request.get_header("Accept")
        captured["timeout"] = timeout
        return FakeGatewayStreamResponse()

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    gateway = chat.VercelChatGateway.from_values("https://therapai.example", "desktop-token")

    chunks = list(gateway.stream_reply("Can we talk?"))

    assert chunks == ["I am here with you."]
    assert captured == {
        "url": "https://therapai.example/v1/cloud-chat/stream",
        "accept": "text/event-stream",
        "timeout": 35,
    }


class FakeFailedGatewayStream(FakeGatewayStreamResponse):
    def __iter__(self):  # type: ignore[no-untyped-def]
        yield b"event: status\n"
        yield b'data: {"stage": "generating"}\n'
        yield b"\n"
        yield b"event: error\n"
        yield b'data: {"detail": "Gemini\'s current rate limit or quota has been reached."}\n'
        yield b"\n"


class FakeDroppedGatewayStream(FakeGatewayStreamResponse):
    def __init__(self, error: Exception) -> None:
        self._error = error

    def __iter__(self):  # type: ignore[no-untyped-def]
        yield b"event: status\n"
        raise self._error


def test_desktop_gateway_reports_cloud_stream_error(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(chat, "urlopen", lambda _request, timeout: FakeFailedGatewayStream())
    gateway = chat.VercelChatGateway.from_values("https://therapai.example", "desktop-token")

    with pytest.raises(RuntimeError, match="rate limit or quota"):
        list(gateway.stream_reply("Can we talk?"))


@pytest.mark.parametrize("error", [IncompleteRead(b""), ConnectionResetError("reset")])
def test_desktop_gateway_reports_dropped_connection(
    monkeypatch: MonkeyPatch, error: Exception
) -> None:
    monkeypatch.setattr(chat, "urlopen", lambda _request, timeout: FakeDroppedGatewayStream(error))
    gateway = chat.VercelChatGateway.from_values("https://therapai.example", "desktop-token")

    with pytest.raises(RuntimeError, match="cloud chat is unavailable"):
        list(gateway.stream_reply("Can we talk?"))


def test_ollama_discovery_prefers_qwen_and_chat_stays_on_loopback(
    monkeypatch: MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []

    def fake_urlopen(request: Any, timeout: float) -> FakeResponse:
        item: dict[str, Any] = {"url": request.full_url, "timeout": timeout}
        if request.data is None:
            response = FakeResponse(
                {
                    "models": [
                        {"name": "llama3.2:3b"},
                        {"name": "qwen3:4b"},
                    ]
                }
            )
        else:
            item["payload"] = json.loads(request.data.decode("utf-8"))
            response = FakeResponse({"message": {"role": "assistant", "content": "I hear you."}})
        captured.append(item)
        return response

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    monkeypatch.delenv("THERAPAI_OLLAMA_MODEL", raising=False)
    provider = chat.OllamaChatProvider.discover()

    assert provider is not None
    assert provider.model == "qwen3:4b"
    reply = provider.reply(
        "I had a difficult day.",
        "Expression estimate: sad (uncertain).",
        (("user", "Can we talk?"), ("assistant", "Of course.")),
    )
    assert reply.content == "I hear you."
    assert captured[0]["url"] == "http://127.0.0.1:11434/api/tags"
    assert captured[1]["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured[1]["payload"]["model"] == "qwen3:4b"
    assert "Expression estimate" in captured[1]["payload"]["messages"][1]["content"]


def test_ollama_provider_rejects_nonlocal_urls() -> None:
    try:
        chat.OllamaChatProvider.from_values("https://example.com", "qwen3:4b")
    except ValueError as exc:
        assert "loopback" in str(exc)
    else:
        raise AssertionError("A local provider must not accept a remote URL.")


@pytest.mark.parametrize("failure", [TimeoutError(), URLError(TimeoutError())])
def test_timed_out_model_is_not_asked_again_before_the_backup(
    monkeypatch: MonkeyPatch, failure: Exception
) -> None:
    calls = 0

    def fake_urlopen(_request: Any, timeout: float) -> FakeStreamingResponse:
        nonlocal calls
        calls += 1
        raise failure

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    monkeypatch.setattr(chat, "sleep", lambda _delay: None)

    with pytest.raises(RuntimeError, match="did not begin responding within 12 seconds"):
        list(chat.gemini_chat_provider("test-key").stream_reply("Hello"))
    assert calls == 1


def test_groq_backup_sends_its_own_request_format(monkeypatch: MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: float) -> FakeStreamingResponse:
        captured["url"] = request.full_url
        captured["user_agent"] = request.get_header("User-agent")
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeStreamingResponse([{"choices": [{"delta": {"content": "Hi."}}]}, "[DONE]"])

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)

    assert list(chat.groq_chat_provider("test-key").stream_reply("Hello")) == ["Hi."]
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    # Groq's edge refuses Python's default client name with HTTP 403.
    assert not captured["user_agent"].startswith("Python-urllib")
    assert captured["payload"]["model"] == "openai/gpt-oss-120b"
    assert captured["payload"]["reasoning_effort"] == "low"
    assert "extra_body" not in captured["payload"]


def test_provider_errors_name_the_service_that_failed(monkeypatch: MonkeyPatch) -> None:
    def fake_urlopen(_request: Any, timeout: float) -> FakeResponse:
        raise HTTPError("https://example.test", 401, "key", Message(), None)

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match="Groq rejected the API key"):
        chat.groq_chat_provider("test-key").reply("Hello")


def test_failover_reports_which_model_answered(monkeypatch: MonkeyPatch) -> None:
    def fake_urlopen(request: Any, timeout: float) -> FakeStreamingResponse:
        if "googleapis" in request.full_url:
            raise TimeoutError
        return FakeStreamingResponse([{"choices": [{"delta": {"content": "Hi."}}]}, "[DONE]"])

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    provider = chat.FailoverChatProvider(
        (chat.gemini_chat_provider("test-key"), chat.groq_chat_provider("test-key"))
    )

    assert list(provider.stream_reply("Hello")) == ["Hi."]
    assert provider.last_fallback is not None
    assert provider.last_fallback.answered_by == "GPT-OSS 120B on Groq"
    assert "did not begin responding" in provider.last_fallback.error


def test_long_histories_keep_the_newest_messages_that_fit() -> None:
    short = [("user", f"message {number}") for number in range(100)]
    assert chat.recent_history(short) == short[-chat.HISTORY_MESSAGES :]
    long = [("user", "x" * 7_000), ("assistant", "y" * 7_000), ("user", "z" * 7_000)]
    assert chat.recent_history(long) == long[1:]
    assert chat.recent_history([("system", "hidden"), ("user", " "), ("user", "hi")]) == [("user", "hi")]


class Model:
    """A chat model that answers, or fails with the given error, and counts how often it is asked."""

    def __init__(self, label: str, error: RuntimeError | None = None) -> None:
        self.label = label
        self.error = error
        self.asked = 0

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: chat.ChatHistory = (),
    ) -> chat.ChatReply:
        self.asked += 1
        if self.error:
            raise self.error
        return chat.ChatReply(f"{self.label} answers.", safety_routed=False)


def ask(provider: chat.FailoverChatProvider, streamed: bool) -> str:
    if streamed:
        return "".join(provider.stream_reply("Hello"))
    return provider.reply("Hello").content


@pytest.mark.parametrize("streamed", [True, False])
def test_a_model_that_timed_out_is_skipped_for_ten_minutes(
    monkeypatch: MonkeyPatch, streamed: bool
) -> None:
    now = 1_000.0
    monkeypatch.setattr(chat, "monotonic", lambda: now)
    slow, backup = Model("Slow", chat.ChatTimeoutError("Too slow.")), Model("Backup")
    provider = chat.FailoverChatProvider((slow, backup))
    assert ask(provider, streamed) == "Backup answers."

    now += 599
    slow.error = None
    assert ask(provider, streamed) == "Backup answers."
    assert slow.asked == 1
    assert provider.last_fallback is not None
    assert provider.last_fallback.error == "Slow was too slow, so it is skipped for 1 more minute."

    now += 1
    assert ask(provider, streamed) == "Slow answers."
    assert provider.last_fallback is None


@pytest.mark.parametrize("streamed", [True, False])
def test_a_skipped_model_is_still_the_last_resort(streamed: bool) -> None:
    slow, backup = Model("Slow", chat.ChatTimeoutError("Too slow.")), Model("Backup")
    provider = chat.FailoverChatProvider((slow, backup))
    ask(provider, streamed)
    slow.error, backup.error = None, RuntimeError("Quota reached.")
    assert ask(provider, streamed) == "Slow answers."
    backup.error = None
    assert ask(provider, streamed) == "Slow answers.", "answering ends the rest"


def test_other_failures_do_not_make_a_model_wait() -> None:
    busy, backup = Model("Busy", RuntimeError("HTTP 503.")), Model("Backup")
    provider = chat.FailoverChatProvider((busy, backup))
    ask(provider, True)
    busy.error = None
    assert ask(provider, True) == "Busy answers."


@pytest.mark.parametrize("error", [TimeoutError(), URLError(TimeoutError())])
def test_a_slow_service_is_reported_as_a_timeout(
    monkeypatch: MonkeyPatch, error: Exception
) -> None:
    def slow(*_args: object, **_kwargs: object) -> None:
        raise error

    monkeypatch.setattr(chat, "urlopen", slow)
    with pytest.raises(chat.ChatTimeoutError):
        list(chat.gemini_chat_provider("test-key").stream_reply("Hello"))
