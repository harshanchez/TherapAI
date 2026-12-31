"""Long-term memory: short notes about the person, and a search over their past messages.

Everything is stored encrypted, and the search runs on this PC. Only the few notes and quotes that
fit the current message are handed to the chat model.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Sequence
from dataclasses import replace
from itertools import groupby
from threading import RLock
from time import monotonic
from typing import Any, Protocol
from uuid import UUID

from therapai.domain.models import ChatReply, MemoryNote, Message, MessageRole, utc_now
from therapai.domain.safety import assess_message, screen_provider_reply
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.notes import NoteChange

logger = logging.getLogger(__name__)

# How alike two texts must be, from -1 to 1. On 30 invented messages these kept 25 right notes and
# 24 right quotes. Of 14 lines of small talk, 1 found a note and 7 found a quote.
NOTE_LIKENESS = 0.25
MOMENT_LIKENESS = 0.28
# A note this close to the best match belongs to it, such as an old fear and the next event like it.
LINKED_NOTES = 0.5
MOST_NOTES = 5
MOST_MOMENTS = 3
LONGEST_QUOTE = 300
NOTES_WHEN_ASKED = 12
# Shorter messages, such as "yes, him again", say nothing on their own.
FEWEST_WORDS = 4

NOTES_AFTER_MESSAGES = 6
MESSAGES_PER_REQUEST = 40
NOTES_PER_REQUEST = 40
WAIT_AFTER_FAILURE_SECONDS = 600

_ASKS_WHAT_IS_KNOWN = re.compile(
    r"\b(?:what|anything|everything|how much)\b.*\b(?:remember|know|recall)\b.*\b(?:me|i|my)\b"
    r"|\bdo you (?:still )?remember me\b"
)
_ASKS_TO_FORGET = re.compile(
    r"\b(?:forget|erase|delete|(?:do not|don't|stop) remember(?:ing)?)\b.*"
    r"\b(?:i (?:said|told|mentioned)|about|that|this|everything|it|me)\b"
)
CANNOT_FORGET = (
    "If the user is asking you to forget or delete something: you cannot do that, so do not say or "
    "imply that it is forgotten, deleted or wiped. Say that you will not bring it up, and that they "
    "can delete it for good in Settings, under Memory."
)


class Meaning(Protocol):
    """Turns texts into rows of numbers that are close together when the meaning is alike."""

    @property
    def ready(self) -> bool: ...

    def load(self) -> None: ...

    def read(self, texts: Sequence[str]) -> Any: ...


class Notes(Protocol):
    def take(self, messages: Sequence[Message], notes: Sequence[MemoryNote]) -> list[NoteChange]: ...


def _pack(vector: Any) -> bytes:
    return vector.astype("float16").tobytes()


def _rows(vectors: Sequence[bytes]) -> Any:
    import numpy as np

    packed = np.frombuffer(b"".join(vectors), dtype="float16")
    return packed.reshape(len(vectors), -1).astype("float32")


def _worth_keeping(text: str) -> bool:
    reply = ChatReply(text, safety_routed=False)
    return assess_message(text) is None and screen_provider_reply(reply) == reply


class Memory:
    def __init__(
        self,
        repository: SQLiteRepository,
        meaning: Meaning | None = None,
        note_taker: Notes | None = None,
    ) -> None:
        self._repository = repository
        self._meaning = meaning
        self.note_taker = note_taker
        self._enabled = True
        self._lock = RLock()
        self._moments: list[tuple[UUID, bytes]] | None = None
        self._no_notes_before = 0.0

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        """Turn memory on or off. No notes are ever taken from what was said while it was off."""

        if enabled and not self._enabled:
            self._repository.mark_noted()
        self._enabled = enabled

    @property
    def _can_search(self) -> bool:
        return self._meaning is not None and self._meaning.ready

    def _vector(self, text: str) -> Any | None:
        return self._meaning.read([text])[0] if self._meaning and self._meaning.ready else None

    # Making things findable. Runs in the background and sends nothing.

    def index(self) -> None:
        """Load the search model and add everything that cannot be searched yet."""

        if not self._enabled or self._meaning is None:
            return
        self._meaning.load()
        waiting = self._repository.messages_to_index()
        for start in range(0, len(waiting), 64):
            self._index_messages(waiting[start : start + 64])
        for note, vector in self._repository.list_notes():
            if vector is None:
                self._repository.change_note(note, _pack(self._vector(note.text)))

    def _index_messages(self, messages: list[Message]) -> None:
        assert self._meaning is not None
        useful = [
            message
            for message in messages
            if len(message.content.split()) >= FEWEST_WORDS and assess_message(message.content) is None
        ]
        vectors = dict.fromkeys((message.id for message in messages), b"")
        if useful:
            rows = self._meaning.read([message.content for message in useful])
            vectors |= {message.id: _pack(row) for message, row in zip(useful, rows, strict=True)}
        with self._lock:
            self._repository.save_message_vectors(vectors)
            if self._moments is not None:
                self._moments += [(item, vector) for item, vector in vectors.items() if vector]

    # Remembering, just before a reply.

    def recall(
        self, message: str, before: str = "", known: Collection[UUID] = (), opening: bool = False
    ) -> str | None:
        """Describe what fits this message, leaving out messages the model already receives."""

        if not self._enabled:
            return None
        said = message.casefold().replace("\u2019", "'")
        if _ASKS_TO_FORGET.search(said):
            return CANNOT_FORGET
        short = len(message.split()) < FEWEST_WORDS
        question = self._vector(f"{before[-LONGEST_QUOTE:]} {message}" if short else message)
        if _ASKS_WHAT_IS_KNOWN.search(said):
            notes = self.notes()[:NOTES_WHEN_ASKED]
        else:
            notes = self._matching_notes(question)
        if not notes and (opening or question is None):
            # Someone who only says hello after a break should still feel remembered.
            notes = self.notes()[:3]
        quotes = [] if question is None or short else self._matching_moments(question, known)
        parts: list[str] = []
        if notes:
            parts.append("Notes about the user from earlier conversations:")
            parts += [f"- {note.text} (noted {note.updated_at.astimezone():%d %b %Y})" for note in notes]
        if quotes:
            parts.append("Things the user said in earlier conversations:")
            parts += [
                f'- {quote.created_at.astimezone():%d %b %Y}: "{quote.content[:LONGEST_QUOTE]}"'
                for quote in quotes
            ]
        return "\n".join(parts) or None

    def _matching_notes(self, question: Any | None) -> list[MemoryNote]:
        notes = [(note, vector) for note, vector in self._repository.list_notes() if vector]
        if question is None or not notes:
            return []
        rows = _rows([vector for _note, vector in notes])
        likeness = rows @ question
        chosen = [at for at in likeness.argsort()[::-1] if likeness[at] >= NOTE_LIKENESS]
        if chosen:
            linked = rows @ rows[chosen[0]]
            chosen += [
                at for at in linked.argsort()[::-1] if linked[at] >= LINKED_NOTES and at not in chosen
            ]
        return [notes[at][0] for at in chosen[:MOST_NOTES]]

    def _matching_moments(self, question: Any, known: Collection[UUID]) -> list[Message]:
        with self._lock:
            if self._moments is None:
                self._moments = self._repository.message_vectors()
            moments = list(self._moments)
        if not moments:
            return []
        likeness = _rows([vector for _id, vector in moments]) @ question
        found: dict[str, Message] = {}
        for at in likeness.argsort()[::-1]:
            if likeness[at] < MOMENT_LIKENESS or len(found) == MOST_MOMENTS:
                break
            if moments[at][0] in known:
                continue
            message = self._repository.get_message(moments[at][0])
            if message is not None:
                found.setdefault(message.content.casefold(), message)
        return sorted(found.values(), key=lambda message: message.created_at)

    # Taking notes. This sends part of a chat to the chat service.

    def learn(self, current: UUID | None = None) -> bool:
        """Take notes from finished chats, and from the current one every few messages."""

        if not self._enabled or self.note_taker is None or monotonic() < self._no_notes_before:
            return False
        changed = False
        waiting = sorted(self._repository.messages_to_note(), key=lambda item: str(item.conversation_id))
        for conversation_id, group in groupby(waiting, key=lambda item: item.conversation_id):
            messages = list(group)
            if conversation_id == current and len(messages) < NOTES_AFTER_MESSAGES:
                continue
            for start in range(0, len(messages), MESSAGES_PER_REQUEST):
                try:
                    changed |= self._take_notes(messages[start : start + MESSAGES_PER_REQUEST])
                except Exception as exc:
                    # The messages stay waiting, so nothing is lost.
                    logger.warning("Memory notes could not be taken: %s", type(exc).__name__)
                    self._no_notes_before = monotonic() + WAIT_AFTER_FAILURE_SECONDS
                    return changed
        return changed

    def _take_notes(self, said: list[Message]) -> bool:
        assert self.note_taker is not None
        transcript = self._transcript(said)
        changed = False
        if transcript:
            notes = self._notes_near(" ".join(message.content for message in said)[-2_000:])
            changes = self.note_taker.take(transcript, notes)
            if not self._enabled:
                return False
            for change in changes:
                changed |= self._apply(change, notes, said[-1].conversation_id)
        self._repository.mark_noted(said)
        return changed

    def _transcript(self, said: list[Message]) -> list[Message]:
        """The person's messages with the replies around them, without any crisis exchange."""

        chosen = {message.id for message in said}
        messages = self._repository.list_messages(said[0].conversation_id, without_offline=True)
        lines: list[Message] = []
        in_crisis = False
        for at, message in enumerate(messages):
            if message.role is MessageRole.USER:
                in_crisis = assess_message(message.content) is not None
                near = message.id in chosen
            else:
                near = any(item.id in chosen for item in messages[max(0, at - 1) : at + 2])
            if near and not in_crisis:
                lines.append(message)
        return lines if any(line.role is MessageRole.USER for line in lines) else []

    def _notes_near(self, text: str) -> list[MemoryNote]:
        """The notes this chat may repeat or change. All of them while there are only a few."""

        notes = self._repository.list_notes()
        question = self._vector(text) if len(notes) > NOTES_PER_REQUEST else None
        if question is not None and all(vector for _note, vector in notes):
            order = (_rows([vector or b"" for _note, vector in notes]) @ question).argsort()[::-1]
            notes = [notes[at] for at in order]
        return [note for note, _vector in notes[:NOTES_PER_REQUEST]]

    def _apply(self, change: NoteChange, notes: list[MemoryNote], conversation_id: UUID) -> bool:
        note = MemoryNote.create(conversation_id, change.kind, change.text)
        if not _worth_keeping(note.text):
            return False
        vector = self._vector(note.text)
        packed = None if vector is None else _pack(vector)
        if change.position is not None:
            old = notes[change.position]
            if old.corrected or old.text == note.text:
                return False
            return self._repository.change_note(replace(note, id=old.id), packed)
        if any(old.text.casefold() == note.text.casefold() for old, _ in self._repository.list_notes()):
            return False
        self._repository.add_note(note, packed)
        return True

    # What the person sees and controls.

    def notes(self) -> list[MemoryNote]:
        return [note for note, _vector in self._repository.list_notes()]

    def correct_note(self, note_id: UUID, text: str) -> None:
        for note, _vector in self._repository.list_notes():
            if note.id == note_id:
                changed = replace(
                    note, text=MemoryNote.clean(text), corrected=True, updated_at=utc_now()
                )
                vector = self._vector(changed.text)
                self._repository.change_note(changed, None if vector is None else _pack(vector))

    def delete_note(self, note_id: UUID) -> None:
        self._repository.delete_note(note_id)

    def delete_notes(self) -> None:
        self._repository.delete_notes()

    def forget_moments(self) -> None:
        """Drop the loaded search entries after messages were deleted."""

        with self._lock:
            self._moments = None
