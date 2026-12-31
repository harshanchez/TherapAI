from __future__ import annotations

import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtMultimedia import QAudioFormat

from therapai.desktop import listening
from therapai.desktop.listening import (
    LEAD_IN,
    Listener,
    TurnDetector,
    loudness,
    to_speech_samples,
)
from therapai.desktop.voice import SAMPLE_RATE


@pytest.fixture
def listener() -> Iterator[Listener]:
    made = Listener()
    yield made
    made.close()


def audio_format(rate: int, channels: int, kind: QAudioFormat.SampleFormat) -> QAudioFormat:
    made = QAudioFormat()
    made.setSampleRate(rate)
    made.setChannelCount(channels)
    made.setSampleFormat(kind)
    return made


@pytest.mark.parametrize("rate", [16_000, 44_100, 48_000])
@pytest.mark.parametrize(
    ("kind", "numpy_kind", "loud"),
    [
        (QAudioFormat.SampleFormat.Int16, "<i2", 32_767),
        (QAudioFormat.SampleFormat.Int32, "<i4", 2_147_483_000),
        (QAudioFormat.SampleFormat.Float, "<f4", 1.0),
    ],
)
def test_any_microphone_format_becomes_plain_speech_samples(
    rate: int, kind: QAudioFormat.SampleFormat, numpy_kind: str, loud: float
) -> None:
    tone = 0.5 * np.sin(2 * np.pi * 220 * np.arange(rate) / rate)
    data = np.repeat((tone * loud).astype(numpy_kind), 2).tobytes()
    samples = to_speech_samples(data, audio_format(rate, 2, kind))
    assert len(samples) == pytest.approx(16_000, abs=2)
    assert float(np.abs(samples).max()) == pytest.approx(0.5, abs=0.02)
    crossings = np.sum((samples[:-1] < 0) & (samples[1:] >= 0))
    assert crossings == pytest.approx(220, abs=2)


def test_half_a_sample_at_the_end_is_ignored() -> None:
    mono = audio_format(16_000, 1, QAudioFormat.SampleFormat.Int16)
    assert len(to_speech_samples(b"\0" * 7, mono)) == 3


def test_louder_speech_gives_a_higher_level() -> None:
    quiet, loud = np.full(800, 0.003, "float32"), np.full(800, 0.2, "float32")
    assert 0 <= loudness(np.zeros(800, "float32")) < loudness(quiet) < loudness(loud) <= 1


def test_a_missing_microphone_is_explained(listener: Listener) -> None:
    problems: list[str] = []
    listener.failed.connect(problems.append)
    listener.start()
    for _ in range(100):
        QCoreApplication.processEvents()
        time.sleep(0.002)
    assert problems == ["No microphone was found. Connect one and try again."]
    assert not listener.on


class FakeDetector:
    def __init__(self) -> None:
        self.answers: list[tuple[bool, Any]] = []

    def hear(self, _samples: Any) -> tuple[bool, Any]:
        return self.answers.pop(0) if self.answers else (False, None)

    def reset(self) -> None:
        pass


def test_automatic_listening_passes_on_each_finished_message(listener: Listener) -> None:
    detector, sound = FakeDetector(), np.zeros(800, "float32")
    listener._detector = detector  # type: ignore[assignment]
    detector.answers = [(True, None), (False, "a message")]
    talking: list[bool] = []
    messages: list[object] = []
    listener.talking_changed.connect(talking.append)
    listener.message.connect(messages.append)
    listener.take(sound)
    listener.take(sound)
    assert talking == [True, False]
    assert messages == ["a message"]


def test_automatic_listening_gives_up_after_a_long_quiet(monkeypatch: pytest.MonkeyPatch, listener: Listener) -> None:
    monkeypatch.setattr(listening, "QUIET_BEFORE_STOPPING", 1)
    listener._detector = FakeDetector()  # type: ignore[assignment]
    stopped: list[bool] = []
    listener.gave_up.connect(lambda: stopped.append(True))
    listener.take(np.zeros(15_000, "float32"))
    assert not stopped
    listener.take(np.zeros(1_000, "float32"))
    assert stopped


def test_sound_from_the_last_message_never_reaches_the_next(listener: Listener) -> None:
    listener.start()
    late = listener._round
    listener.start()
    listener._on_heard(late, np.ones(800, "float32"))
    assert len(listener.finish()) == 0


def test_nothing_is_kept_after_a_recording_is_stopped(listener: Listener) -> None:
    listener.take(np.ones(800, "float32"))
    assert len(listener.finish()) == 800
    listener.take(np.ones(800, "float32"))
    listener.stop()
    assert len(listener.finish()) == 0


def test_a_held_recording_has_a_longest_length(monkeypatch: pytest.MonkeyPatch, listener: Listener) -> None:
    monkeypatch.setattr(listening, "LONGEST_MESSAGE", 1)
    messages: list[Any] = []
    listener.message.connect(messages.append)
    for _ in range(4):
        listener.take(np.zeros(4_000, "float32"))
    assert [len(message) for message in messages] == [16_000]


class FakeSileroDetector:
    """Notices speech late, as the real model does."""

    def __init__(self) -> None:
        self.heard = 0
        self.found: SimpleNamespace | None = None

    def accept_waveform(self, samples: Any) -> None:
        self.heard += len(samples)

    def empty(self) -> bool:
        return self.found is None

    @property
    def front(self) -> Any:
        return self.found

    def is_speech_detected(self) -> bool:
        return False

    def reset(self) -> None:
        self.found = None
        self.heard = 0


def test_the_first_sound_of_a_sentence_is_kept() -> None:
    silero = FakeSileroDetector()
    detector = TurnDetector.__new__(TurnDetector)
    detector._detector = silero
    detector.reset()
    message: Any = None
    counted = np.arange(30 * SAMPLE_RATE, dtype="float32")
    for at in range(0, len(counted), 1_600):
        if at == len(counted) - 1_600:
            silero.found = SimpleNamespace(start=28 * SAMPLE_RATE, samples=np.zeros(8_000))
        _talking, message = detector.hear(counted[at : at + 1_600])
    assert message is not None
    assert message[0] == (28 - LEAD_IN) * SAMPLE_RATE
    assert message[-1] == 28 * SAMPLE_RATE + 7_999


def test_quiet_waiting_does_not_fill_the_memory() -> None:
    detector = TurnDetector.__new__(TurnDetector)
    detector._detector = FakeSileroDetector()
    detector.reset()
    for _ in range(300):
        detector.hear(np.zeros(1_600, "float32"))
    assert len(detector._recent) <= 5 * SAMPLE_RATE


@pytest.mark.parametrize("module", ["listening", "speaking"])
def test_sound_errors_are_compared_with_the_type_qt_returns(module: str) -> None:
    """Qt has two look-alike error types, and comparing with the other one always fails."""
    from PySide6.QtMultimedia import QAudioSink

    from therapai.desktop import listening, speaking

    used = {"listening": listening, "speaking": speaking}[module].QtAudio
    assert type(QAudioSink().error()) is used.Error
    assert type(QAudioSink().state()) is used.State
