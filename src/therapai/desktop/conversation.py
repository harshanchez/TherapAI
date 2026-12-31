"""Runs a spoken conversation: hold the button to talk, or talk freely in automatic mode."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from typing import Any

from PySide6.QtCore import Property, QObject, QSettings, QTimer, Signal, Slot

from therapai.desktop.listening import Listener, TurnDetector
from therapai.desktop.speaking import VOICES, Speaker
from therapai.desktop.voice import SAMPLE_RATE, LocalTranscriber, personal_words
from therapai.domain.companion import DEFAULT_NAME
from therapai.providers.speech import GEMINI_VOICES, GeminiVoice

logger = logging.getLogger(__name__)

# A press shorter than this is a tap, so the button also works without being held.
TAP_SECONDS = 0.35
SHORTEST_RECORDING_SECONDS = 0.3
# Let the last sound leave the room before the microphone opens again.
ECHO_MILLISECONDS = 300
# Fingers often lift during the last word.
TAIL_MILLISECONDS = 350
REST_AFTER_MILLISECONDS = 5 * 60_000

PREVIEW = "Hi, I'm {}. It's good to hear from you. Take your time, there's no rush."


class VoiceConversation(QObject):
    """State is one of idle, preparing, listening, hearing, understanding, waiting, speaking."""

    changed = Signal()
    level_changed = Signal()
    transcript = Signal(str)
    recorded = Signal(object)
    started = Signal()
    forgotten = Signal()
    _understood = Signal(int, str)
    _not_understood = Signal(int, str)
    _prepared = Signal(int, object)

    def __init__(self, settings: QSettings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._automatic = bool(settings.value("voice/automatic", False, type=bool))
        self._voice = min(max(int(str(settings.value("voice/voice", 0))), 0), len(VOICES) - 1)
        self.companion_name = DEFAULT_NAME
        self._gemini: GeminiVoice | None = None
        self._from_gemini = bool(settings.value("voice/from_gemini", True, type=bool))
        saved = int(str(settings.value("voice/gemini_voice", 0)))
        self._gemini_voice = min(max(saved, 0), len(GEMINI_VOICES) - 1)
        self._words = str(settings.value("voice/words", "") or "")
        self._state = "idle"
        self._message = ""
        self._level = 0.0
        self._session = False  # An automatic conversation is under way.
        self._speak_next = False
        self._pressed_at = 0.0
        self._held = False
        self._round = 0
        self._detector: TurnDetector | None = None
        self._transcriber = LocalTranscriber()
        # One worker keeps loading and transcribing in order and away from chat.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="therapai-voice")
        self._listener = Listener(self)
        self._speaker = Speaker(self)
        self._listener.opened.connect(self._on_opened)
        self._listener.level_changed.connect(self._set_level)
        self._listener.talking_changed.connect(self._on_talking)
        self._listener.message.connect(self._on_message)
        self._listener.gave_up.connect(self._on_quiet)
        self._listener.failed.connect(self._on_failure)
        self._speaker.level_changed.connect(self._set_level)
        self._speaker.finished.connect(self._after_reply)
        self._speaker.failed.connect(self._on_silent_reply)
        self._speaker.switched.connect(self._on_other_voice)
        self._understood.connect(self._on_understood)
        self._not_understood.connect(self._on_not_understood)
        self._prepared.connect(self._on_prepared)
        self._echo = QTimer(self)
        self._echo.setSingleShot(True)
        self._echo.setInterval(ECHO_MILLISECONDS)
        self._echo.timeout.connect(self._listen)
        self._tail = QTimer(self)
        self._tail.setSingleShot(True)
        self._tail.setInterval(TAIL_MILLISECONDS)
        self._tail.timeout.connect(self._finish_recording)
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.setInterval(REST_AFTER_MILLISECONDS)
        self._rest.timeout.connect(self._give_memory_back)

    # What the talk button does.

    @Slot()
    def press(self) -> None:
        if self._held:
            return  # A held key repeats.
        if self._automatic:
            if not self._session:
                self._start_session()
            elif self._state == "speaking":
                self._speaker.stop()  # Interrupt the reply and take the next turn.
                self._listen()
            else:
                self.end()
            return
        if self._listener.on:
            self._tail.start()
            return
        self._held = True
        self._pressed_at = monotonic()
        self._interrupt()
        self._load_ahead()
        self._set_state("preparing")
        self._listener.start()

    @Slot()
    def release(self) -> None:
        if not self._held:
            return
        self._held = False
        if self._listener.on and monotonic() - self._pressed_at >= TAP_SECONDS:
            self._tail.start()
        else:
            self.changed.emit()

    @Slot()
    def end(self) -> None:
        """Close the microphone, stop speaking, and forget anything not yet understood."""

        self._session = False
        self._held = False
        self._interrupt()
        self._listener.leave()
        self._set_state("idle")

    @Slot()
    def leave(self) -> None:
        """Never keep the microphone behind another page or a minimised window."""

        if self._session or self._listener.on:
            self.end()
        else:
            self._listener.leave()  # It may be paused, ready for another message.

    # What the chat reports.

    def sending(self) -> None:
        """A message, typed or spoken, is on its way."""

        self._echo.stop()
        self._tail.stop()
        self._speaker.stop()
        self._listener.stop()
        if self._session or self._speak_next:
            self._speak_next = True
            self._prepare_voice()
            self._set_state("waiting")
        else:
            self._set_state("idle")

    def reply(self, text: str, on_this_pc: bool = False) -> None:
        """Read a reply aloud. Support messages are always spoken on this PC, so never delayed."""

        if not self._speak_next:
            return
        self._speak_next = False
        self._set_state("speaking")
        self._speaker.say(text, self._voice, None if on_this_pc else self._gemini_speech())

    def no_reply(self) -> None:
        if self._speak_next:
            self._speak_next = False
            self._after_reply()

    def not_sent(self) -> None:
        """The words went into the message box instead, because a reply is still on its way."""

        self._speak_next = False
        self._session = False
        self._set_state("idle", "Your words are in the message box, ready to send.")

    def close(self) -> None:
        self.end()
        self._listener.close()
        self._rest.stop()
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._speaker.close()

    # Listening.

    def _start_session(self) -> None:
        self._interrupt()
        self._session = True
        self._set_state("preparing")
        if self._detector is None:
            self._executor.submit(self._prepare_detector, self._round)
        else:
            self._listen()
        self._load_ahead()  # After the detector, so listening does not wait for the large models.

    def _prepare_detector(self, started: int) -> None:
        try:
            self._prepared.emit(started, TurnDetector())
        except Exception:
            logger.exception("Automatic listening could not start.")
            self._not_understood.emit(started, "Automatic listening could not start.")

    @Slot(int, object)
    def _on_prepared(self, started: int, detector: TurnDetector) -> None:
        self._detector = detector
        if started == self._round and self._session:
            self._listen()

    def _listen(self) -> None:
        self._echo.stop()
        if self._session:
            self._set_state("preparing")
            self._listener.start(self._detector)

    def _on_opened(self) -> None:
        self._set_state("listening")

    def _interrupt(self) -> None:
        self._round += 1
        self._speak_next = False
        self._echo.stop()
        self._tail.stop()
        self._speaker.stop()

    def _finish_recording(self) -> None:
        if self._listener.on:
            self._on_message(self._listener.finish())

    def _on_message(self, samples: Any) -> None:
        self._listener.stop()
        self._held = False
        if len(samples) < SHORTEST_RECORDING_SECONDS * SAMPLE_RATE:
            self._on_understood(self._round, "")
            return
        self._set_state("understanding")
        self.recorded.emit(samples)
        self._executor.submit(self._transcribe, self._round, samples, personal_words(self._words))

    def _transcribe(self, started: int, samples: Any, words: list[str]) -> None:
        try:
            self._understood.emit(started, self._transcriber.transcribe(samples, words))
        except Exception:
            logger.exception("Speech could not be transcribed.")
            self._not_understood.emit(
                started,
                "Your voice could not be turned into words. The first time needs the internet, "
                "to download the speech model.",
            )

    @Slot(int, str)
    def _on_understood(self, started: int, text: str) -> None:
        if started != self._round:
            return
        if text:
            self._speak_next = True
            self.transcript.emit(text)
        elif self._session:
            self._listen()
        else:
            self._set_state("idle", "I didn't catch any words. Try again, a little closer.")

    @Slot(int, str)
    def _on_not_understood(self, started: int, message: str) -> None:
        if started == self._round:
            self._on_failure(message)

    def _on_talking(self, talking: bool) -> None:
        if self._listener.on:
            self._set_state("hearing" if talking else "listening")

    def _on_quiet(self) -> None:
        self.end()
        self._set_state("idle", "Stopped listening after two quiet minutes.")

    def _on_failure(self, message: str) -> None:
        self.end()
        self._set_state("idle", message)

    # Speaking.

    def _after_reply(self) -> None:
        if self._session:
            self._set_state("preparing")
            self._echo.start()
        else:
            self._set_state("idle")

    def _on_silent_reply(self, message: str) -> None:
        self._after_reply()
        self._message = message
        self.changed.emit()

    def _on_other_voice(self, message: str) -> None:
        self._message = message
        self.changed.emit()

    def _gemini_speech(self) -> Callable[[str], Iterator[bytes]] | None:
        gemini, name = self._gemini, GEMINI_VOICES[self._gemini_voice][1]
        if gemini is None or not self._from_gemini:
            return None
        return lambda text: gemini.speak(text, name)

    def _prepare_voice(self) -> None:
        gemini_speaks = self._from_gemini and self._gemini is not None and not self._gemini.resting
        self._speaker.prepare(own_voice=not gemini_speaks)

    def _load_ahead(self) -> None:
        """Load the models while the person is still talking."""

        self.started.emit()
        words = bool(personal_words(self._words))
        self._executor.submit(self._load_transcriber, words)
        self._prepare_voice()

    def _load_transcriber(self, words: bool) -> None:
        try:
            self._transcriber.load(with_words=words)
        except Exception:
            logger.warning("The speech model is not available yet.")

    def _give_memory_back(self) -> None:
        self._executor.submit(self._transcriber.unload)
        self._speaker.rest()

    # What QML shows.

    def _set_state(self, state: str, message: str = "") -> None:
        self._state = state
        self._message = message
        if state == "idle":
            self._set_level(0.0)
            self._rest.start()
        else:
            self._rest.stop()
        self.changed.emit()

    def _set_level(self, level: float) -> None:
        if level != self._level:
            self._level = level
            self.level_changed.emit()

    @Property(str, notify=changed)
    def state(self) -> str:
        return self._state

    @Property(bool, notify=changed)
    def microphone_on(self) -> bool:
        return self._state in {"listening", "hearing"}

    @Property(bool, notify=changed)
    def in_session(self) -> bool:
        return self._session

    @Property(str, notify=changed)
    def status(self) -> str:
        """One short sentence about what is happening, or empty when there is nothing to say."""

        if self._message:
            return self._message
        if self._state == "listening" and not self._automatic:
            return "Listening. Let go to send." if self._held else "Listening. Press again to send."
        return {
            "listening": "Listening. Just talk, and pause when you're done.",
            "hearing": "Listening…",
            "understanding": "Working out what you said…",
            "speaking": "Press to interrupt." if self._automatic else "",
        }.get(self._state, "")

    @Property(float, notify=level_changed)
    def level(self) -> float:
        return self._level

    @Property(bool, notify=changed)
    def automatic(self) -> bool:
        return self._automatic

    @Slot(bool)
    def set_automatic(self, automatic: bool) -> None:
        if automatic == self._automatic:
            return
        self.end()
        self._automatic = automatic
        self._settings.setValue("voice/automatic", automatic)
        self.changed.emit()

    @Property(list, constant=True)
    def voices(self) -> list[str]:
        return list(VOICES)

    @Property(int, notify=changed)
    def voice(self) -> int:
        return self._voice

    @Slot(int)
    def set_voice(self, voice: int) -> None:
        """Choose this PC's voice and play a sentence in it."""

        if 0 <= voice < len(VOICES):
            self._voice = voice
            self._settings.setValue("voice/voice", voice)
            self._play_sample()

    @Property(list, constant=True)
    def gemini_voices(self) -> list[str]:
        return [name for name, _ in GEMINI_VOICES]

    @Property(int, notify=changed)
    def gemini_voice(self) -> int:
        return self._gemini_voice

    @Slot(int)
    def set_gemini_voice(self, voice: int) -> None:
        if 0 <= voice < len(GEMINI_VOICES):
            self._gemini_voice = voice
            self._settings.setValue("voice/gemini_voice", voice)
            self._play_sample()

    @Property(bool, notify=changed)
    def gemini_available(self) -> bool:
        """False without a key and in offline chat, which sends nothing."""

        return self._gemini is not None

    @Property(bool, notify=changed)
    def from_gemini(self) -> bool:
        return self._from_gemini and self._gemini is not None

    @Slot(bool)
    def set_from_gemini(self, from_gemini: bool) -> None:
        self._from_gemini = from_gemini
        self._settings.setValue("voice/from_gemini", from_gemini)
        self._play_sample()

    def use_gemini(self, gemini: GeminiVoice | None) -> None:
        self._gemini = gemini
        self.changed.emit()

    def _play_sample(self) -> None:
        self.end()
        self._set_state("speaking")
        self._speaker.say(PREVIEW.format(self.companion_name), self._voice, self._gemini_speech())

    @Property(str, notify=changed)
    def words(self) -> str:
        return self._words

    @Slot(str)
    def set_words(self, words: str) -> None:
        self._words = ", ".join(personal_words(words))
        self._settings.setValue("voice/words", self._words)
        self.changed.emit()

    def forget(self) -> None:
        """Remove the personal words, which can include other people's names."""

        self.end()
        self._words = ""
        self._settings.remove("voice/words")
        self.changed.emit()
        self.forgotten.emit()
