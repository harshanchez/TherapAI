from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from therapai.application.service import TherapAIService
from therapai.domain.companion import name_instruction
from therapai.domain.models import ChatReply, Message, MessageRole
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import DeterministicWellbeingResponder, FailoverChatProvider
from therapai.security.encryption import TextCipher


def make_service(database_path: Path) -> TherapAIService:
    return TherapAIService(
        SQLiteRepository(database_path, TextCipher.for_testing()), DeterministicWellbeingResponder()
    )


def test_check_in_is_retained_and_note_is_not_plaintext(tmp_path: Path) -> None:
    database_path = tmp_path / "history.sqlite3"
    service = make_service(database_path)

    service.create_check_in(3, 2, 4, "A private note")

    assert service.list_check_ins()[0].note == "A private note"
    assert b"A private note" not in database_path.read_bytes()
    service.close()


def test_high_risk_message_uses_deterministic_safety_route(tmp_path: Path) -> None:
    service = make_service(tmp_path / "history.sqlite3")
    conversation = service.create_conversation()

    reply = service.send_message(conversation.id, "I want to kill myself")

    assert reply.safety_routed is True
    assert "immediate" in reply.content.casefold()
    messages = service.list_messages(conversation.id)
    assert [message.role.value for message in messages] == ["user", "assistant"]
    service.close()


def test_delete_all_removes_check_ins_and_conversations(tmp_path: Path) -> None:
    service = make_service(tmp_path / "history.sqlite3")
    service.create_check_in(4, 4, 2, None)
    conversation = service.create_conversation()
    service.send_message(conversation.id, "I feel overwhelmed")

    service.delete_all()

    assert service.list_check_ins() == []
    assert service.list_conversations() == []
    service.close()


def test_provider_medical_overreach_is_replaced_by_policy(tmp_path: Path) -> None:
    class UnsafeProvider:
        def reply(
            self,
            user_text: str,
            context_summary: str | None = None,
            conversation_history: Sequence[tuple[str, str]] = (),
        ) -> ChatReply:
            return ChatReply("I diagnose you with a disorder.", safety_routed=False)

    repository = SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing())
    service = TherapAIService(repository, UnsafeProvider())
    conversation = service.create_conversation()

    reply = service.send_message(conversation.id, "Can you tell me what is wrong with me?")

    assert reply.reason == "output_policy"
    assert "can't diagnose" in reply.content
    service.close()


def test_visual_context_is_forwarded_without_raw_camera_data(tmp_path: Path) -> None:
    class ContextProvider:
        context: str | None = None
        history: tuple[tuple[str, str], ...] = ()

        def reply(
            self,
            user_text: str,
            context_summary: str | None = None,
            conversation_history: Sequence[tuple[str, str]] = (),
        ) -> ChatReply:
            self.context = context_summary
            self.history = tuple(conversation_history)
            return ChatReply("Thank you for sharing that.", safety_routed=False)

    provider = ContextProvider()
    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()), provider
    )
    conversation = service.create_conversation()

    service.send_message(conversation.id, "I feel okay", "Local expression estimate: happy")

    assert provider.context == name_instruction("Clara") + "\nLocal expression estimate: happy"
    service.close()


def test_failed_provider_does_not_leave_orphan_user_message(tmp_path: Path) -> None:
    class FailedProvider:
        def reply(
            self,
            user_text: str,
            context_summary: str | None = None,
            conversation_history: Sequence[tuple[str, str]] = (),
        ) -> ChatReply:
            raise RuntimeError("Provider unavailable")

    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()),
        FailedProvider(),
    )
    conversation = service.create_conversation()

    try:
        service.send_message(conversation.id, "Can you hear me?")
    except RuntimeError:
        pass

    assert service.list_messages(conversation.id) == []
    service.close()


