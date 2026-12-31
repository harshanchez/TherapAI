"""Small encrypted SQLite repository for the single-user MVP."""

from __future__ import annotations

import base64
import json
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from threading import RLock
from uuid import UUID, uuid4

from therapai.domain.models import (
    CheckIn,
    Conversation,
    ExpressionCorrection,
    ExpressionObservation,
    MemoryNote,
    Message,
    MessageRole,
)
from therapai.security.encryption import TextCipher


class SQLiteRepository:
    def __init__(self, database_path: Path, cipher: TextCipher) -> None:
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(database_path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._cipher = cipher
        self._lock = RLock()
        self._migrate()

    @property
    def profile_id(self) -> UUID:
        return self._profile_id

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def _column_names(self, table: str) -> set[str]:
        rows = self._connection.execute(f"PRAGMA table_info({table})").fetchall()
        return {str(row["name"]) for row in rows}

    def _migrate(self) -> None:
        self._connection.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS check_ins (
              id TEXT PRIMARY KEY,
              created_at TEXT NOT NULL,
              mood INTEGER NOT NULL CHECK(mood BETWEEN 1 AND 5),
              energy INTEGER NOT NULL CHECK(energy BETWEEN 1 AND 5),
              stress INTEGER NOT NULL CHECK(stress BETWEEN 1 AND 5),
              encrypted_note TEXT
            );
            CREATE TABLE IF NOT EXISTS conversations (
              id TEXT PRIMARY KEY,
              created_at TEXT NOT NULL,
              encrypted_title TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
              id TEXT PRIMARY KEY,
              conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
              created_at TEXT NOT NULL,
              role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
              encrypted_content TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
              ON messages(conversation_id, created_at);
            CREATE TABLE IF NOT EXISTS user_profiles (
              id TEXT PRIMARY KEY,
              created_at TEXT NOT NULL,
              encrypted_display_name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS app_metadata (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL
            );
            """
        )
        profile_row = self._connection.execute(
            "SELECT value FROM app_metadata WHERE key = 'active_profile_id'"
        ).fetchone()
        if profile_row is None:
            profile_id = uuid4()
            self._connection.execute(
                "INSERT INTO user_profiles(id, created_at, encrypted_display_name) VALUES (?, ?, ?)",
                (str(profile_id), datetime.now().astimezone().isoformat(), self._cipher.encrypt("Local profile")),
            )
            self._connection.execute(
                "INSERT INTO app_metadata(key, value) VALUES ('active_profile_id', ?)",
                (str(profile_id),),
            )
        else:
            profile_id = UUID(profile_row["value"])
        self._profile_id = profile_id
        self._migrate_memory()

        for table in ("check_ins", "conversations"):
            if "profile_id" not in self._column_names(table):
                self._connection.execute(f"ALTER TABLE {table} ADD COLUMN profile_id TEXT")
            self._connection.execute(
                f"UPDATE {table} SET profile_id = ? WHERE profile_id IS NULL",
                (str(profile_id),),
            )
        self._connection.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_check_ins_profile_created
              ON check_ins(profile_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_conversations_profile_created
              ON conversations(profile_id, created_at);
            CREATE TABLE IF NOT EXISTS expression_observations (
              id TEXT PRIMARY KEY,
              profile_id TEXT NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
              created_at TEXT NOT NULL,
              encrypted_payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_expression_profile_created
              ON expression_observations(profile_id, created_at);
            CREATE TABLE IF NOT EXISTS expression_corrections (
              id TEXT PRIMARY KEY,
              profile_id TEXT NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
              observation_id TEXT NOT NULL REFERENCES expression_observations(id) ON DELETE CASCADE,
              created_at TEXT NOT NULL,
              encrypted_payload TEXT NOT NULL,
              UNIQUE(profile_id, observation_id)
            );
            CREATE INDEX IF NOT EXISTS idx_expression_correction_profile_created
              ON expression_corrections(profile_id, created_at);
            CREATE TABLE IF NOT EXISTS expression_calibration_preferences (
              profile_id TEXT PRIMARY KEY REFERENCES user_profiles(id) ON DELETE CASCADE,
              encrypted_payload TEXT NOT NULL
            );
            """
        )
        self._connection.commit()

    def _migrate_memory(self) -> None:
        first_time = not self._column_names("message_memory")
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS memory_notes (
              id TEXT PRIMARY KEY,
              conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
              updated_at TEXT NOT NULL,
              encrypted_payload TEXT NOT NULL,
              encrypted_vector TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_memory_notes_conversation
              ON memory_notes(conversation_id);
            CREATE TABLE IF NOT EXISTS message_memory (
              message_id TEXT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
              offline INTEGER NOT NULL DEFAULT 0,
              noted INTEGER NOT NULL DEFAULT 0,
              encrypted_vector TEXT
            );
            """
        )
        if first_time:
            # Chats from before this feature can be searched here, but are not sent for note-taking.
            self.mark_noted()

    def create_check_in(self, check_in: CheckIn) -> CheckIn:
        encrypted_note = self._cipher.encrypt(check_in.note) if check_in.note else None
        with self._lock:
            self._connection.execute(
                """INSERT INTO check_ins(
                  id, created_at, mood, energy, stress, encrypted_note, profile_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(check_in.id),
                    check_in.created_at.isoformat(),
                    check_in.mood,
                    check_in.energy,
                    check_in.stress,
                    encrypted_note,
                    str(self._profile_id),
                ),
            )
            self._connection.commit()
        return check_in

    def list_check_ins(self) -> list[CheckIn]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM check_ins WHERE profile_id = ? ORDER BY created_at DESC",
                (str(self._profile_id),),
            ).fetchall()
        return [
            CheckIn(
                id=UUID(row["id"]),
                created_at=datetime.fromisoformat(row["created_at"]),
                mood=row["mood"],
                energy=row["energy"],
                stress=row["stress"],
                note=self._cipher.decrypt(row["encrypted_note"]) if row["encrypted_note"] else None,
            )
            for row in rows
        ]

    def create_conversation(self, conversation: Conversation) -> Conversation:
        with self._lock:
            self._connection.execute(
                """INSERT INTO conversations(id, created_at, encrypted_title, profile_id)
                VALUES (?, ?, ?, ?)""",
                (
                    str(conversation.id),
                    conversation.created_at.isoformat(),
                    self._cipher.encrypt(conversation.title),
                    str(self._profile_id),
                ),
            )
            self._connection.commit()
        return conversation

    def list_conversations(self) -> list[Conversation]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM conversations WHERE profile_id = ? ORDER BY created_at DESC",
                (str(self._profile_id),),
            ).fetchall()
        return [
            Conversation(
                id=UUID(row["id"]),
                created_at=datetime.fromisoformat(row["created_at"]),
                title=self._cipher.decrypt(row["encrypted_title"]),
            )
            for row in rows
        ]

    def create_message(self, message: Message) -> Message:
        with self._lock:
            self._connection.execute(
                """INSERT INTO messages(id, conversation_id, created_at, role, encrypted_content)
                VALUES (?, ?, ?, ?, ?)""",
                (
                    str(message.id),
                    str(message.conversation_id),
                    message.created_at.isoformat(),
                    message.role.value,
                    self._cipher.encrypt(message.content),
                ),
            )
            self._connection.commit()
        return message

    def create_message_pair(
        self, user_message: Message, assistant_message: Message, offline: bool = False
    ) -> None:
        """Persist one complete turn atomically so provider failures cannot leave orphan messages.

        A turn answered offline is marked, so that it is never sent to a cloud service later.
        """

        if user_message.conversation_id != assistant_message.conversation_id:
            raise ValueError("A chat turn must belong to one conversation.")
        if user_message.role is not MessageRole.USER:
            raise ValueError("The first message in a chat turn must be from the user.")
        if assistant_message.role is not MessageRole.ASSISTANT:
            raise ValueError("The second message in a chat turn must be from the assistant.")
        with self._lock:
            try:
                self._connection.executemany(
                    """INSERT INTO messages(
                      id, conversation_id, created_at, role, encrypted_content
                    ) VALUES (?, ?, ?, ?, ?)""",
                    [
                        (
                            str(message.id),
                            str(message.conversation_id),
                            message.created_at.isoformat(),
                            message.role.value,
                            self._cipher.encrypt(message.content),
                        )
                        for message in (user_message, assistant_message)
                    ],
                )
                if offline:
                    self._connection.executemany(
                        "INSERT INTO message_memory(message_id, offline, noted) VALUES (?, 1, 1)",
                        [(str(user_message.id),), (str(assistant_message.id),)],
                    )
                self._connection.commit()
            except Exception:
                self._connection.rollback()
                raise

    def list_messages(
        self, conversation_id: UUID, latest: int | None = None, *, without_offline: bool = False
    ) -> list[Message]:
        """Return messages in order, or only the latest ones."""

        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM messages WHERE conversation_id = ? AND (? OR id NOT IN "
                "(SELECT message_id FROM message_memory WHERE offline = 1)) "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (str(conversation_id), not without_offline, -1 if latest is None else latest),
            ).fetchall()
        return [self._message(row) for row in reversed(rows)]

    def _message(self, row: sqlite3.Row) -> Message:
        return Message(
            id=UUID(row["id"]),
            conversation_id=UUID(row["conversation_id"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            role=MessageRole(row["role"]),
            content=self._cipher.decrypt(row["encrypted_content"]),
        )

    def delete_conversation(self, conversation_id: UUID) -> None:
        """Delete one chat. Its messages, notes and search entries go with it."""

        self._write("DELETE FROM conversations WHERE id = ?", (str(conversation_id),))

    # Memory: notes about the person, and which past messages can be searched.

    def _write(self, statement: str, *rows: tuple[object, ...]) -> int:
        with self._lock:
            try:
                changed = self._connection.executemany(statement, rows).rowcount
                self._connection.commit()
            except Exception:
                self._connection.rollback()
                raise
        return changed

    def _seal(self, vector: bytes | None) -> str | None:
        """Encrypt a search entry, because the original words can be guessed from one."""

        return None if vector is None else self._cipher.encrypt(base64.b64encode(vector).decode())

    def _unseal(self, sealed: str | None) -> bytes | None:
        return None if sealed is None else base64.b64decode(self._cipher.decrypt(sealed))

    def _note_row(self, note: MemoryNote, vector: bytes | None) -> tuple[object, ...]:
        payload = {"kind": note.kind, "text": note.text, "corrected": note.corrected}
        return (
            str(note.conversation_id),
            note.updated_at.isoformat(),
            self._cipher.encrypt(json.dumps(payload)),
            self._seal(vector),
            str(note.id),
        )

    def add_note(self, note: MemoryNote, vector: bytes | None = None) -> None:
        self._write(
            "INSERT INTO memory_notes(conversation_id, updated_at, encrypted_payload, "
            "encrypted_vector, id) VALUES (?, ?, ?, ?, ?)",
            self._note_row(note, vector),
        )

    def change_note(self, note: MemoryNote, vector: bytes | None = None) -> bool:
        """Save a changed note. A note that was deleted meanwhile stays deleted."""

        return bool(
            self._write(
                "UPDATE memory_notes SET conversation_id = ?, updated_at = ?, "
                "encrypted_payload = ?, encrypted_vector = ? WHERE id = ?",
                self._note_row(note, vector),
            )
        )

    def list_notes(self) -> list[tuple[MemoryNote, bytes | None]]:
        """Return every note, newest first, with its search entry."""

        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM memory_notes ORDER BY updated_at DESC, rowid DESC"
            ).fetchall()
        notes: list[tuple[MemoryNote, bytes | None]] = []
        for row in rows:
            payload = json.loads(self._cipher.decrypt(row["encrypted_payload"]))
            note = MemoryNote(
                id=UUID(row["id"]),
                conversation_id=UUID(row["conversation_id"]),
                updated_at=datetime.fromisoformat(row["updated_at"]),
                kind=str(payload["kind"]),
                text=str(payload["text"]),
                corrected=bool(payload["corrected"]),
            )
            notes.append((note, self._unseal(row["encrypted_vector"])))
        return notes

    def delete_note(self, note_id: UUID) -> None:
        self._write("DELETE FROM memory_notes WHERE id = ?", (str(note_id),))

    def delete_notes(self) -> None:
        self._write("DELETE FROM memory_notes", ())

    def _person_messages(self, condition: str) -> list[Message]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT m.* FROM messages m LEFT JOIN message_memory k ON k.message_id = m.id "
                f"WHERE m.role = 'user' AND COALESCE(k.offline, 0) = 0 AND {condition} "
                "ORDER BY m.created_at, m.rowid"
            ).fetchall()
        return [self._message(row) for row in rows]

    def messages_to_note(self) -> list[Message]:
        """What the person said that no notes were taken from yet."""

        return self._person_messages("COALESCE(k.noted, 0) = 0")

    def mark_noted(self, messages: Iterable[Message] | None = None) -> None:
        """Take no notes from these messages, or from anything said so far."""

        with self._lock:
            ids = (
                [row["id"] for row in self._connection.execute("SELECT id FROM messages")]
                if messages is None
                else [str(message.id) for message in messages]
            )
        self._write(
            "INSERT INTO message_memory(message_id, noted) SELECT id, 1 FROM messages "
            "WHERE id = ? ON CONFLICT(message_id) DO UPDATE SET noted = 1",
            *[(item,) for item in ids],
        )

    def messages_to_index(self) -> list[Message]:
        """What the person said that cannot be searched yet."""

        return self._person_messages("k.encrypted_vector IS NULL")

    def save_message_vectors(self, vectors: Mapping[UUID, bytes]) -> None:
        """Make messages searchable. An empty entry means there is nothing worth finding."""

        self._write(
            "INSERT INTO message_memory(message_id, encrypted_vector) SELECT id, ? FROM messages "
            "WHERE id = ? ON CONFLICT(message_id) DO UPDATE SET "
            "encrypted_vector = excluded.encrypted_vector",
            *[(self._seal(vector), str(message_id)) for message_id, vector in vectors.items()],
        )

    def message_vectors(self) -> list[tuple[UUID, bytes]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT message_id, encrypted_vector FROM message_memory "
                "WHERE encrypted_vector IS NOT NULL AND offline = 0"
            ).fetchall()
        opened = [(UUID(row["message_id"]), self._unseal(row["encrypted_vector"])) for row in rows]
        return [(message_id, vector) for message_id, vector in opened if vector]

    def get_message(self, message_id: UUID) -> Message | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM messages WHERE id = ?", (str(message_id),)
            ).fetchone()
        return None if row is None else self._message(row)

    def create_expression_observation(
        self, observation: ExpressionObservation
    ) -> ExpressionObservation:
        payload = json.dumps(
            {
                "label": observation.label,
                "confidence": observation.confidence,
                "scores": observation.scores,
                "model_version": observation.model_version,
            },
            separators=(",", ":"),
        )
        with self._lock:
            self._connection.execute(
                """INSERT INTO expression_observations(
                  id, profile_id, created_at, encrypted_payload
                ) VALUES (?, ?, ?, ?)""",
                (
                    str(observation.id),
                    str(self._profile_id),
                    observation.created_at.isoformat(),
                    self._cipher.encrypt(payload),
                ),
            )
            self._connection.commit()
        return observation

    def list_expression_observations(
        self, limit: int | None = None
    ) -> list[ExpressionObservation]:
        query = (
            "SELECT * FROM expression_observations "
            "WHERE profile_id = ? ORDER BY created_at DESC"
        )
        parameters: tuple[object, ...] = (str(self._profile_id),)
        if limit is not None:
            query += " LIMIT ?"
            parameters += (max(0, limit),)
        with self._lock:
            rows = self._connection.execute(query, parameters).fetchall()
        observations: list[ExpressionObservation] = []
        for row in rows:
            payload = json.loads(self._cipher.decrypt(row["encrypted_payload"]))
            observations.append(
                ExpressionObservation(
                    id=UUID(row["id"]),
                    created_at=datetime.fromisoformat(row["created_at"]),
                    label=str(payload["label"]),
                    confidence=float(payload["confidence"]),
                    scores={str(key): float(value) for key, value in payload["scores"].items()},
                    model_version=str(payload["model_version"]),
                )
            )
        return observations

    def upsert_expression_correction(
        self, correction: ExpressionCorrection
    ) -> ExpressionCorrection:
        payload = json.dumps(
            {
                "predicted_label": correction.predicted_label,
                "source_label": correction.source_label,
                "corrected_label": correction.corrected_label,
                "model_version": correction.model_version,
            },
            separators=(",", ":"),
        )
        with self._lock:
            observation = self._connection.execute(
                "SELECT 1 FROM expression_observations WHERE id = ? AND profile_id = ?",
                (str(correction.observation_id), str(self._profile_id)),
            ).fetchone()
            if observation is None:
                raise ValueError("The expression observation does not belong to this profile.")
            self._connection.execute(
                """INSERT INTO expression_corrections(
                  id, profile_id, observation_id, created_at, encrypted_payload
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(profile_id, observation_id) DO UPDATE SET
                  id = excluded.id,
                  created_at = excluded.created_at,
                  encrypted_payload = excluded.encrypted_payload""",
                (
                    str(correction.id),
                    str(self._profile_id),
                    str(correction.observation_id),
                    correction.created_at.isoformat(),
                    self._cipher.encrypt(payload),
                ),
            )
            self._connection.commit()
        return correction

    def list_expression_corrections(self) -> list[ExpressionCorrection]:
        with self._lock:
            rows = self._connection.execute(
                """SELECT * FROM expression_corrections
                WHERE profile_id = ? ORDER BY created_at DESC""",
                (str(self._profile_id),),
            ).fetchall()
        corrections: list[ExpressionCorrection] = []
        for row in rows:
            payload = json.loads(self._cipher.decrypt(row["encrypted_payload"]))
            corrected = payload.get("corrected_label")
            corrections.append(
                ExpressionCorrection(
                    id=UUID(row["id"]),
                    observation_id=UUID(row["observation_id"]),
                    created_at=datetime.fromisoformat(row["created_at"]),
                    predicted_label=str(payload["predicted_label"]),
                    source_label=str(payload["source_label"]),
                    corrected_label=str(corrected) if corrected is not None else None,
                    model_version=str(payload["model_version"]),
                )
            )
        return corrections

    def set_personal_calibration_enabled(self, enabled: bool) -> None:
        payload = self._cipher.encrypt(json.dumps({"enabled": bool(enabled)}))
        with self._lock:
            self._connection.execute(
                """INSERT INTO expression_calibration_preferences(profile_id, encrypted_payload)
                VALUES (?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET encrypted_payload = excluded.encrypted_payload""",
                (str(self._profile_id), payload),
            )
            self._connection.commit()

    def personal_calibration_enabled(self) -> bool:
        with self._lock:
            row = self._connection.execute(
                """SELECT encrypted_payload FROM expression_calibration_preferences
                WHERE profile_id = ?""",
                (str(self._profile_id),),
            ).fetchone()
        if row is None:
            return False
        payload = json.loads(self._cipher.decrypt(row["encrypted_payload"]))
        return bool(payload.get("enabled", False))

    def export_data(self) -> dict[str, object]:
        return {
            "profile": {"id": str(self._profile_id), "display_name": "Local profile"},
            "check_ins": [
                {
                    "id": str(item.id),
                    "created_at": item.created_at.isoformat(),
                    "mood": item.mood,
                    "energy": item.energy,
                    "stress": item.stress,
                    "note": item.note,
                }
                for item in self.list_check_ins()
            ],
            "conversations": [
                {
                    "id": str(conversation.id),
                    "created_at": conversation.created_at.isoformat(),
                    "title": conversation.title,
                    "messages": [
                        {
                            "id": str(message.id),
                            "created_at": message.created_at.isoformat(),
                            "role": message.role.value,
                            "content": message.content,
                        }
                        for message in self.list_messages(conversation.id)
                    ],
                }
                for conversation in self.list_conversations()
            ],
            "expression_observations": [
                {
                    "id": str(observation.id),
                    "created_at": observation.created_at.isoformat(),
                    "label": observation.label,
                    "confidence": observation.confidence,
                    "scores": observation.scores,
                    "model_version": observation.model_version,
                }
                for observation in self.list_expression_observations()
            ],
            "expression_corrections": [
                {
                    "id": str(correction.id),
                    "observation_id": str(correction.observation_id),
                    "created_at": correction.created_at.isoformat(),
                    "predicted_label": correction.predicted_label,
                    "source_label": correction.source_label,
                    "corrected_label": correction.corrected_label,
                    "dismissed": correction.dismissed,
                    "model_version": correction.model_version,
                }
                for correction in self.list_expression_corrections()
            ],
            "memory_notes": [
                {
                    "id": str(note.id),
                    "updated_at": note.updated_at.isoformat(),
                    "kind": note.kind,
                    "text": note.text,
                    "corrected": note.corrected,
                }
                for note, _vector in self.list_notes()
            ],
            "personal_calibration": {
                "enabled": self.personal_calibration_enabled(),
            },
        }

    def delete_all(self) -> None:
        with self._lock:
            self._connection.execute("DELETE FROM memory_notes")
            self._connection.execute("DELETE FROM message_memory")
            self._connection.execute(
                "DELETE FROM messages WHERE conversation_id IN "
                "(SELECT id FROM conversations WHERE profile_id = ?)",
                (str(self._profile_id),),
            )
            self._connection.execute(
                "DELETE FROM conversations WHERE profile_id = ?", (str(self._profile_id),)
            )
            self._connection.execute(
                "DELETE FROM check_ins WHERE profile_id = ?", (str(self._profile_id),)
            )
            self._connection.execute(
                "DELETE FROM expression_corrections WHERE profile_id = ?",
                (str(self._profile_id),),
            )
            self._connection.execute(
                "DELETE FROM expression_observations WHERE profile_id = ?",
                (str(self._profile_id),),
            )
            self._connection.execute(
                "DELETE FROM expression_calibration_preferences WHERE profile_id = ?",
                (str(self._profile_id),),
            )
            self._connection.commit()
