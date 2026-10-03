from __future__ import annotations

import json
from email.message import Message
from typing import Any
from urllib.error import HTTPError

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
    assert captured["payload"]["model"] == "gemini-3.8-flash"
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
    def fake_urlopen(_request: Any, timeout: float) -> FakeResponse:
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