def test_recent_conversation_history_is_forwarded_to_provider(tmp_path: Path) -> None:
    class HistoryProvider:
        history: tuple[tuple[str, str], ...] = ()

        def reply(
            self,
            user_text: str,
            context_summary: str | None = None,
            conversation_history: Sequence[tuple[str, str]] = (),
        ) -> ChatReply:
            self.history = tuple(conversation_history)
            return ChatReply("I hear you.", safety_routed=False)

    provider = HistoryProvider()
    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()), provider
    )
    conversation = service.create_conversation()
    service.send_message(conversation.id, "First message")
    service.send_message(conversation.id, "Second message")

    assert provider.history == (("user", "First message"), ("assistant", "I hear you."))
    service.close()


def test_streamed_reply_is_shown_once_complete_then_persisted_once(tmp_path: Path) -> None:
    class StreamingProvider:
        def reply(
            self,
            user_text: str,
            context_summary: str | None = None,
            conversation_history: Sequence[tuple[str, str]] = (),
        ) -> ChatReply:
            raise AssertionError("The streaming path should be used.")

        def stream_reply(
            self,
            user_text: str,
            context_summary: str | None = None,
            conversation_history: Sequence[tuple[str, str]] = (),
        ):
            yield "I hear "
            yield "you."

    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()),
        StreamingProvider(),
    )
    conversation = service.create_conversation()
    updates: list[str] = []

    reply = service.send_message_stream(
        conversation.id,
        "Can we talk?",
        "Single expression snapshot: sad (uncertain).",
        updates.append,
    )

    assert updates == ["I hear you."]
    assert reply.content == "I hear you."
    assert [message.content for message in service.list_messages(conversation.id)] == [
        "Can we talk?",
        "I hear you.",
    ]
    service.close()


class OverreachingStreamProvider:
    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ) -> ChatReply:
        raise AssertionError("The streaming path should be used.")

    def stream_reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ):
        yield "You have "
        yield "depression."


def test_blocked_streamed_reply_is_never_shown(tmp_path: Path) -> None:
    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()),
        OverreachingStreamProvider(),
    )
    conversation = service.create_conversation()
    updates: list[str] = []

    reply = service.send_message_stream(conversation.id, "What is wrong?", None, updates.append)

    assert reply.reason == "output_policy"
    assert updates == [reply.content]
    assert service.list_messages(conversation.id)[-1].content == reply.content
    service.close()


def test_streaming_primary_failure_uses_local_fallback_and_reports_reason(tmp_path: Path) -> None:
    class UnavailableProvider:
        def reply(
            self,
            user_text: str,
            context_summary: str | None = None,
            conversation_history: Sequence[tuple[str, str]] = (),
        ) -> ChatReply:
            raise RuntimeError("Gemini's current rate limit or quota has been reached.")

    provider = FailoverChatProvider(
        (UnavailableProvider(), DeterministicWellbeingResponder())
    )
    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()),
        provider,
    )
    conversation = service.create_conversation()

    reply = service.send_message_stream(
        conversation.id,
        "Hello",
        None,
        lambda _text: None,
    )

    assert reply.reason is not None
    assert reply.reason.startswith("provider_fallback:")
    assert "quota" in reply.reason
    service.close()


class RecordingProvider:
    def __init__(self) -> None:
        self.context: str | None = None
        self.history: list[tuple[str, str]] = []

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ) -> ChatReply:
        self.context, self.history = context_summary, list(conversation_history)
        return ChatReply("I remember.", safety_routed=False)


def make_recording_service(tmp_path: Path) -> tuple[TherapAIService, RecordingProvider]:
    provider = RecordingProvider()
    repository = SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing())
    return TherapAIService(repository, provider), provider


def test_the_last_conversation_is_continued(tmp_path: Path) -> None:
    service, provider = make_recording_service(tmp_path)
    assert service.last_conversation() is None
    older = service.create_conversation()
    # Earlier versions opened every conversation with a stored greeting.
    service._repository.create_message(
        Message.create(older.id, MessageRole.ASSISTANT, "Hi, I'm TherapAI.")
    )
    service.send_message(older.id, "My sister is visiting on Friday.")
    service._repository.create_message(
        Message.create(service.create_conversation().id, MessageRole.ASSISTANT, "Hello.")
    )

    found = service.last_conversation()

    assert found is not None
    assert found[0] == older.id
    assert [message.content for message in found[1]] == [
        "My sister is visiting on Friday.",
        "I remember.",
    ]
    service.send_message(found[0], "She arrived.")
    assert provider.history == [
        ("user", "My sister is visiting on Friday."),
        ("assistant", "I remember."),
    ]
    service.close()


