from __future__ import annotations

import time
from typing import Any

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication

from therapai.desktop.speaking import LONGEST_PIECE, Speaker, sentences, speakable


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
