"""Keeps the latest face, voice and words readings and shows them to QML as one mood guess."""

from __future__ import annotations

import logging
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from therapai.desktop.tone import VoiceToneReader, WordsReader, voice_features
from therapai.domain import mood
from therapai.domain.safety import assess_message

logger = logging.getLogger(__name__)

TRAIL_LENGTH = 14
FACE_ROW_SECONDS = 2.0
NAMES = {"face": "Face", "voice": "Voice", "words": "Words"}


class MoodTracker(QObject):
    changed = Signal()
    # A round number travels with each reading so that late ones can be dropped.
    _heard = Signal(int, dict, dict)
    _understood = Signal(int, dict)

    def __init__(self, enabled: bool = True, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._enabled = enabled
        self._paused = False
        self._round = 0
        self._signals: dict[str, mood.Signal] = {}
        self._usual_voice: deque[dict[str, float]] = deque(maxlen=20)
        self._trail: deque[tuple[float, float]] = deque(maxlen=TRAIL_LENGTH)
        self._mood: mood.Mood | None = None
        self._last_face_row = 0.0
        self.matrix = mood.MoodMatrix()
        self._voice_reader = VoiceToneReader()
        self._words_reader = WordsReader()
        # Its own worker, so reading a mood never delays a reply or a transcription.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="therapai-mood")
        self._heard.connect(self._apply_voice)
        self._understood.connect(self._apply_words)
        self._fade = QTimer(self)
        self._fade.setInterval(3_000)
        self._fade.timeout.connect(self._refresh)

    # What the controller reports.

    def face(self, scores: dict[str, float]) -> None:
        if self._listening:
            now = monotonic()
            self._signals["face"] = mood.Signal("face", dict(scores), now)
            self._refresh("face" if now - self._last_face_row >= FACE_ROW_SECONDS else "")

    def forget_face(self) -> None:
        if self._signals.pop("face", None):
            self._refresh()

    def said(self, text: str) -> None:
        """Read a message. A crisis message hides the guess, because no graph belongs there."""

        self._paused = assess_message(text) is not None
        if self._paused:
            self._forget()
        elif self._enabled:
            self._executor.submit(self._read_words, self._round, text)

    def heard(self, samples: Any) -> None:
        if self._listening:
            self._executor.submit(self._read_voice, self._round, samples)

    def prepare_voice(self) -> None:
        if self._listening:
            self._executor.submit(self._load_voice)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self._forget()

    def delete(self) -> None:
        self._usual_voice.clear()
        self._forget()

    def close(self) -> None:
        self._fade.stop()
        self._executor.shutdown(wait=True, cancel_futures=True)
        self.matrix.clear()

    # On the worker.

    def _load_voice(self) -> None:
        try:
            self._voice_reader.load()
        except Exception:
            logger.warning("The voice tone model is not available.")

    def _read_voice(self, started: int, samples: Any) -> None:
        try:
            features = voice_features(samples)
            if features:
                self._heard.emit(started, self._voice_reader.read(samples), features)
        except Exception:
            logger.warning("A voice recording could not be read for tone.")

    def _read_words(self, started: int, text: str) -> None:
        try:
            self._understood.emit(started, self._words_reader.read(text))
        except Exception:
            logger.warning("A message could not be read for mood.")

    # Back on the interface thread.

    @Slot(int, dict, dict)
    def _apply_voice(self, started: int, scores: dict[str, float], features: dict[str, float]) -> None:
        if started != self._round or not self._listening:
            return
        self._signals["voice"] = mood.voice_signal(
            scores, features, list(self._usual_voice), monotonic()
        )
        self._usual_voice.append(features)
        self._refresh("voice")

    @Slot(int, dict)
    def _apply_words(self, started: int, scores: dict[str, float]) -> None:
        if started != self._round or not self._listening:
            return
        self._signals["words"] = mood.Signal("words", scores, monotonic())
        self._refresh("words")

    @property
    def _listening(self) -> bool:
        return self._enabled and not self._paused

    def _forget(self) -> None:
        self._round += 1
        self._signals.clear()
        self._trail.clear()
        self.matrix.clear()
        self._refresh()

    def _refresh(self, source: str = "") -> None:
        now = monotonic()
        self._mood = mood.combine(self._signals, now) if self._listening else None
        if self._mood is None:
            self._trail.clear()
            self._fade.stop()
        else:
            here = (self._mood.pleasantness, self._mood.energy)
            if not self._trail or abs(here[0] - self._trail[-1][0]) + abs(here[1] - self._trail[-1][1]) > 0.03:
                self._trail.append(here)
            if source:
                self.matrix.add(now, source, self._signals, self._mood)
                if source == "face":
                    self._last_face_row = now
            if not self._fade.isActive():
                self._fade.start()
        self.changed.emit()

    # What QML shows.

    @Property(bool, notify=changed)
    def enabled(self) -> bool:
        return self._enabled

    @Property(bool, notify=changed)
    def known(self) -> bool:
        return self._mood is not None

    @Property(float, notify=changed)
    def pleasantness(self) -> float:
        return self._mood.pleasantness if self._mood else 0.0

    @Property(float, notify=changed)
    def energy(self) -> float:
        return self._mood.energy if self._mood else 0.0

    @Property(str, notify=changed)
    def phrase(self) -> str:
        return f"You seem {self._mood.label}" if self._mood else "No guess yet"

    @Property(str, notify=changed)
    def note(self) -> str:
        if self._mood:
            return self._mood.note
        if self._paused:
            return "Paused for now."
        return "Talk, write or look at the camera."

    @Property(list, notify=changed)
    def trail(self) -> list[dict[str, float]]:
        return [{"x": x, "y": y} for x, y in self._trail]

    @Property(list, constant=True)
    def places(self) -> list[dict[str, Any]]:
        return [{"word": word, "x": x, "y": y} for word, x, y in mood.PLACES]

    @Property(int, notify=changed)
    def moments(self) -> int:
        return len(self.matrix.rows)

    @Property(list, notify=changed)
    def sources(self) -> list[dict[str, Any]]:
        """One row each for face, voice and words, whether or not there is a reading."""

        rows: list[dict[str, Any]] = []
        for source, name in NAMES.items():
            signal = self._signals.get(source)
            share = self._mood.shares.get(source) if self._mood else None
            position = signal.position if signal and share is not None else None
            reads = ""
            if signal and position:
                strongest = [item for item in signal.strongest[:3] if item[1] >= 0.05]
                reads = ", ".join(f"{label} {score:.0%}" for label, score in strongest)
            rows.append(
                {
                    "name": name,
                    "known": position is not None,
                    "reads": reads or "Nothing recent",
                    "detail": signal.detail if signal and position else "",
                    "x": position[0] if position else 0.0,
                    "y": position[1] if position else 0.0,
                    "share": share or 0.0,
                }
            )
        return rows
