"""Long-term memory: what is kept, what is found again, and what must never be sent."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import pytest

from therapai.application import memory as memory_module
from therapai.application.memory import Memory
from therapai.application.service import TherapAIService
from therapai.domain.companion import name_instruction
from therapai.domain.models import ChatReply, MemoryNote, Message, MessageRole
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import DeterministicWellbeingResponder
from therapai.providers.notes import MOST_CHANGES, NoteChange, NoteTaker, _changes
from therapai.security.encryption import TextCipher

TOPICS = (("sister", "tanvi", "wedding"), ("run", "knee", "10k"), ("priya", "launch", "manager"))


class Topics:
    """Texts are alike when they share a topic word. Stands in for the local model."""

    def __init__(self) -> None:
        self.ready = False

    def load(self) -> None:
        self.ready = True

    def read(self, texts: Sequence[str]) -> Any:
        rows = np.zeros((len(texts), len(TOPICS) + 1), dtype="float32")
        for row, text in zip(rows, texts, strict=True):
            found = [any(word in text.casefold() for word in topic) for topic in TOPICS]
            row[:-1] = found
            row[-1] = not any(found)
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)


class Cloud:
    """A chat service that records what it was sent."""

    def __init__(self) -> None:
        self.context = ""
        self.history: list[tuple[str, str]] = []
        self.asked = 0

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: Sequence[tuple[str, str]] = (),
    ) -> ChatReply:
        self.asked += 1
        self.context = context_summary or ""
        self.history = list(conversation_history)
        return ChatReply("I hear you.", safety_routed=False)


class Taker:
    def __init__(self, *changes: NoteChange) -> None:
        self.changes = list(changes)
        self.read: list[str] = []
        self.broken = False

    def take(self, messages: Sequence[Message], notes: Sequence[MemoryNote]) -> list[NoteChange]:
        if self.broken:
            raise RuntimeError("No chat service could take notes.")
        self.read += [message.content for message in messages]
        return self.changes


class Setup:
    cipher = TextCipher.for_testing()

    def __init__(self, path: Path, *changes: NoteChange) -> None:
        self.repository = SQLiteRepository(path, self.cipher)
        self.taker = Taker(*changes)
        self.memory = Memory(self.repository, Topics(), self.taker)
        self.cloud = Cloud()
        self.service = TherapAIService(self.repository, self.cloud, self.memory)
        self.chat = self.service.create_conversation().id

    def say(self, *messages: str) -> None:
        for message in messages:
            self.service.send_message(self.chat, message)

    def new_chat(self) -> None:
        self.chat = self.service.create_conversation().id


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path / "history.sqlite3")


def test_words_from_an_earlier_chat_come_back_when_they_fit(setup: Setup) -> None:
    setup.say("My sister Tanvi is getting married soon", "I want to run 10K by the spring")
    setup.memory.index()
    setup.new_chat()
    setup.say("I still need shoes for the wedding")
    assert "Tanvi is getting married" in setup.cloud.context
    assert "10K" not in setup.cloud.context


def test_the_recent_part_of_the_open_chat_is_not_sent_twice(setup: Setup) -> None:
    setup.say("My sister Tanvi is getting married soon")
    setup.memory.index()
    setup.say("I still need shoes for the wedding")
    assert "getting married" not in setup.cloud.context
    assert ("user", "My sister Tanvi is getting married soon") in setup.cloud.history


def test_notes_come_back_when_they_fit(tmp_path: Path) -> None:
    setup = Setup(
        tmp_path / "history.sqlite3",
        NoteChange(None, "person", "Has a sister, Tanvi."),
        NoteChange(None, "goal", "Wants to run 10K by spring."),
    )
    setup.say("I talked about many things today")
    setup.memory.index()
    assert setup.memory.learn()
    setup.new_chat()
    setup.say("Now I must write a speech for the wedding")
    assert "Has a sister, Tanvi." in setup.cloud.context
    assert "10K" not in setup.cloud.context


def test_someone_who_only_says_hello_is_still_remembered(tmp_path: Path) -> None:
    setup = Setup(tmp_path / "history.sqlite3", NoteChange(None, "goal", "Wants to run 10K."))
    setup.say("I talked about many things today")
    setup.memory.index()
    setup.memory.learn()
    setup.new_chat()
    setup.say("Hey.")
    assert "Wants to run 10K." in setup.cloud.context
    setup.say("okay then")
    assert "Wants to run 10K." not in setup.cloud.context, "only at the start of a sitting"


def test_offline_words_never_reach_a_chat_service(setup: Setup) -> None:
    setup.service.set_chat_model(DeterministicWellbeingResponder())
    setup.say("My sister Tanvi hid something from our parents")
    setup.service.set_chat_model(setup.cloud)
    setup.memory.index()
    setup.memory.learn()
    setup.say("What should I say at the wedding then")
    assert "hid something" not in setup.cloud.context
    assert setup.cloud.history == []
    assert setup.taker.read == []


def test_a_crisis_exchange_is_neither_noted_nor_searched(setup: Setup) -> None:
    crisis = "My sister does not know that I want to kill myself"
    setup.say(crisis, "I went to the wedding with my sister")
    setup.memory.index()
    setup.memory.learn()
    assert setup.taker.read == ["I went to the wedding with my sister", "I hear you."]
    setup.new_chat()
    setup.say("My sister called me again today")
    assert "kill" not in setup.cloud.context
    assert "went to the wedding" in setup.cloud.context


@pytest.mark.parametrize("text", ["Wants to kill myself.", "I diagnose you with depression."])
def test_unsafe_notes_are_dropped(tmp_path: Path, text: str) -> None:
    setup = Setup(tmp_path / "history.sqlite3", NoteChange(None, "about", text))
    setup.say("I talked about many things today")
    assert not setup.memory.learn()
    assert setup.memory.notes() == []


def test_the_open_chat_is_noted_every_few_messages(setup: Setup) -> None:
    setup.say(*[f"This is message number {number}" for number in range(5)])
    setup.memory.learn(setup.chat)
    assert setup.taker.read == []
    setup.say("This is message number 5")
    setup.memory.learn(setup.chat)
    assert len(setup.taker.read) == 12
    setup.memory.learn()
    assert len(setup.taker.read) == 12, "messages are read once"


def test_failed_note_taking_waits_and_loses_nothing(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_000.0
    monkeypatch.setattr(memory_module, "monotonic", lambda: now)
    setup.say("I talked about many things today")
    setup.taker.broken = True
    setup.memory.learn()
    setup.taker.broken = False
    setup.memory.learn()
    assert setup.taker.read == [], "it does not try again at once"
    now += memory_module.WAIT_AFTER_FAILURE_SECONDS
    setup.memory.learn()
    assert "I talked about many things today" in setup.taker.read


def test_nothing_said_while_memory_was_off_is_noted_later(setup: Setup) -> None:
    setup.memory.set_enabled(False)
    setup.say("My sister Tanvi is getting married soon")
    setup.memory.index()
    setup.memory.learn()
    assert setup.cloud.context == name_instruction("Clara")
    setup.memory.set_enabled(True)
    setup.memory.learn()
    assert setup.taker.read == []


def test_a_model_updates_its_own_notes_but_not_corrected_ones(tmp_path: Path) -> None:
    setup = Setup(tmp_path / "history.sqlite3", NoteChange(None, "goal", "Wants to run 5K."))
    setup.say("I talked about many things today")
    setup.memory.learn()
    setup.taker.changes = [NoteChange(0, "goal", "Wants to run 10K.")]
    setup.say("I talked about more things today")
    assert setup.memory.learn()
    [note] = setup.memory.notes()
    assert note.text == "Wants to run 10K."

    setup.memory.correct_note(note.id, "Wants to walk 10K.")
    setup.taker.changes = [NoteChange(0, "goal", "Wants to run 21K.")]
    setup.say("I talked about other things today")
    assert not setup.memory.learn()
    [note] = setup.memory.notes()
    assert (note.text, note.corrected) == ("Wants to walk 10K.", True)


def test_deleting_a_chat_removes_its_words_and_notes(tmp_path: Path) -> None:
    setup = Setup(tmp_path / "history.sqlite3", NoteChange(None, "person", "Has a sister."))
    setup.say("My sister Tanvi is getting married soon")
    setup.memory.index()
    setup.memory.learn()
    first = setup.chat
    setup.new_chat()
    setup.say("I still need shoes for the wedding")
    assert "Tanvi" in setup.cloud.context

    setup.service.delete_conversation(first)
    setup.say("The wedding is getting close now")
    assert "Tanvi" not in setup.cloud.context
    assert setup.memory.notes() == []
    rows = setup.repository._connection.execute("SELECT COUNT(*) FROM message_memory").fetchone()
    assert rows[0] == 0


def test_a_note_from_a_deleted_chat_is_not_saved(setup: Setup) -> None:
    """Notes can still be on their way when the chat they are about is deleted."""

    class DeletesFirst(Taker):
        def take(self, messages: Any, notes: Any) -> list[NoteChange]:
            setup.service.delete_all()
            return [NoteChange(None, "person", "Has a sister, Tanvi.")]

    setup.say("My sister Tanvi is getting married soon")
    setup.memory.note_taker = DeletesFirst()
    assert not setup.memory.learn()
    assert setup.memory.notes() == []


def test_memory_is_encrypted_exported_and_deleted(tmp_path: Path) -> None:
    setup = Setup(tmp_path / "history.sqlite3", NoteChange(None, "person", "Has a sister."))
    setup.say("My sister Tanvi is getting married soon")
    setup.memory.index()
    setup.memory.learn()
    plain = setup.repository.message_vectors()[0][1]
    stored = b"".join(file.read_bytes() for file in tmp_path.glob("history.sqlite3*"))
    assert b"Has a sister" not in stored
    assert plain not in stored
    exported = setup.service.export_data()["memory_notes"]
    assert isinstance(exported, list)
    assert exported[0]["text"] == "Has a sister."
    setup.service.delete_all()
    assert setup.memory.notes() == []
    assert setup.repository.message_vectors() == []


def test_chats_from_before_this_feature_are_searched_but_not_sent_for_notes(tmp_path: Path) -> None:
    before = Setup(tmp_path / "history.sqlite3")
    before.say("My sister Tanvi is getting married soon")
    before.repository._connection.executescript("DROP TABLE message_memory; DROP TABLE memory_notes;")
    before.service.close()

    after = Setup(tmp_path / "history.sqlite3")
    after.memory.index()
    after.memory.learn()
    assert after.taker.read == []
    after.say("I still need shoes for the wedding")
    assert "Tanvi" in after.cloud.context


def test_a_search_that_breaks_does_not_stop_the_reply(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise OSError

    monkeypatch.setattr(setup.memory, "recall", broken)
    setup.say("I talked about many things today")
    assert setup.cloud.asked == 1


def test_only_well_formed_notes_are_read() -> None:
    answer = """```json
    {"notes": [
      {"number": null, "kind": "goal", "text": "Wants to run."},
      {"number": 1, "kind": "person", "text": "Has a sister."},
      {"number": 2, "kind": "person", "text": "Out of range."},
      {"number": true, "kind": "person", "text": "Not a number."},
      {"number": null, "kind": "illness", "text": "Unknown kind."},
      {"number": null, "kind": "goal", "text": " "},
      "text"
    ]}
    ```"""
    assert _changes(answer, existing=1) == [
        NoteChange(None, "goal", "Wants to run."),
        NoteChange(0, "person", "Has a sister."),
    ]
    assert _changes('{"notes": []}', 0) == []
    many = '{"notes": [' + ",".join(['{"kind": "goal", "text": "Run."}'] * 40) + "]}"
    assert len(_changes(many, 0)) == MOST_CHANGES
    for wrong in ("Sorry, I cannot.", "[]", '{"other": 1}'):
        with pytest.raises(RuntimeError):
            _changes(wrong, 0)


def test_the_next_service_takes_notes_when_the_first_cannot() -> None:
    class Service:
        def __init__(self, answer: str | None) -> None:
            self.answer = answer
            self.text = ""

        def ask(self, _instructions: str, text: str) -> str:
            self.text = text
            if self.answer is None:
                raise RuntimeError("Too busy.")
            return self.answer

    working = Service('{"notes": [{"number": null, "kind": "goal", "text": "Wants to run."}]}')
    said = Message(uuid4(), uuid4(), datetime(2026, 12, 31, 12, tzinfo=UTC), MessageRole.USER, "Hi")
    note = MemoryNote(uuid4(), uuid4(), said.created_at, "person", "Has a sister.", True)
    taker = NoteTaker([Service(None), working])  # type: ignore[list-item]
    assert taker.take([said], [note]) == [NoteChange(None, "goal", "Wants to run.")]
    assert "1. [person] Has a sister. (fixed)" in working.text
    assert "[Thu 31 Dec 2026] User: Hi" in working.text


def test_a_linked_note_comes_along(tmp_path: Path) -> None:
    """The fear from last time matters when the same kind of event comes up."""

    setup = Setup(tmp_path / "history.sqlite3")
    rows = {"ask": (1.0, 0.0), "event": (0.6, 0.8), "fear": (0.1, 0.995), "other": (-0.8, 0.6)}

    class Fixed(Topics):
        def read(self, texts: Sequence[str]) -> Any:
            return np.array([rows[text.split()[0]] for text in texts], dtype="float32")

    setup.memory = Memory(setup.repository, Fixed(), setup.taker)
    for text in ("event", "fear", "other"):
        setup.repository.add_note(MemoryNote.create(setup.chat, "worry", text))
    setup.memory.index()
    remembered = setup.memory.recall("ask about tomorrow please") or ""
    assert "event" in remembered
    assert "fear" in remembered
    assert "other" not in remembered


@pytest.mark.parametrize(
    "question", ["What do you remember about me?", "Tell me everything you know about me"]
)
def test_asking_what_is_remembered_shows_the_notes(setup: Setup, question: str) -> None:
    for text in ("Has a sister, Tanvi.", "Wants to run 10K."):
        setup.repository.add_note(MemoryNote.create(setup.chat, "about", text))
    setup.memory.index()
    setup.say(question)
    assert "Tanvi" in setup.cloud.context
    assert "10K" in setup.cloud.context


@pytest.mark.parametrize(
    ("message", "asks"),
    [
        ("Please forget what I said about my sister", True),
        ("Don\u2019t remember this please", True),
        ("Can you delete everything about me", True),
        ("I can't remember where I put my keys", False),
        ("My sister is getting married", False),
    ],
)
def test_the_model_is_told_it_cannot_forget(setup: Setup, message: str, asks: bool) -> None:
    setup.say(message)
    assert (memory_module.CANNOT_FORGET in setup.cloud.context) is asks
