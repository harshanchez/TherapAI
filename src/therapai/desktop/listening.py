"""The microphone, and noticing when someone starts and stops talking.

Audio is held in memory only while a message is being spoken.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
from PySide6.QtCore import (
    QByteArray,
    QIODevice,
    QMetaObject,
    QObject,
    Qt,
    QThread,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSource, QMediaDevices, QtAudio

from therapai.desktop import models
from therapai.desktop.voice import SAMPLE_RATE

logger = logging.getLogger(__name__)

# Silero VAD, MIT.
TURN_MODEL = ("csukuangfj/vad", "fba88cd2e921609e7675c3aaf51e0b9b295da4bc")
# People stop to think when they talk about how they feel. A shorter pause cuts them off.
PAUSE_THAT_ENDS_A_MESSAGE = 1.5
SHORTEST_SPEECH = 0.25
LONGEST_MESSAGE = 120
QUIET_BEFORE_STOPPING = 120
# The first sound of a sentence comes before the model is sure that someone is talking.
LEAD_IN = 0.4
# Opening a microphone takes up to half a second, long enough to lose the first word. A paused
# one hears nothing and is back in a few milliseconds, so it waits like that between messages.
PAUSED_MILLISECONDS = 2 * 60_000


def microphone() -> QAudioDevice:
    return QMediaDevices.defaultAudioInput()


def loudness(samples: Any) -> float:
    """From 0 for a quiet room to 1 for a raised voice."""

    if not len(samples):
        return 0.0
    level = 20 * np.log10(float(np.sqrt(np.mean(np.square(samples)))) + 1e-6)
    return float(np.clip((level + 55) / 40, 0, 1))


def to_speech_samples(data: bytes, audio_format: QAudioFormat) -> Any:
    """Turn microphone bytes into single-channel samples at the rate the models expect."""

    kinds = {
        QAudioFormat.SampleFormat.Int16: ("<i2", 32_768.0),
        QAudioFormat.SampleFormat.Int32: ("<i4", 2_147_483_648.0),
        QAudioFormat.SampleFormat.Float: ("<f4", 1.0),
    }
    kind, scale = kinds[audio_format.sampleFormat()]
    whole = len(data) - len(data) % audio_format.bytesPerFrame()
    samples = np.frombuffer(data[:whole], kind).astype("float32") / scale
    samples = samples.reshape(-1, audio_format.channelCount()).mean(axis=1)
    rate = audio_format.sampleRate()
    if rate == SAMPLE_RATE or not len(samples):
        return samples
    if rate % SAMPLE_RATE == 0:
        step = rate // SAMPLE_RATE
        return samples[: len(samples) // step * step].reshape(-1, step).mean(axis=1)
    places = np.arange(0, len(samples), rate / SAMPLE_RATE)
    return np.interp(places, np.arange(len(samples)), samples).astype("float32")


class TurnDetector:
    """Splits a continuous stream of sound into spoken messages."""

    def __init__(self) -> None:
        import sherpa_onnx  # type: ignore[reportMissingImports]

        config = sherpa_onnx.VadModelConfig(
            silero_vad=sherpa_onnx.SileroVadModelConfig(
                model=str(models.model_file(TURN_MODEL, "silero_vad.onnx")),
                min_silence_duration=PAUSE_THAT_ENDS_A_MESSAGE,
                min_speech_duration=SHORTEST_SPEECH,
                max_speech_duration=LONGEST_MESSAGE,
            ),
            sample_rate=SAMPLE_RATE,
        )
        self._detector = sherpa_onnx.VoiceActivityDetector(
            config, buffer_size_in_seconds=LONGEST_MESSAGE + 10
        )
        self._recent = np.zeros(0, dtype="float32")
        self._forgotten = 0  # How many samples were dropped from the front of the recent ones.

    def hear(self, samples: Any) -> tuple[bool, Any | None]:
        """Return whether someone is talking, and a message once it is finished."""

        self._detector.accept_waveform(samples)
        self._recent = np.concatenate([self._recent, samples])
        if not self._detector.empty():
            found = self._detector.front
            start = found.start - self._forgotten
            end = start + len(found.samples)
            message = self._recent[max(0, start - int(LEAD_IN * SAMPLE_RATE)) : end].copy()
            self.reset()
            return False, message
        talking = self._detector.is_speech_detected()
        spare = len(self._recent) - 3 * SAMPLE_RATE
        if not talking and spare > SAMPLE_RATE:
            self._recent = self._recent[spare:]
            self._forgotten += spare
        return talking, None

    def reset(self) -> None:
        self._detector.reset()
        self._recent = np.zeros(0, dtype="float32")
        self._forgotten = 0


class _Microphone(QObject):
    """Lives on its own thread, because opening a microphone can take half a second."""

    opened = Signal(int)
    heard = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self) -> None:
        super().__init__()
        self._source: QAudioSource | None = None
        self._stream: QIODevice | None = None
        self._device = QByteArray()
        self._format = QAudioFormat()
        self._round = 0

    @Slot(int)
    def open(self, started: int) -> None:
        device = microphone()
        if self._resume(device):
            self._round = started
            self.opened.emit(started)
            return
        self.close()
        if device.isNull():
            self.failed.emit(started, "No microphone was found. Connect one and try again.")
            return
        self._round = started
        self._device = device.id()
        self._format = QAudioFormat()
        self._format.setSampleRate(SAMPLE_RATE)
        self._format.setChannelCount(1)
        self._format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(self._format):
            self._format = device.preferredFormat()
        self._source = QAudioSource(device, self._format, self)
        self._stream = self._source.start()
        if self._stream is None or self._source.error() is not QtAudio.Error.NoError:
            self._fail()
            return
        self._source.stateChanged.connect(self._on_state_changed)
        self._stream.readyRead.connect(self._read)
        self.opened.emit(started)

    def _resume(self, device: QAudioDevice) -> bool:
        source = self._source
        if source is None or device.isNull() or device.id() != self._device:
            return False
        source.resume()
        return source.error() is QtAudio.Error.NoError

    @Slot()
    def pause(self) -> None:
        if self._source is not None and self._stream is not None:
            self._source.suspend()
            self._stream.readAll()  # Nothing said before the pause may reach the next message.

    @Slot()
    def close(self) -> None:
        source, self._source, self._stream = self._source, None, None
        if source is not None:
            source.stop()
            source.deleteLater()

    def _fail(self) -> None:
        self.close()
        self.failed.emit(
            self._round,
            "The microphone could not be used. Check that Windows allows desktop apps to use it.",
        )

    # Without arguments: Qt cannot convert the state for Python, and would drop the call.
    @Slot()
    def _on_state_changed(self) -> None:
        source = self._source
        if (
            source is not None
            and source.state() is QtAudio.State.StoppedState
            and source.error() is not QtAudio.Error.NoError
        ):
            self._fail()

    def _read(self) -> None:
        if self._stream is not None:
            data = bytes(self._stream.readAll().data())
            self.heard.emit(self._round, to_speech_samples(data, self._format))


class Listener(QObject):
    opened = Signal()
    level_changed = Signal(float)
    talking_changed = Signal(bool)
    message = Signal(object)
    gave_up = Signal()
    failed = Signal(str)
    # Requests to the microphone's thread. A round number keeps late sound out of the next message.
    _open = Signal(int)
    _pause = Signal()
    _close = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._detector: TurnDetector | None = None
        self._kept: list[Any] = []
        self._kept_count = 0
        self._quiet_count = 0
        self._talking = False
        self._on = False
        self._round = 0
        self._microphone = _Microphone()
        self._open.connect(self._microphone.open)
        self._pause.connect(self._microphone.pause)
        self._close.connect(self._microphone.close)
        self._microphone.opened.connect(self._on_opened)
        self._microphone.heard.connect(self._on_heard)
        self._microphone.failed.connect(self._on_failed)
        self._paused = QTimer(self)
        self._paused.setSingleShot(True)
        self._paused.setInterval(PAUSED_MILLISECONDS)
        self._paused.timeout.connect(self._close)
        self._thread = QThread()
        self._microphone.moveToThread(self._thread)
        self._thread.start()

    @property
    def on(self) -> bool:
        return self._on

    def start(self, detector: TurnDetector | None = None) -> None:
        """Open the microphone. With a detector, messages are found automatically."""

        self.stop()
        self._detector = detector
        if detector is not None:
            detector.reset()
        self._on = True
        self._paused.stop()
        self._open.emit(self._round)

    def stop(self) -> None:
        """Hear nothing more. The microphone stays ready for the next message for a while."""

        self._round += 1
        if self._on:
            self._on = False
            self._pause.emit()
            self._paused.start()
        self._kept, self._kept_count, self._quiet_count = [], 0, 0
        self._set_talking(False)

    def finish(self) -> Any:
        """Stop listening and return everything that was heard."""

        samples = np.concatenate(self._kept) if self._kept else np.zeros(0, dtype="float32")
        self.stop()
        return samples

    def leave(self) -> None:
        """Close the microphone completely."""

        self.stop()
        self._paused.stop()
        self._close.emit()

    def close(self) -> None:
        self.stop()
        self._paused.stop()
        QMetaObject.invokeMethod(
            self._microphone, "close", Qt.ConnectionType.BlockingQueuedConnection
        )
        self._thread.quit()
        self._thread.wait()

    @Slot(int)
    def _on_opened(self, started: int) -> None:
        if started == self._round:
            self.opened.emit()

    @Slot(int, object)
    def _on_heard(self, started: int, samples: Any) -> None:
        if started == self._round:
            self.take(samples)

    @Slot(int, str)
    def _on_failed(self, started: int, message: str) -> None:
        if started == self._round:
            self.stop()
            self.failed.emit(message)

    def take(self, samples: Any) -> None:
        if not len(samples):
            return
        self.level_changed.emit(loudness(samples))
        if self._detector is None:
            self._kept.append(samples)
            self._kept_count += len(samples)
            if self._kept_count >= LONGEST_MESSAGE * SAMPLE_RATE:
                self.message.emit(self.finish())
            return
        talking, message = self._detector.hear(samples)
        self._set_talking(talking)
        self._quiet_count = 0 if talking else self._quiet_count + len(samples)
        if message is not None:
            self.message.emit(message)
        elif self._quiet_count >= QUIET_BEFORE_STOPPING * SAMPLE_RATE:
            self.gave_up.emit()

    def _set_talking(self, talking: bool) -> None:
        if talking != self._talking:
            self._talking = talking
            self.talking_changed.emit(talking)
