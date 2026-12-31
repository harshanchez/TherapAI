"""TherapAI's voice: speech from Gemini, or made on this PC, played while the rest is made."""

from __future__ import annotations

import logging
import re
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from typing import Any

import numpy as np
from PySide6.QtCore import QIODevice, QObject, QThread, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSink, QMediaDevices, QtAudio

from therapai.desktop import models
from therapai.desktop.listening import loudness
from therapai.providers.speech import SPEECH_RATE, VoiceUnavailable

logger = logging.getLogger(__name__)

# Supertonic 3 (OpenRAIL-M), converted for sherpa-onnx. It reads plain text, so names and
# numbers are never skipped the way they are by models that depend on a word list.
VOICE_MODEL = (
    "csukuangfj2/sherpa-onnx-supertonic-3-tts-int8-2026-05-11",
    "cca5a0e6c96e1d2c720986bf7e75fcc81dee3ae4",
)
VOICES = ("Voice 1", "Voice 2", "Voice 3", "Voice 4", "Voice 5")  # The model's female voices.
QUALITY_STEPS = 8
PACE = 0.95
PAUSE_AFTER_SENTENCE = 0.22
LONGEST_PIECE = 220
# Enough sound to start with that a slow moment on the network is not heard.
FIRST_PIECE_SECONDS, NEXT_PIECE_SECONDS = 0.4, 0.25
VOICE_RATE = 44_100
KEEP_SPEAKERS_AWAKE_MILLISECONDS = 30_000

_DIGITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_PHONE_NUMBER = re.compile(r"(?<![\w.,:])\+?\d(?:[\s()-]{0,2}\d){4,}(?![\w:]|[.,]\d)")
_SHORT_NUMBER = re.compile(r"(?<![\w.,:$£€₹-])\d{3}(?![\w%:]|[.,]\d)")
_CALLING = re.compile(r"\b(?:call|dial|text|ring|phone|contact|helpline|hotline)\b", re.IGNORECASE)


def _one_by_one(match: re.Match[str]) -> str:
    return " ".join(_DIGITS[int(digit)] for digit in match.group() if digit.isdigit())


def speakable(text: str) -> str:
    """Prepare a reply for reading aloud: no symbols, and phone numbers digit by digit."""

    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "the link on screen", text)
    text = re.sub(r"^\s*(?:[-*•]|#+)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_`#~]+", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", "", text)
    text = _PHONE_NUMBER.sub(_one_by_one, text)
    lines = []
    for sentence in re.split(r"(?<=[.!?])(?=\s)|(?=\n)", text):
        # Three digits are an emergency number only where calling is mentioned.
        if _CALLING.search(sentence):
            sentence = _SHORT_NUMBER.sub(_one_by_one, sentence)
        lines.append(sentence)
    return re.sub(r"[ \t]+", " ", "".join(lines)).strip()


def sentences(text: str) -> list[str]:
    """Split a reply into pieces short enough to start speaking quickly."""

    pieces: list[str] = []
    for part in re.split(r"(?<=[.!?…])\s+|\n+", speakable(text)):
        part = part.strip()
        while len(part) > LONGEST_PIECE:
            cut = max(part.rfind(mark, 0, LONGEST_PIECE) for mark in (", ", "; ", ": ", " "))
            cut = cut if cut > 0 else LONGEST_PIECE
            pieces.append(part[: cut + 1].strip())
            part = part[cut + 1 :].strip()
        if any(letter.isalnum() for letter in part):
            pieces.append(part)
    return pieces


class VoiceMaker:
    """Loads the voice model when it is first needed. Use it from one worker only."""

    def __init__(self) -> None:
        self._model: Any | None = None

    def load(self) -> Any:
        if self._model is None:
            import sherpa_onnx  # type: ignore[reportMissingImports]

            files = {
                part: str(models.model_file(VOICE_MODEL, name))
                for part, name in (
                    ("duration_predictor", "duration_predictor.int8.onnx"),
                    ("text_encoder", "text_encoder.int8.onnx"),
                    ("vector_estimator", "vector_estimator.int8.onnx"),
                    ("vocoder", "vocoder.int8.onnx"),
                    ("tts_json", "tts.json"),
                    ("unicode_indexer", "unicode_indexer.bin"),
                    ("voice_style", "voice.bin"),
                )
            }
            self._model = sherpa_onnx.OfflineTts(
                sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(**files),
                        num_threads=4,
                    )
                )
            )
        return self._model

    def unload(self) -> None:
        self._model = None

    def make(self, text: str, voice: int) -> tuple[Any, int]:
        import sherpa_onnx  # type: ignore[reportMissingImports]

        model = self.load()
        options = sherpa_onnx.GenerationConfig()
        options.sid = voice
        options.speed = PACE
        options.num_steps = QUALITY_STEPS
        options.extra = {"lang": "en"}
        audio = model.generate(text, options)
        return np.array(audio.samples, dtype="float32"), int(audio.sample_rate)


