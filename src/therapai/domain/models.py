"""Domain models kept independent of FastAPI, Qt, and persistence libraries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4


def utc_now() -> datetime:
    return datetime.now(UTC)


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


@dataclass(frozen=True, slots=True)
class CheckIn:
    id: UUID
    created_at: datetime
    mood: int
    energy: int
    stress: int
    note: str | None = None

    @classmethod
    def create(cls, mood: int, energy: int, stress: int, note: str | None = None) -> CheckIn:
        values = {"mood": mood, "energy": energy, "stress": stress}
        for name, value in values.items():
            if not 1 <= value <= 5:
                msg = f"{name} must be an integer from 1 to 5."
                raise ValueError(msg)
        normalized_note = note.strip() if note and note.strip() else None
        return cls(uuid4(), utc_now(), mood, energy, stress, normalized_note)


@dataclass(frozen=True, slots=True)
class Conversation:
    id: UUID
    created_at: datetime
    title: str

    @classmethod
    def create(cls, title: str = "New conversation") -> Conversation:
        return cls(uuid4(), utc_now(), title.strip() or "New conversation")


@dataclass(frozen=True, slots=True)
class Message:
    id: UUID
    conversation_id: UUID
    created_at: datetime
    role: MessageRole
    content: str

    @classmethod
    def create(cls, conversation_id: UUID, role: MessageRole, content: str) -> Message:
        normalized = content.strip()
        if not normalized:
            raise ValueError("Message content cannot be empty.")
        return cls(uuid4(), conversation_id, utc_now(), role, normalized)


@dataclass(frozen=True, slots=True)
class ExpressionObservation:
    id: UUID
    created_at: datetime
    label: str
    confidence: float
    scores: dict[str, float]
    model_version: str

    @classmethod
    def create(
        cls,
        label: str,
        confidence: float,
        scores: dict[str, float],
        model_version: str,
    ) -> ExpressionObservation:
        normalized_label = label.strip()
        if not normalized_label:
            raise ValueError("Expression label cannot be empty.")
        if not 0 <= confidence <= 1:
            raise ValueError("Expression confidence must be between 0 and 1.")
        normalized_scores = {str(name): float(value) for name, value in scores.items()}
        if any(value < 0 or value > 1 for value in normalized_scores.values()):
            raise ValueError("Expression scores must be between 0 and 1.")
        return cls(
            uuid4(),
            utc_now(),
            normalized_label,
            float(confidence),
            normalized_scores,
            model_version.strip() or "unknown",
        )


VISIBLE_EXPRESSION_LABELS = frozenset(
    {
        "anger",
        "contempt",
        "disgust",
        "fear",
        "happiness",
        "neutral",
        "sadness",
        "surprise",
    }
)


@dataclass(frozen=True, slots=True)
class ExpressionCorrection:
    id: UUID
    observation_id: UUID
    created_at: datetime
    predicted_label: str
    source_label: str
    corrected_label: str | None
    model_version: str

    @property
    def dismissed(self) -> bool:
        return self.corrected_label is None

    @classmethod
    def create(
        cls,
        observation_id: UUID,
        predicted_label: str,
        source_label: str,
        corrected_label: str | None,
        model_version: str,
    ) -> ExpressionCorrection:
        predicted = predicted_label.strip().casefold()
        source = source_label.strip().casefold()
        corrected = corrected_label.strip().casefold() if corrected_label else None
        if not predicted or not source:
            raise ValueError("Predicted and source expression labels are required.")
        if corrected is not None and corrected not in VISIBLE_EXPRESSION_LABELS:
            raise ValueError("Corrected expression label is not supported.")
        return cls(
            uuid4(),
            observation_id,
            utc_now(),
            predicted,
            source,
            corrected,
            model_version.strip() or "unknown",
        )


@dataclass(frozen=True, slots=True)
class ChatReply:
    content: str
    safety_routed: bool
    reason: str | None = None


# What a memory note can be about, with the words shown to the person.
NOTE_KINDS = {
    "person": "Person",
    "worry": "Worry",
    "goal": "Goal",
    "plan": "Plan",
    "helps": "What helps",
    "about": "About you",
}
LONGEST_NOTE = 240


@dataclass(frozen=True, slots=True)
class MemoryNote:
    """One thing the person told TherapAI, kept between conversations."""

    id: UUID
    conversation_id: UUID
    updated_at: datetime
    kind: str
    text: str
    # A note the person corrected is never changed by a model afterwards.
    corrected: bool = False

    @classmethod
    def create(cls, conversation_id: UUID, kind: str, text: str) -> MemoryNote:
        known = kind if kind in NOTE_KINDS else "about"
        return cls(uuid4(), conversation_id, utc_now(), known, cls.clean(text))

    @staticmethod
    def clean(text: str) -> str:
        cleaned = " ".join(text.split())[:LONGEST_NOTE]
        if not cleaned:
            raise ValueError("A memory note cannot be empty.")
        return cleaned
