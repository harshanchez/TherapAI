"""Runs long-term memory in the background and shows it to QML, where every part can be deleted."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID

from PySide6.QtCore import Property, QObject, Signal, Slot

from therapai.application.service import TherapAIService
from therapai.domain.models import NOTE_KINDS, MessageRole

logger = logging.getLogger(__name__)

LONGEST_OPENING = 140


class MemoryKeeper(QObject):
    changed = Signal()
    chat_deleted = Signal(str)
    _learned = Signal()

    def __init__(
        self, service: TherapAIService, enabled: bool = True, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._memory = service.memory
        self._memory.set_enabled(enabled)
        self._notes: list[dict[str, Any]] = []
        self._chats: list[dict[str, Any]] = []
        # Its own worker, so taking notes never delays a reply.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="therapai-memory")
        self._learned.connect(self.refresh)

    # What the controller reports.

    def prepare(self) -> None:
        """Get past chats ready to be searched. Nothing is sent."""

        self._executor.submit(self._work, None, False)

    def said(self, conversation_id: UUID | None) -> None:
        """Make the latest message searchable, and take notes when there is enough to note."""

        self._executor.submit(self._work, conversation_id, True)

    def set_enabled(self, enabled: bool) -> None:
        self._memory.set_enabled(enabled)
        if enabled:
            self.prepare()
        self.changed.emit()

    def close(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=True)

    # On the worker.

    def _work(self, conversation_id: UUID | None, take_notes: bool) -> None:
        try:
            self._memory.index()
        except Exception as exc:
            logger.warning("Past chats cannot be searched yet: %s", type(exc).__name__)
        try:
            if take_notes and self._memory.learn(conversation_id):
                self._learned.emit()
        except Exception as exc:
            logger.warning("Memory notes could not be saved: %s", type(exc).__name__)

    # What QML shows.

    @Property(bool, notify=changed)
    def enabled(self) -> bool:
        return self._memory.enabled

    @Property(bool, notify=changed)
    def takes_notes(self) -> bool:
        return self._memory.note_taker is not None

    @Property(list, notify=changed)
    def notes(self) -> list[dict[str, Any]]:
        return self._notes

    @Property(list, notify=changed)
    def chats(self) -> list[dict[str, Any]]:
        return self._chats

    @Slot()
    def refresh(self) -> None:
        """Read the notes and past chats again."""

        self._notes = [
            {
                "id": str(note.id),
                "kind": NOTE_KINDS.get(note.kind, NOTE_KINDS["about"]),
                "text": note.text,
                "when": f"{note.updated_at.astimezone():%d %b %Y}",
                "corrected": note.corrected,
            }
            for note in self._memory.notes()
        ]
        self._chats = []
        for conversation in self._service.list_conversations():
            said = [
                message
                for message in self._service.list_messages(conversation.id)
                if message.role is MessageRole.USER
            ]
            if said:
                opening = " ".join(said[0].content.split())
                self._chats.append(
                    {
                        "id": str(conversation.id),
                        "when": f"{said[-1].created_at.astimezone():%d %b %Y, %H:%M}",
                        "opening": opening[:LONGEST_OPENING]
                        + ("…" if len(opening) > LONGEST_OPENING else ""),
                        "count": "1 message" if len(said) == 1 else f"{len(said)} messages",
                    }
                )
        self.changed.emit()

    @Slot(str, str, result=bool)
    def correct_note(self, note_id: str, text: str) -> bool:
        if not text.strip():
            return False
        self._memory.correct_note(UUID(note_id), text)
        self.refresh()
        return True

    @Slot(str)
    def delete_note(self, note_id: str) -> None:
        self._memory.delete_note(UUID(note_id))
        self.refresh()

    @Slot()
    def delete_notes(self) -> None:
        self._memory.delete_notes()
        self.refresh()

    @Slot(str)
    def delete_chat(self, conversation_id: str) -> None:
        self._service.delete_conversation(UUID(conversation_id))
        self.chat_deleted.emit(conversation_id)
        self.refresh()
