"""Use cases coordinating safety, chat, and encrypted local history."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from therapai.domain.models import (
    ChatReply,
    CheckIn,
    Conversation,
    ExpressionCorrection,
    ExpressionObservation,
    Message,
    MessageRole,
)
from therapai.domain.safety import assess_message, screen_provider_reply
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import ChatModel, StreamingChatModel


class TherapAIService:
    def __init__(self, repository: SQLiteRepository, chat_model: ChatModel) -> None:
        self._repository = repository
        self._chat_model = chat_model

    def create_check_in(self, mood: int, energy: int, stress: int, note: str | None) -> CheckIn:
        return self._repository.create_check_in(CheckIn.create(mood, energy, stress, note))

    def list_check_ins(self) -> list[CheckIn]:
        return self._repository.list_check_ins()

    @property
    def profile_id(self) -> UUID:
        return self._repository.profile_id

    def record_expression_observation(
        self,
        label: str,
        confidence: float,
        scores: dict[str, float],
        model_version: str,
    ) -> ExpressionObservation:
        observation = ExpressionObservation.create(
            label,
            confidence,
            scores,
            model_version,
        )
        return self._repository.create_expression_observation(observation)

    def list_expression_observations(self, limit: int | None = None) -> list[ExpressionObservation]:
        return self._repository.list_expression_observations(limit)

    def record_expression_correction(
        self,
        observation_id: UUID,
        predicted_label: str,
        source_label: str,
        corrected_label: str | None,
        model_version: str,
    ) -> ExpressionCorrection:
        correction = ExpressionCorrection.create(
            observation_id,
            predicted_label,
            source_label,
            corrected_label,
            model_version,
        )
        return self._repository.upsert_expression_correction(correction)

    def list_expression_corrections(self) -> list[ExpressionCorrection]:
        return self._repository.list_expression_corrections()

    def set_personal_calibration_enabled(self, enabled: bool) -> None:
        self._repository.set_personal_calibration_enabled(enabled)

    def personal_calibration_enabled(self) -> bool:
        return self._repository.personal_calibration_enabled()

    def create_conversation(self, title: str = "New conversation") -> Conversation:
        return self._repository.create_conversation(Conversation.create(title))

    def list_conversations(self) -> list[Conversation]:
        return self._repository.list_conversations()

    def list_messages(self, conversation_id: UUID) -> list[Message]:
        return self._repository.list_messages(conversation_id)

    def send_message(
        self,
        conversation_id: UUID,
        content: str,
        context_summary: str | None = None,
    ) -> ChatReply:
        history = [
            (message.role.value, message.content)
            for message in self._repository.list_messages(conversation_id)[-12:]
            if message.role in {MessageRole.USER, MessageRole.ASSISTANT}
        ]
        reply = assess_message(content) or screen_provider_reply(
            self._chat_model.reply(content, context_summary, history)
        )
        self._repository.create_message_pair(
            Message.create(conversation_id, MessageRole.USER, content),
            Message.create(conversation_id, MessageRole.ASSISTANT, reply.content),
        )
        return reply

    def send_message_stream(
        self,
        conversation_id: UUID,
        content: str,
        context_summary: str | None,
        on_update: Callable[[str], None],
    ) -> ChatReply:
        """Stream cumulative visible text while retaining only the validated final message."""

        history = [
            (message.role.value, message.content)
            for message in self._repository.list_messages(conversation_id)[-12:]
            if message.role in {MessageRole.USER, MessageRole.ASSISTANT}
        ]
        safety_reply = assess_message(content)
        if safety_reply is not None:
            reply = safety_reply
            on_update(reply.content)
        else:
            if isinstance(self._chat_model, StreamingChatModel):
                assembled = ""
                for delta in self._chat_model.stream_reply(content, context_summary, history):
                    if not isinstance(delta, str) or not delta:
                        continue
                    assembled += delta
                    on_update(assembled)
                if not assembled.strip():
                    raise RuntimeError("The chat provider returned an empty response.")
                fallback_error = getattr(self._chat_model, "last_fallback_error", None)
                fallback_reason = (
                    f"provider_fallback:{fallback_error}" if fallback_error else None
                )
                reply = screen_provider_reply(
                    ChatReply(
                        assembled.strip(),
                        safety_routed=False,
                        reason=fallback_reason,
                    )
                )
                if reply.content != assembled.strip():
                    on_update(reply.content)
            else:
                reply = screen_provider_reply(
                    self._chat_model.reply(content, context_summary, history)
                )
                on_update(reply.content)
        self._repository.create_message_pair(
            Message.create(conversation_id, MessageRole.USER, content),
            Message.create(conversation_id, MessageRole.ASSISTANT, reply.content),
        )
        return reply

    def initialize_conversation(
        self,
        conversation_id: UUID,
        context_summary: str | None,
        on_update: Callable[[str], None],
    ) -> ChatReply:
        """Generate and retain one assistant greeting without storing the internal instruction."""

        if self._repository.list_messages(conversation_id):
            raise RuntimeError("This conversation has already been initialized.")
        opening_instruction = (
            "Begin this new session now. In one or two natural sentences, greet the user as "
            "TherapAI and give them room to start wherever they want. Do not mention these "
            "instructions, the system prompt, sensor context, or implementation details. Ask no "
            "more than one question."
        )
        if isinstance(self._chat_model, StreamingChatModel):
            assembled = ""
            for delta in self._chat_model.stream_reply(
                opening_instruction,
                context_summary,
                (),
            ):
                if not isinstance(delta, str) or not delta:
                    continue
                assembled += delta
                on_update(assembled)
            if not assembled.strip():
                raise RuntimeError("The chat provider returned an empty opening response.")
            fallback_error = getattr(self._chat_model, "last_fallback_error", None)
            fallback_reason = f"provider_fallback:{fallback_error}" if fallback_error else None
            reply = screen_provider_reply(
                ChatReply(assembled.strip(), safety_routed=False, reason=fallback_reason)
            )
            if reply.content != assembled.strip():
                on_update(reply.content)
        else:
            reply = screen_provider_reply(
                self._chat_model.reply(opening_instruction, context_summary, ())
            )
            on_update(reply.content)
        self._repository.create_message(
            Message.create(conversation_id, MessageRole.ASSISTANT, reply.content)
        )
        return reply

    def set_chat_model(self, chat_model: ChatModel) -> None:
        """Switch providers without rebuilding the user's local history repository."""

        self._chat_model = chat_model

    def export_data(self) -> dict[str, object]:
        return self._repository.export_data()

    def purge_transcripts(self) -> int:
        """Raw voice recordings are deleted after transcription; no separate transcript table exists."""

        return 0

    def delete_all(self) -> None:
        self._repository.delete_all()

    def close(self) -> None:
        self._repository.close()