class Resampler:
    """Bring Gemini's sound to the speakers' rate. Pieces join without a click."""

    UP, DOWN = Fraction(VOICE_RATE, SPEECH_RATE).as_integer_ratio()
    REACH = 16  # How many sound values on each side shape a new one.

    def __init__(self) -> None:
        places = np.arange(2 * self.REACH) - (self.REACH - 1)
        distance = places[None, :] - np.arange(self.UP)[:, None] / self.UP
        shape = np.sinc(distance) * np.cos(np.pi * distance / (2 * self.REACH)) ** 2
        self._shapes = (shape / shape.sum(axis=1, keepdims=True)).astype("float32")
        self._held = np.zeros(self.REACH - 1, "float32")
        self._at = 0

    def add(self, samples: Any, last: bool = False) -> Any:
        end = np.zeros(self.REACH if last else 0, "float32")
        held = np.concatenate([self._held, samples, end])
        room = (len(held) - 2 * self.REACH + 1) * self.UP - self._at
        places = self._at + self.DOWN * np.arange(max(0, -(-room // self.DOWN)))
        around = held[(places // self.UP)[:, None] + np.arange(2 * self.REACH)]
        self._at += self.DOWN * len(places)
        used, self._at = divmod(self._at, self.UP)
        self._held = held[used:]
        return (around * self._shapes[places % self.UP]).sum(axis=1)


def even_pieces(sound: Iterable[bytes]) -> Iterator[Any]:
    """Turn sound arriving in any size into pieces that suit the player."""

    resampler, odd = Resampler(), b""
    ready = np.zeros(0, "float32")
    size = int(FIRST_PIECE_SECONDS * VOICE_RATE)
    for chunk in sound:
        chunk = odd + chunk
        whole = len(chunk) // 2 * 2
        chunk, odd = chunk[:whole], chunk[whole:]
        samples = np.frombuffer(chunk, "<i2").astype("float32") / 32_768
        ready = np.concatenate([ready, resampler.add(samples)])
        while len(ready) >= size:
            yield ready[:size]
            ready, size = ready[size:], int(NEXT_PIECE_SECONDS * VOICE_RATE)
    yield np.concatenate([ready, resampler.add(np.zeros(0, "float32"), last=True)])


def with_pause(samples: Any, rate: int) -> Any:
    return np.concatenate([samples, np.zeros(int(rate * PAUSE_AFTER_SENTENCE), dtype="float32")])


def speakers() -> QAudioDevice:
    return QMediaDevices.defaultAudioOutput()


class _Player(QObject):
    """Lives on its own thread, because Windows can take two seconds to wake the speakers."""

    started = Signal(int)
    ended = Signal(int)
    failed = Signal(int)
    level_changed = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self._round = 0
        self._device = QAudioDevice()
        self._sink: QAudioSink | None = None
        self._stream: QIODevice | None = None
        self._format = QAudioFormat()
        self._waiting: deque[bytes] = deque()
        self._levels: list[float] = []
        self._complete = False
        self._begun_at = 0
        self._feeder = QTimer(self)
        self._feeder.setInterval(30)
        self._feeder.timeout.connect(self._feed)
        self._unused = QTimer(self)
        self._unused.setSingleShot(True)
        self._unused.setInterval(KEEP_SPEAKERS_AWAKE_MILLISECONDS)
        self._unused.timeout.connect(self.halt)

    @Slot()
    def wake(self) -> None:
        """Open the speakers ahead of a reply, so its first word is not kept waiting."""

        if not self._feeder.isActive():
            self._open()

    @Slot(int, object, int, bool)
    def play(self, started: int, samples: Any, rate: int, last: bool) -> None:
        if not self._feeder.isActive():
            if not self._open() or self._sink is None:
                self.failed.emit(started)
                return
            self._round = started
            self._begun_at = self._sink.processedUSecs()
            self._unused.stop()
            self._feeder.start()
            self.started.emit(started)
        step = max(1, rate // 20)
        self._levels += [loudness(samples[at : at + step]) for at in range(0, len(samples), step)]
        self._waiting.append(self._as_bytes(samples, rate))
        self._complete = last
        self._feed()

    @Slot()
    def halt(self) -> None:
        """Fall silent at once and let the speakers go."""

        self._clear()
        self._unused.stop()
        sink, self._sink, self._stream = self._sink, None, None
        if sink is not None:
            sink.reset()
            sink.stop()
            sink.deleteLater()

    def _clear(self) -> None:
        self._feeder.stop()
        self._waiting.clear()
        self._levels.clear()
        self._complete = False

    def _open(self) -> bool:
        device = speakers()
        if self._sink is not None:
            if self._device == device and self._sink.state() is not QtAudio.State.StoppedState:
                self._unused.start()
                return True
            self.halt()  # Headphones were plugged in or taken out.
        if device.isNull():
            return False
        self._device = device
        self._format = QAudioFormat()
        self._format.setSampleRate(VOICE_RATE)
        self._format.setChannelCount(1)
        self._format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(self._format):
            self._format = device.preferredFormat()
            self._format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._sink = QAudioSink(device, self._format, self)
        self._sink.setBufferSize(self._format.bytesForDuration(400_000))
        self._stream = self._sink.start()
        if self._stream is None or self._sink.error() is not QtAudio.Error.NoError:
            self.halt()
            return False
        self._unused.start()
        return True

    def _as_bytes(self, samples: Any, rate: int) -> bytes:
        wanted = self._format.sampleRate()
        if wanted != rate:
            places = np.arange(0, len(samples), rate / wanted)
            samples = np.interp(places, np.arange(len(samples)), samples)
        whole = (np.clip(samples, -1, 1) * 32_767).astype("<i2")
        return np.repeat(whole, self._format.channelCount()).tobytes()

    def _feed(self) -> None:
        sink, stream = self._sink, self._stream
        if sink is None or stream is None or sink.state() is QtAudio.State.StoppedState:
            self.halt()
            self.failed.emit(self._round)
            return
        room = sink.bytesFree()
        while room > 0 and self._waiting:
            piece = self._waiting.popleft()
            sent = max(0, int(stream.write(piece[:room])))
            room -= sent
            if sent < len(piece):
                self._waiting.appendleft(piece[sent:])
                if not sent:
                    break
        moment = int((sink.processedUSecs() - self._begun_at) / 50_000)
        self.level_changed.emit(self._levels[moment] if moment < len(self._levels) else 0.0)
        if self._complete and not self._waiting and sink.state() is QtAudio.State.IdleState:
            self._clear()
            self._unused.start()
            self.ended.emit(self._round)


class Speaker(QObject):
    """Makes the next sentence while the current one plays."""

    started = Signal()
    finished = Signal()
    failed = Signal(str)
    switched = Signal(str)  # Gemini could not speak, so this PC's voice does. Says why.
    level_changed = Signal(float)
    # A round number travels with each sentence so that a stopped reply stays stopped.
    _made = Signal(int, object, int, bool)
    _broke = Signal(int)
    _gave_way = Signal(int, str)
    # Requests to the speakers' thread.
    _wake = Signal()
    _play = Signal(int, object, int, bool)
    _halt = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._maker = VoiceMaker()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="therapai-speech")
        self._round = 0
        self._busy = False
        self._player = _Player()
        self._wake.connect(self._player.wake)
        self._play.connect(self._player.play)
        self._halt.connect(self._player.halt)
        self._player.started.connect(self._on_started)
        self._player.ended.connect(self._on_ended)
        self._player.failed.connect(self._on_no_speakers)
        self._player.level_changed.connect(self._on_level)
        self._made.connect(self._on_made)
        self._broke.connect(self._on_broken)
        self._gave_way.connect(self._on_gave_way)
        self._thread = QThread()
        self._player.moveToThread(self._thread)
        self._thread.start()

    def prepare(self, own_voice: bool = True) -> None:
        """Get ready while the person is still talking or the reply is being written."""

        if own_voice:
            self._executor.submit(self._load)
        self._wake.emit()

    def say(
        self,
        text: str,
        voice: int = 0,
        gemini: Callable[[str], Iterator[bytes]] | None = None,
    ) -> None:
        """Read a reply aloud with Gemini when given, and with this PC's voice if that fails."""

        self.stop()
        pieces = sentences(text)
        if not pieces:
            self.finished.emit()
            return
        self._busy = True
        self._wake.emit()
        self._executor.submit(self._make_all, self._round, pieces, voice, gemini)

    def stop(self) -> None:
        self._round += 1
        if self._busy:
            self._busy = False
            self._halt.emit()
            self.level_changed.emit(0.0)

    def rest(self) -> None:
        """Give the voice model's memory back."""

        self._executor.submit(self._maker.unload)

    def close(self) -> None:
        self.stop()
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._halt.emit()
        self._thread.quit()
        self._thread.wait()

    # On the worker.

    def _load(self) -> None:
        try:
            self._maker.load()
        except Exception:
            logger.warning("The speaking voice is not available yet.")

    def _make_all(
        self,
        started: int,
        pieces: list[str],
        voice: int,
        gemini: Callable[[str], Iterator[bytes]] | None,
    ) -> None:
        try:
            if gemini is not None and self._stream(started, gemini(" ".join(pieces))):
                return
            for number, piece in enumerate(pieces, 1):
                if started != self._round:
                    return
                samples, rate = self._maker.make(piece, voice)
                samples = with_pause(samples, rate)
                self._made.emit(started, samples, rate, number == len(pieces))
        except Exception:
            logger.exception("A reply could not be spoken.")
            self._broke.emit(started)

    def _stream(self, started: int, sound: Iterator[bytes]) -> bool:
        """Play Gemini's voice as it arrives. False means nothing was heard yet."""

        waiting: Any | None = None
        try:
            for piece in even_pieces(sound):
                if started != self._round:
                    return True
                if waiting is not None:
                    self._made.emit(started, waiting, VOICE_RATE, False)
                waiting = piece
        except VoiceUnavailable as exc:
            if waiting is None:
                self._gave_way.emit(started, str(exc))
                return False
            self._broke.emit(started)  # Starting over in another voice would be confusing.
            return True
        finally:
            close = getattr(sound, "close", None)
            if close is not None:
                close()
        self._made.emit(started, with_pause(waiting, VOICE_RATE), VOICE_RATE, True)
        return True

    # Back on the interface thread.

    @Slot(int, object, int, bool)
    def _on_made(self, started: int, samples: Any, rate: int, last: bool) -> None:
        if started == self._round:
            self._play.emit(started, samples, rate, last)

    @Slot(int, str)
    def _on_gave_way(self, started: int, reason: str) -> None:
        if started == self._round:
            self.switched.emit(f"{reason} This PC's voice is speaking instead.")

    @Slot(int)
    def _on_started(self, started: int) -> None:
        if started == self._round:
            self.started.emit()

    @Slot(int)
    def _on_ended(self, started: int) -> None:
        if started == self._round:
            self._busy = False
            self.level_changed.emit(0.0)
            self.finished.emit()

    @Slot(float)
    def _on_level(self, level: float) -> None:
        if self._busy:
            self.level_changed.emit(level)

    @Slot(int)
    def _on_no_speakers(self, started: int) -> None:
        if started == self._round:
            self.stop()
            self.failed.emit("No speakers were found. The reply is on screen.")

    @Slot(int)
    def _on_broken(self, started: int) -> None:
        if started == self._round:
            self.stop()
            self.failed.emit("The reply could not be read aloud. It is on screen.")
