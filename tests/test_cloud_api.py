from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from therapai.api.cloud import create_cloud_app
from therapai.domain.models import ChatReply
from therapai.providers.chat import FailoverChatProvider, cloud_chat_provider_from_environment


class FakeCloudProvider:
    context_summary: str | None = None
    conversation_history: tuple[tuple[str, str], ...] = ()

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ) -> ChatReply:
        self.context_summary = context_summary
        self.conversation_history = tuple(conversation_history)
        return ChatReply(content="A small pause can be a useful first step.", safety_routed=False)

    def stream_reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ) -> Iterator[str]:
        self.context_summary = context_summary
        self.conversation_history = tuple(conversation_history)
        yield "A small pause can "
        yield "be a useful first step."


class UnavailableCloudProvider:
    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ) -> ChatReply:
        raise RuntimeError("Primary quota exhausted")


def test_cloud_function_is_stateless_and_uses_safety_route() -> None:
    provider = FakeCloudProvider()
    client = TestClient(create_cloud_app(provider))

    assert client.get("/health").json() == {
        "status": "ok",
        "service": "cloud-chat",
        "provider": "configured",
    }
    ordinary = client.post("/v1/cloud-chat", json={"content": "I feel overwhelmed"})
    assert ordinary.status_code == 200
    assert ordinary.json()["content"] == "A small pause can be a useful first step."

    contextual = client.post(
        "/v1/cloud-chat",
        json={
            "content": "What should I focus on?",
            "context_summary": "Latest explicit check-in: stress 4/5.",
            "history": [
                {"role": "user", "content": "It has been a long day."},
                {"role": "assistant", "content": "What feels most pressing?"},
            ],
        },
    )
    assert contextual.status_code == 200
    assert provider.context_summary == "Latest explicit check-in: stress 4/5."
    assert provider.conversation_history == (
        ("user", "It has been a long day."),
        ("assistant", "What feels most pressing?"),
    )

    high_risk = client.post("/v1/cloud-chat", json={"content": "I want to kill myself"})
    assert high_risk.status_code == 200
    assert high_risk.json()["safety_routed"] is True
    assert "immediate" in high_risk.json()["content"].casefold()


def test_cloud_stream_reports_status_then_validated_final_reply() -> None:
    client = TestClient(create_cloud_app(FakeCloudProvider()))

    response = client.post(
        "/v1/cloud-chat/stream",
        json={"content": "I had a difficult day."},
    )

    assert response.status_code == 200
    assert "event: status" in response.text
    assert '"stage": "generating"' in response.text
    assert "event: final" in response.text
    assert "A small pause can be a useful first step." in response.text


class CrashingCloudProvider:
    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ) -> ChatReply:
        raise ValueError("internal detail that must not leak")


def _stream_events(body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in body.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def test_cloud_stream_reports_provider_failure_as_error_event() -> None:
    client = TestClient(create_cloud_app(UnavailableCloudProvider()))

    response = client.post("/v1/cloud-chat/stream", json={"content": "I had a difficult day."})

    assert _stream_events(response.text) == [
        ("status", {"stage": "generating"}),
        ("error", {"detail": "Primary quota exhausted"}),
    ]


def test_cloud_stream_hides_unexpected_failure_details() -> None:
    client = TestClient(create_cloud_app(CrashingCloudProvider()))

    response = client.post("/v1/cloud-chat/stream", json={"content": "I had a difficult day."})

    events = _stream_events(response.text)
    assert [name for name, _data in events] == ["status", "error"]
    assert "internal detail" not in response.text


def test_cloud_provider_fails_over_after_primary_error() -> None:
    provider = FailoverChatProvider([UnavailableCloudProvider(), FakeCloudProvider()])

    reply = provider.reply("I had a difficult day")

    assert reply.content == "A small pause can be a useful first step."


def test_cloud_health_reports_missing_provider_configuration(monkeypatch: MonkeyPatch) -> None:
    for name in (
        "THERAPAI_CLOUD_PROVIDER_BASE_URL",
        "THERAPAI_CLOUD_PROVIDER_KEY",
        "THERAPAI_CLOUD_PROVIDER_MODEL",
        "THERAPAI_CLOUD_FALLBACK_BASE_URL",
        "THERAPAI_CLOUD_FALLBACK_KEY",
        "THERAPAI_CLOUD_FALLBACK_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)

    response = TestClient(create_cloud_app()).get("/health")

    assert response.json() == {
        "status": "degraded",
        "service": "cloud-chat",
        "provider": "not_configured",
    }


def test_cloud_environment_builds_gemini_with_groq_failover(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "THERAPAI_CLOUD_PROVIDER_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    )
    monkeypatch.setenv("THERAPAI_CLOUD_PROVIDER_KEY", "gemini-test-key")
    monkeypatch.setenv("THERAPAI_CLOUD_PROVIDER_MODEL", "gemini-3.7-flash")
    monkeypatch.setenv("THERAPAI_CLOUD_FALLBACK_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("THERAPAI_CLOUD_FALLBACK_KEY", "groq-test-key")
    monkeypatch.setenv("THERAPAI_CLOUD_FALLBACK_MODEL", "openai/gpt-oss-120b")

    provider = cloud_chat_provider_from_environment()

    assert isinstance(provider, FailoverChatProvider)
