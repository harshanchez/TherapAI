from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication

from therapai.desktop.speaking import (
    LONGEST_PIECE,
    VOICE_RATE,
    Speaker,
    even_pieces,
    sentences,
    speakable,
)
from therapai.providers.speech import SPEECH_RATE, VoiceUnavailable


@pytest.mark.parametrize(
    ("written", "spoken"),
    [
        ("Call Tele-MANAS on 14416.", "Call Tele-MANAS on one four four one six."),
        ("If you are in danger, call 112 now.", "If you are in danger, call one one two now."),
        ("Call or text 988.", "Call or text nine eight eight."),
        ("Call 1-800-273-8255 now.", "Call one eight zero zero two seven three eight two five five now."),
        ("Try a 5-minute walk at 7:30 pm.", "Try a 5-minute walk at 7:30 pm."),
        ("It was 2024 and I had 250 emails.", "It was 2024 and I had 250 emails."),
        ("It cost $1,250.50 in all.", "It cost $1,250.50 in all."),
        ("**Breathe** in, *slowly*. 🌿", "Breathe in, slowly."),
        ("- Rest\n- Drink water", "Rest\nDrink water"),
        ("See [this page](https://example.org/a).", "See this page."),
    ],
)
def test_replies_are_prepared_for_reading_aloud(written: str, spoken: str) -> None:
    assert speakable(written) == spoken


def test_no_word_or_number_is_lost_when_a_reply_is_split() -> None:
    reply = (
        "I'm glad you told me, and that's a lot to carry. "
        + "It has been a long week, and there were many small things in it, " * 6
        + "and you kept going. Would you like to rest?\nCall 988 if you need to."
    )
    pieces = sentences(reply)
    assert " ".join(pieces).split() == speakable(reply).split()
    assert max(map(len, pieces)) <= LONGEST_PIECE + 1


def test_the_crisis_message_is_read_out_in_full() -> None:
    from therapai.domain import safety

    text = next(
        value for value in vars(safety).values()
        if isinstance(value, str) and "local emergency number" in value
    )
    assert " ".join(sentences(text)).split() == speakable(text).split()


def settle(milliseconds: int = 200) -> None:
    deadline = time.perf_counter() + milliseconds / 1000
    while time.perf_counter() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.002)


class FakeMaker:
    def __init__(self) -> None:
        self.made: list[tuple[str, int]] = []
        self.wait = 0.0

    def make(self, text: str, voice: int) -> tuple[Any, int]:
        time.sleep(self.wait)
        self.made.append((text, voice))
        return np.zeros(1_600, "float32"), 16_000

    def unload(self) -> None:
        pass


def test_missing_speakers_are_explained() -> None:
    speaker = Speaker()
    speaker._maker = FakeMaker()  # type: ignore[assignment]
    problems: list[str] = []
    speaker.failed.connect(problems.append)
    speaker.say("Hello there.", 2)
    settle()
    assert problems == ["No speakers were found. The reply is on screen."]
    speaker.close()


def test_a_missing_voice_is_explained() -> None:
    speaker = Speaker()  # Models cannot be opened in tests.
    problems: list[str] = []
    speaker.failed.connect(problems.append)
    speaker.say("Hello there.")
    settle()
    assert problems == ["The reply could not be read aloud. It is on screen."]
    speaker.close()


def test_stopping_drops_the_rest_of_the_reply() -> None:
    speaker, maker = Speaker(), FakeMaker()
    maker.wait = 0.05
    speaker._maker = maker  # type: ignore[assignment]
    problems: list[str] = []
    speaker.failed.connect(problems.append)
    speaker.say("One. Two. Three. Four. Five.")
    time.sleep(0.07)
    speaker.stop()
    settle(400)
    assert len(maker.made) < 5
    assert not problems, "a stopped reply was still about to play"
    speaker.close()


