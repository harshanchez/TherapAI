"""Both ways of talking, with a stand-in microphone, speech model and voice."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QSettings

from therapai.desktop import conversation as module
from therapai.desktop.conversation import VoiceConversation
from therapai.desktop.listening import Listener

SPEECH = np.zeros(16_000, dtype="float32")
LAST_WORD = np.zeros(1_600, dtype="float32")


class FakeDetector:
    def hear(self, _samples: Any) -> tuple[bool, None]:
        return False, None

    def reset(self) -> None:
        pass


class FakeTranscriber:
    def __init__(self) -> None:
        self.text = "I had a long day."
        self.words: list[list[str]] = []
        self.lengths: list[int] = []
        self.wait = 0.0

    def load(self, *, with_words: bool = False) -> None:
        pass

    def unload(self) -> None:
        pass

    def transcribe(self, samples: Any, words: list[str]) -> str:
        time.sleep(self.wait)
        self.lengths.append(len(samples))
        self.words.append(words)
        return self.text


class Talk:
    """A conversation, with what it sent and said."""

    def __init__(self, voice: VoiceConversation) -> None:
        self.voice = voice
        self.sent: list[str] = []
        self.said: list[str] = []
        self.transcriber = FakeTranscriber()
        voice._transcriber = self.transcriber  # type: ignore[assignment]
        voice.transcript.connect(self._send)

    def _send(self, text: str) -> None:
        self.sent.append(text)
        self.voice.sending()

    @property
    def state(self) -> str:
        return str(self.voice.property("state"))

    def settle(self, milliseconds: int = 80) -> None:
        deadline = time.perf_counter() + milliseconds / 1000
        while time.perf_counter() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.002)

    def hold(self, seconds: float = 0.0) -> None:
        self.voice.press()
        self.voice._pressed_at -= seconds


@pytest.fixture
def talk(saved_settings: QSettings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Talk]:
    def start(listener: Listener, detector: Any = None) -> None:
        listener.stop()
        listener._detector = detector
        listener._on = True
        listener.opened.emit()

    monkeypatch.setattr(Listener, "start", start)
    monkeypatch.setattr(module, "TurnDetector", FakeDetector)
    monkeypatch.setattr(module, "ECHO_MILLISECONDS", 10)
    monkeypatch.setattr(module, "TAIL_MILLISECONDS", 10)
    voice = VoiceConversation(saved_settings)
    ready = Talk(voice)
    monkeypatch.setattr(voice._speaker, "say", lambda text, *_: ready.said.append(text))
    yield ready
    voice.close()


def test_holding_the_button_records_and_letting_go_sends(talk: Talk) -> None:
    talk.hold(seconds=1)
    assert talk.state == "listening"
    talk.voice._listener.take(SPEECH)
    talk.voice.release()
    talk.voice._listener.take(LAST_WORD)
    talk.settle()
    assert talk.transcriber.lengths == [len(SPEECH) + len(LAST_WORD)]
    assert not talk.voice._listener.on
    assert talk.sent == ["I had a long day."]


def test_a_short_press_keeps_listening_until_the_next_press(talk: Talk) -> None:
    talk.hold()
    talk.voice.release()
    assert talk.state == "listening"
    assert "Press again" in talk.voice.property("status")
    talk.voice._listener.take(SPEECH)
    talk.voice.press()
    talk.voice.release()
    talk.settle()
    assert talk.sent == ["I had a long day."]


def test_a_held_message_gets_one_spoken_reply(talk: Talk) -> None:
    talk.hold(seconds=1)
    talk.voice._listener.take(SPEECH)
    talk.voice.release()
    talk.settle()
    assert talk.state == "waiting"
    talk.voice.reply("That sounds tiring.")
    assert talk.said == ["That sounds tiring."]
    assert talk.state == "speaking"
    talk.voice._speaker.finished.emit()
    assert talk.state == "idle"
    talk.voice.reply("Not asked for by voice.")
    assert len(talk.said) == 1


def test_silence_is_not_sent(talk: Talk) -> None:
    talk.hold(seconds=1)
    talk.voice.release()
    talk.settle()
    assert talk.state == "idle"
    assert "didn't catch any words" in talk.voice.property("status")
    assert talk.sent == []


def start_automatic(talk: Talk) -> None:
    talk.voice.set_automatic(True)
    talk.voice.press()
    talk.voice.release()
    talk.settle()


def test_choosing_automatic_does_not_open_the_microphone(talk: Talk) -> None:
    talk.voice.set_automatic(True)
    talk.settle()
    assert talk.state == "idle"
    assert not talk.voice._listener.on


def test_automatic_conversation_takes_turns_by_itself(talk: Talk) -> None:
    start_automatic(talk)
    assert talk.state == "listening"
    for turn in (1, 2):
        talk.voice._listener.message.emit(SPEECH)
        assert not talk.voice._listener.on, "it was listening while it was working"
        talk.settle()
        assert len(talk.sent) == turn
        talk.voice.reply("I hear you.")
        assert talk.state == "speaking"
        assert not talk.voice._listener.on, "it would hear its own voice"
        talk.voice._speaker.finished.emit()
        assert not talk.voice._listener.on
        talk.settle(500)
        assert talk.state == "listening"


def test_pressing_while_it_speaks_takes_the_next_turn(talk: Talk) -> None:
    start_automatic(talk)
    talk.voice._listener.message.emit(SPEECH)
    talk.settle()
    talk.voice.reply("A long reply.")
    talk.voice.press()
    assert talk.state == "listening"
    talk.voice.release()
    talk.voice.press()
    assert talk.state == "idle"
    assert not talk.voice._listener.on


def test_automatic_listening_ignores_a_noise_without_words(talk: Talk) -> None:
    start_automatic(talk)
    talk.transcriber.text = ""
    talk.voice._listener.message.emit(SPEECH)
    talk.settle()
    assert talk.sent == []
    assert talk.state == "listening"


def test_a_failed_reply_goes_back_to_listening(talk: Talk) -> None:
    start_automatic(talk)
    talk.voice._listener.message.emit(SPEECH)
    talk.settle()
    talk.voice.no_reply()
    talk.settle(500)
    assert talk.state == "listening"


def test_leaving_closes_the_microphone_and_forgets_the_message(talk: Talk) -> None:
    start_automatic(talk)
    talk.transcriber.wait = 0.05
    talk.voice._listener.message.emit(SPEECH)
    talk.voice.leave()
    talk.settle(200)
    assert talk.sent == []
    assert talk.state == "idle"
    assert not talk.voice._listener.on


def test_two_quiet_minutes_end_automatic_listening(talk: Talk) -> None:
    start_automatic(talk)
    talk.voice._listener.gave_up.emit()
    assert talk.state == "idle"
    assert not talk.voice._listener.on
    assert "two quiet minutes" in talk.voice.property("status")


def test_typing_during_an_automatic_conversation_is_a_turn(talk: Talk) -> None:
    start_automatic(talk)
    talk.voice.sending()
    assert not talk.voice._listener.on
    talk.voice.reply("I read that.")
    assert talk.said == ["I read that."]


def test_a_speech_model_problem_is_explained(talk: Talk) -> None:
    def broken(_samples: Any, _words: list[str]) -> str:
        raise OSError("offline")

    talk.transcriber.transcribe = broken  # type: ignore[method-assign]
    start_automatic(talk)
    talk.voice._listener.message.emit(SPEECH)
    talk.settle()
    assert talk.state == "idle"
    assert "could not be turned into words" in talk.voice.property("status")


def test_choices_are_remembered(talk: Talk, saved_settings: QSettings) -> None:
    talk.voice.set_automatic(True)
    talk.voice.set_voice(3)
    talk.voice.set_words("Aarav,  aarav, Tanvi")
    again = VoiceConversation(saved_settings)
    assert again.property("automatic") is True
    assert again.property("voice") == 3
    assert again.property("words") == "Aarav, Tanvi"
    again.close()


def test_personal_words_reach_the_speech_model(talk: Talk) -> None:
    talk.voice.set_words("Aarav, Tanvi")
    talk.hold(seconds=1)
    talk.voice._listener.take(SPEECH)
    talk.voice.release()
    talk.settle()
    assert talk.transcriber.words == [["Aarav", "Tanvi"]]


def test_choosing_a_voice_plays_a_sample(talk: Talk) -> None:
    talk.voice.set_voice(2)
    assert talk.said == [module.PREVIEW.format("Clara")]
    talk.voice._speaker.finished.emit()
    assert talk.state == "idle"


@pytest.mark.parametrize("automatic", [False, True])
def test_leaving_also_closes_a_paused_microphone(
    talk: Talk, monkeypatch: pytest.MonkeyPatch, automatic: bool
) -> None:
    closed: list[bool] = []
    if automatic:
        start_automatic(talk)
    else:
        talk.hold(seconds=1)
        talk.voice._listener.take(SPEECH)
        talk.voice.release()
    monkeypatch.setattr(talk.voice._listener, "leave", lambda: closed.append(True))
    talk.settle()
    assert not closed
    talk.voice.leave()
    assert closed


class FakeGemini:
    resting = False

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    def speak(self, text: str, voice: str) -> Iterator[bytes]:
        self.asked.append((text, voice))
        return iter(())


@pytest.fixture
def chosen(talk: Talk, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Whether Gemini was asked to speak, for each thing said."""

    used: list[bool] = []
    monkeypatch.setattr(
        talk.voice._speaker, "say", lambda _text, _voice, gemini: used.append(gemini is not None)
    )
    return used