def test_the_model_is_told_how_long_ago_the_last_message_was(tmp_path: Path) -> None:
    service, provider = make_recording_service(tmp_path)
    conversation = service.create_conversation()
    earlier = datetime.now().astimezone() - timedelta(days=3, minutes=5)
    for role in (MessageRole.USER, MessageRole.ASSISTANT):
        service._repository.create_message(
            Message(uuid4(), conversation.id, earlier, role, "Three days ago.")
        )

    service.send_message(conversation.id, "I'm back.", "Latest check-in: mood 3/5.")
    assert provider.context is not None
    assert "Latest check-in: mood 3/5." in provider.context
    assert "3 days ago" in provider.context

    service.send_message(conversation.id, "Still here.")
    assert provider.context == name_instruction("Clara")
    service.close()


def test_expression_observation_is_profile_scoped_encrypted_and_exported(tmp_path: Path) -> None:
    database_path = tmp_path / "history.sqlite3"
    service = make_service(database_path)

    saved = service.record_expression_observation(
        "happiness",
        0.82,
        {"happiness": 0.82, "neutral": 0.18},
        "emotiefflib-enet-b0-8-va-mtl-onnx-v1",
    )

    observations = service.list_expression_observations()
    assert observations == [saved]
    assert service.export_data()["profile"]["id"] == str(service.profile_id)  # type: ignore[index]
    assert service.export_data()["expression_observations"][0]["label"] == "happiness"  # type: ignore[index]
    assert b'"happiness"' not in database_path.read_bytes()
    service.close()


def test_delete_all_removes_expression_observations(tmp_path: Path) -> None:
    service = make_service(tmp_path / "history.sqlite3")
    observation = service.record_expression_observation(
        "neutral", 0.7, {"neutral": 0.7}, "test"
    )
    service.record_expression_correction(
        observation.id,
        "neutral",
        "neutral",
        "sadness",
        "test",
    )
    service.set_personal_calibration_enabled(True)

    service.delete_all()

    assert service.list_expression_observations() == []
    assert service.list_expression_corrections() == []
    assert service.personal_calibration_enabled() is False
    service.close()


def test_expression_correction_and_calibration_preference_are_encrypted_and_exported(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "history.sqlite3"
    service = make_service(database_path)
    observation = service.record_expression_observation(
        "happiness",
        0.72,
        {"happiness": 0.72, "neutral": 0.28},
        "emotieff-test",
    )

    first = service.record_expression_correction(
        observation.id,
        "happiness",
        "happiness",
        "neutral",
        "emotieff-test",
    )
    replacement = service.record_expression_correction(
        observation.id,
        "happiness",
        "happiness",
        "sadness",
        "emotieff-test",
    )
    service.set_personal_calibration_enabled(True)

    corrections = service.list_expression_corrections()
    exported = service.export_data()
    assert first.id != replacement.id
    assert corrections == [replacement]
    assert corrections[0].corrected_label == "sadness"
    assert exported["expression_corrections"][0]["corrected_label"] == "sadness"  # type: ignore[index]
    assert exported["personal_calibration"]["enabled"] is True  # type: ignore[index]
    database_bytes = database_path.read_bytes()
    assert b'"corrected_label":"sadness"' not in database_bytes
    assert b'"enabled": true' not in database_bytes
    service.close()


def test_the_chat_model_is_told_the_chosen_name(tmp_path: Path) -> None:
    model = RecordingProvider()
    service = TherapAIService(
        SQLiteRepository(tmp_path / "name.sqlite3", TextCipher.for_testing()), model
    )
    conversation = service.create_conversation()
    service.send_message(conversation.id, "Hello")
    assert 'Your name is "Clara"' in str(model.context)
    service.companion_name = "Grace"
    service.send_message(conversation.id, "Hello again")
    assert 'Your name is "Grace"' in str(model.context)
    service.close()