def test_a_reply_with_nothing_to_say_finishes_at_once() -> None:
    speaker = Speaker()
    done: list[bool] = []
    speaker.finished.connect(lambda: done.append(True))
    speaker.say("🌿")
    assert done
    speaker.close()


def spoken_tone(seconds: float = 1.0) -> bytes:
    moments = np.arange(int(seconds * SPEECH_RATE)) / SPEECH_RATE
    return (np.sin(2 * np.pi * 440 * moments) * 16_384).astype("<i2").tobytes()


@pytest.mark.parametrize("size", [777, 2_400, 48_000])
def test_gemini_sound_is_joined_without_clicks_or_gaps(size: int) -> None:
    sound = spoken_tone()
    pieces = list(even_pieces(sound[at : at + size] for at in range(0, len(sound), size)))
    whole = np.concatenate(pieces)
    expected = 0.5 * np.sin(2 * np.pi * 440 * np.arange(len(whole)) / VOICE_RATE)
    assert abs(len(whole) - VOICE_RATE) <= 2
    assert np.abs(whole - expected)[100:-100].max() < 0.002
    # The player reads loudness in steps of a twentieth of a second.
    assert all(len(piece) % (VOICE_RATE // 20) == 0 for piece in pieces[:-1])


class Playing:
    """A speaker whose sound is collected instead of played."""

    def __init__(self) -> None:
        self.speaker, self.maker = Speaker(), FakeMaker()
        self.speaker._maker = self.maker  # type: ignore[assignment]
        self.pieces: list[tuple[int, bool]] = []
        self.problems: list[str] = []
        self.switches: list[str] = []
        self.speaker._made.disconnect()
        self.speaker._made.connect(
            lambda _round, samples, _rate, last: self.pieces.append((len(samples), last))
        )
        self.speaker.failed.connect(self.problems.append)
        self.speaker.switched.connect(self.switches.append)


@pytest.fixture
def playing() -> Iterator[Playing]:
    ready = Playing()
    yield ready
    ready.speaker.close()


def test_gemini_speaks_the_whole_reply_in_one_request(playing: Playing) -> None:
    asked: list[str] = []

    def gemini(text: str) -> Iterator[bytes]:
        asked.append(text)
        yield spoken_tone()

    playing.speaker.say("**One.** Two.\nThree.", 0, gemini)
    settle()
    assert asked == ["One. Two. Three."]
    assert not playing.maker.made
    assert [last for _, last in playing.pieces] == [False] * (len(playing.pieces) - 1) + [True]


def test_this_pc_speaks_when_gemini_cannot(playing: Playing) -> None:
    def gemini(_text: str) -> Iterator[bytes]:
        yield spoken_tone(0.1)  # Too little to have been heard.
        raise VoiceUnavailable("Gemini's voice did not answer.")

    playing.speaker.say("One. Two.", 3, gemini)
    settle()
    assert playing.maker.made == [("One.", 3), ("Two.", 3)]
    assert playing.switches == ["Gemini's voice did not answer. This PC's voice is speaking instead."]
    assert not playing.problems


def test_a_voice_lost_halfway_does_not_start_over(playing: Playing) -> None:
    def gemini(_text: str) -> Iterator[bytes]:
        yield spoken_tone(2)
        raise VoiceUnavailable("Gemini's voice did not answer.")

    playing.speaker.say("One. Two.", 0, gemini)
    settle()
    assert playing.pieces
    assert not playing.maker.made
    assert playing.problems == ["The reply could not be read aloud. It is on screen."]


def test_interrupting_gemini_closes_the_request(playing: Playing) -> None:
    closed: list[bool] = []

    def gemini(_text: str) -> Iterator[bytes]:
        try:
            while True:
                time.sleep(0.01)
                yield spoken_tone(0.2)
        finally:
            closed.append(True)

    playing.speaker.say("One.", 0, gemini)
    settle(60)
    playing.speaker.stop()
    settle(100)
    assert closed
    assert not playing.problems