def spoken_reply(talk: Talk, on_this_pc: bool = False) -> None:
    talk.voice._speak_next = True
    talk.voice.reply("That sounds hard.", on_this_pc)


def test_gemini_speaks_replies_but_never_support_messages(talk: Talk, chosen: list[bool]) -> None:
    spoken_reply(talk)  # Without a key.
    talk.voice.use_gemini(FakeGemini())  # type: ignore[arg-type]
    spoken_reply(talk)
    spoken_reply(talk, on_this_pc=True)
    talk.voice.use_gemini(None)  # Offline chat.
    spoken_reply(talk)
    assert chosen == [False, True, False, False]


def test_the_choice_between_gemini_and_this_pc_is_remembered(
    talk: Talk, chosen: list[bool], saved_settings: QSettings
) -> None:
    talk.voice.use_gemini(FakeGemini())  # type: ignore[arg-type]
    talk.voice.set_gemini_voice(2)
    talk.voice.set_from_gemini(False)
    assert chosen == [True, False]
    again = VoiceConversation(saved_settings)
    again.use_gemini(FakeGemini())  # type: ignore[arg-type]
    assert again.property("from_gemini") is False
    assert again.property("gemini_voice") == 2
    again.close()


def test_a_change_of_voice_is_explained(talk: Talk) -> None:
    spoken_reply(talk)
    talk.voice._speaker.switched.emit("Gemini's voice did not answer.")
    assert talk.voice.property("status") == "Gemini's voice did not answer."
    assert talk.state == "speaking"
