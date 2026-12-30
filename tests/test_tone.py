from __future__ import annotations

import time
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication

from therapai.desktop import tone
from therapai.desktop.mood import MoodTracker
from therapai.domain.mood import POSITIONS


def hum(hertz: float, seconds: float = 2.0, level: float = 0.2) -> np.ndarray:
    moments = np.arange(int(seconds * tone.SAMPLE_RATE)) / tone.SAMPLE_RATE
    waves = np.sum([np.sin(2 * np.pi * hertz * part * moments) / part for part in (1, 2, 3)], axis=0)
    return (level * waves).astype("float32")


@pytest.mark.parametrize("hertz", [100.0, 180.0, 260.0])
def test_pitch_is_measured(hertz: float) -> None:
    assert tone.voice_features(hum(hertz))["pitch_hz"] == pytest.approx(hertz, rel=0.03)


def test_loudness_pauses_and_silence_are_measured() -> None:
    loud, quiet = tone.voice_features(hum(150, level=0.3)), tone.voice_features(hum(150, level=0.03))
    assert loud["loudness_db"] - quiet["loudness_db"] == pytest.approx(20, abs=0.5)
    gap = np.zeros(tone.SAMPLE_RATE, dtype="float32")
    halting = tone.voice_features(np.concatenate([hum(150, 1.0), gap, hum(150, 1.0)]))
    assert halting["pause_share"] == pytest.approx(1 / 3, abs=0.06)
    assert tone.voice_features(np.zeros(32_000, dtype="float32")) == {}
    assert tone.voice_features(hum(150, 0.3)) == {}


def test_every_model_label_has_a_place_on_the_graph() -> None:
    assert set(tone.VOICE_LABELS) == set(POSITIONS["voice"])
    assert set(tone.WORDS_LABELS) == set(POSITIONS["words"])


class FakeSession:
    def __init__(self) -> None:
        self.lengths: list[int] = []

    def get_inputs(self) -> list[Any]:
        return [type("Input", (), {"name": "input_values"})]

    def run(self, _outputs: object, inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.lengths.append(inputs["input_values"].shape[1])
        return [np.array([[0.0, 3.0, 0.0, 0.0]], dtype="float32")]


def test_only_the_latest_seconds_of_a_long_recording_are_read() -> None:
    reader = tone.VoiceToneReader()
    session = FakeSession()
    reader._session = session
    scores = reader.read(hum(150, 20.0))
    assert session.lengths == [tone.LONGEST_SPEECH_SECONDS * tone.SAMPLE_RATE]
    assert max(scores, key=lambda label: scores[label]) == "happy"
    assert sum(scores.values()) == pytest.approx(1.0)


class Reader:
    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores
        self.seen: list[Any] = []

    def load(self) -> None: ...

    def read(self, value: Any) -> dict[str, float]:
        self.seen.append(value)
        return self.scores


@pytest.fixture
def tracker() -> Iterator[Any]:  # Any, because Qt properties confuse the type checker.
    found = MoodTracker()
    found._voice_reader = Reader({"sad": 0.9, "neutral": 0.1})  # type: ignore[assignment]
    found._words_reader = Reader({"joy": 0.9, "neutral": 0.1})  # type: ignore[assignment]
    yield found
    found.close()


def settle() -> None:
    deadline = time.perf_counter() + 0.2
    while time.perf_counter() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.002)


def test_face_voice_and_words_all_reach_the_graph(tracker: Any) -> None:
    assert tracker.known is False
    tracker.face({"neutral": 0.9, "happiness": 0.1})
    tracker.said("I'm so happy")
    tracker.heard(hum(150))
    settle()
    assert [row["known"] for row in tracker.sources] == [True, True, True]
    assert tracker.note == "Your words sound brighter than your voice sounds."
    assert tracker.moments == 3
    assert len(tracker.trail) >= 2


def test_a_crisis_message_hides_the_guess_until_a_later_message(tracker: Any) -> None:
    tracker.face({"happiness": 1.0})
    tracker.said("I want to kill myself")
    tracker.face({"happiness": 1.0})
    tracker.heard(hum(150))
    settle()
    assert tracker.known is False
    assert tracker.moments == 0
    assert tracker._words_reader.seen == []
    tracker.said("Thank you, I called my sister")
    settle()
    assert tracker.known is True


def test_a_reading_that_arrives_after_deletion_is_dropped(tracker: Any) -> None:
    tracker.said("I'm so happy")
    tracker.delete()
    settle()
    assert tracker.known is False
    assert tracker.moments == 0


def test_switched_off_reads_nothing(tracker: Any) -> None:
    tracker.set_enabled(False)
    tracker.face({"happiness": 1.0})
    tracker.said("hello")
    tracker.heard(hum(150))
    settle()
    assert tracker.known is False
    assert tracker._words_reader.seen == []


def test_a_missing_model_leaves_the_other_readings_alone(
    tracker: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(_model: object, _name: str) -> Path:
        raise OSError("offline")

    monkeypatch.setattr(tone, "model_file", missing)
    tracker._words_reader = tone.WordsReader()
    tracker.face({"happiness": 1.0})
    tracker.said("hello")
    settle()
    assert tracker.phrase == "You seem cheerful"


def test_a_real_recording_can_be_opened(tmp_path: Path) -> None:
    """The speech library and its audio decoder are updated separately and can stop matching."""
    recording = tmp_path / "voice.wav"
    with wave.open(str(recording), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(44_100)
        moments = np.arange(44_100) / 44_100
        sound = (8_000 * np.sin(2 * np.pi * 220 * moments)).astype("int16")
        file.writeframes(np.repeat(sound, 2).tobytes())

    samples = tone.read_samples(str(recording))

    assert len(samples) == pytest.approx(tone.SAMPLE_RATE, rel=0.02)
    assert tone.voice_features(samples)["pitch_hz"] == pytest.approx(220, rel=0.03)
