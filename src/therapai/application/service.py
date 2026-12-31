"""Use cases coordinating safety, chat, and encrypted local history."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from therapai.application.memory import Memory
from therapai.domain.companion import DEFAULT_NAME, name_instruction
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
from therapai.providers.chat import (
    HISTORY_MESSAGES,
    ChatHistory,
    ChatModel,
    StreamingChatModel,
    stays_on_this_pc,
)

logger = logging.getLogger(__name__)

# Shorter breaks are part of one sitting and are not worth mentioning to the model.
NOTICEABLE_BREAK = timedelta(hours=1)
MESSAGES_SHOWN_AT_START = 200


def _time_since(last: datetime) -> str | None:
    """Tell the model about a break, so it does not treat an old message as just said."""

    passed = datetime.now().astimezone() - last
    if passed < NOTICEABLE_BREAK:
        return None
    hours = int(passed.total_seconds() // 3600)
    amount, unit = (hours // 24, "day") if hours >= 24 else (hours, "hour")
    return (
        f"The user's previous message in this conversation was {amount} {unit}"
        f"{'' if amount == 1 else 's'} ago. This is a new sitting of the same conversation."
    )


def _from_the_person(messages: list[Message]) -> list[Message]:
    """Start at the person's first message; earlier versions stored a built-in greeting first."""

    first = next((at for at, item in enumerate(messages) if item.role is MessageRole.USER), None)
    return [] if first is None else messages[first:]


class TherapAIService:
    def __init__(
        self, repository: SQLiteRepository, chat_model: ChatModel, memory: Memory | None = None
    ) -> None:
        self._repository = repository
        self._chat_model = chat_model
        self.memory = memory or Memory(repository)
        self.companion_name = DEFAULT_NAME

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
        model = self._chat_model
        reply = assess_message(content)
        if reply is None:
            context, history = self._background(model, conversation_id, content, context_summary)
            reply = screen_provider_reply(model.reply(content, context, history))
        self._save_turn(model, conversation_id, content, reply)
        return reply

    def send_message_stream(
        self,
        conversation_id: UUID,
        content: str,
        context_summary: str | None,
        on_update: Callable[[str], None],
    ) -> ChatReply:
        """Show and retain only the screened reply; unscreened provider text never reaches the UI."""

        model = self._chat_model
        reply = assess_message(content)
        if reply is None:
            context, history = self._background(model, conversation_id, content, context_summary)
            reply = self._screened_provider_reply(model, content, context, history)
        on_update(reply.content)
        self._save_turn(model, conversation_id, content, reply)
        return reply

    def _save_turn(
        self, model: ChatModel, conversation_id: UUID, content: str, reply: ChatReply
    ) -> None:
        self._repository.create_message_pair(
            Message.create(conversation_id, MessageRole.USER, content),
            Message.create(conversation_id, MessageRole.ASSISTANT, reply.content),
            offline=stays_on_this_pc(model),
        )

    def delete_conversation(self, conversation_id: UUID) -> None:
        """Delete one chat with the notes that were taken from it."""

        self._repository.delete_conversation(conversation_id)
        self.memory.forget_moments()

    def last_conversation(self) -> tuple[UUID, list[Message]] | None:
        """Return the newest conversation in which the person said something."""

        for conversation in self._repository.list_conversations():
            messages = _from_the_person(
                self._repository.list_messages(conversation.id, MESSAGES_SHOWN_AT_START)
            )
            if messages:
                return conversation.id, messages
        return None

    def _background(
        self, model: ChatModel, conversation_id: UUID, content: str, context_summary: str | None
    ) -> tuple[str, ChatHistory]:
        """Collect what the model needs to carry on from where the conversation stopped.

        What was said in offline chat stays out of anything a cloud service receives.
        """

        messages = _from_the_person(
            self._repository.list_messages(
                conversation_id, HISTORY_MESSAGES, without_offline=not stays_on_this_pc(model)
            )
        )
        pause = _time_since(messages[-1].created_at) if messages else None
        try:
            remembered = self.memory.recall(
                content,
                before=messages[-1].content if messages else "",
                known={message.id for message in messages},
                opening=not messages or pause is not None,
            )
        except Exception:
            logger.warning("Memory could not be searched.")
            remembered = None
        parts = (name_instruction(self.companion_name), context_summary, pause, remembered)
        return "\n".join(part for part in parts if part), [(message.role.value, message.content) for message in messages]

    def _screened_provider_reply(
        self,
        model: ChatModel,
        content: str,
        context_summary: str | None,
        history: ChatHistory,
    ) -> ChatReply:
        """Hold the complete provider reply until the mandatory output screen has run."""

        if not isinstance(model, StreamingChatModel):
            return screen_provider_reply(model.reply(content, context_summary, history))
        assembled = "".join(
            delta
            for delta in model.stream_reply(content, context_summary, history)
            if isinstance(delta, str)
        ).strip()
        if not assembled:
            raise RuntimeError("The chat provider returned an empty response.")
        fallback = getattr(model, "last_fallback", None)
        return screen_provider_reply(
            ChatReply(
                assembled,
                safety_routed=False,
                reason=fallback.reason if fallback else None,
            )
        )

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
        self.memory.forget_moments()

    def close(self) -> None:
        self._repository.close()
