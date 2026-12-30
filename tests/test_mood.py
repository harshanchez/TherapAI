from __future__ import annotations

import pytest

from therapai.domain.mood import (
    COLUMNS,
    PLACES,
    MoodMatrix,
    Signal,
    combine,
    describe,
    voice_signal,
)

HAPPY_FACE = Signal("face", {"happiness": 0.9, "neutral": 0.1})
SAD_VOICE = Signal("voice", {"sad": 0.8, "neutral": 0.2})


def test_nothing_is_guessed_without_a_signal() -> None:
    assert combine({}, now=0.0) is None


def test_one_signal_lands_in_the_matching_quarter() -> None:
    happy = combine({"face": HAPPY_FACE}, now=0.0)
    low = combine({"voice": SAD_VOICE}, now=0.0)
    assert happy is not None and low is not None
    assert happy.pleasantness > 0.4 and happy.energy > 0
    assert low.pleasantness < -0.3 and low.energy < 0


def test_a_low_voice_under_a_smile_is_pointed_out() -> None:
    mood = combine({"face": HAPPY_FACE, "voice": SAD_VOICE}, now=0.0)
    assert mood is not None
    assert mood.note == "Your face looks brighter than your voice sounds."


def test_agreeing_signals_are_not_called_a_mismatch() -> None:
    happy_words = Signal("words", {"joy": 0.9, "neutral": 0.05})
    mood = combine({"face": HAPPY_FACE, "words": happy_words}, now=0.0)
    assert mood is not None
    assert mood.note == "Your face and words agree."


def test_old_signals_fade_and_then_stop_counting() -> None:
    signals = {"face": HAPPY_FACE, "voice": SAD_VOICE}
    assert combine(signals, now=0.0).shares["face"] > 0.3  # type: ignore[union-attr]
    later = combine(signals, now=20.0)
    assert later is not None
    assert "face" not in later.shares
    assert combine(signals, now=1_000.0) is None


def test_flat_words_hardly_move_the_guess() -> None:
    flat = Signal("words", {"neutral": 0.96, "approval": 0.02})
    mood = combine({"face": HAPPY_FACE, "words": flat}, now=0.0)
    assert mood is not None
    assert mood.shares["face"] > mood.shares["words"]


def test_unknown_labels_and_broken_scores_are_ignored() -> None:
    odd = Signal("face", {"happiness": 0.8, "made-up": 5.0, "sadness": float("nan")})
    mood = combine({"face": odd}, now=0.0)
    assert mood is not None
    assert -1 <= mood.pleasantness <= 1 and -1 <= mood.energy <= 1
    assert combine({"face": Signal("face", {"made-up": 1.0})}, now=0.0) is None


def test_description_grows_with_distance_from_the_middle() -> None:
    assert describe(0.02, -0.03) == "even"
    assert describe(0.25, 0.12).startswith("a little ")
    assert describe(-0.75, -0.45) == "sad"


def test_every_word_on_the_graph_describes_its_own_place() -> None:
    for word, pleasantness, energy in PLACES:
        assert describe(pleasantness, energy) == word


def test_voice_needs_a_few_recordings_before_it_knows_what_is_usual() -> None:
    scores = {"neutral": 1.0}
    usual = {"loudness_db": -30.0, "pitch_hz": 180.0, "pitch_spread": 3.0, "pause_share": 0.2}
    quiet = {"loudness_db": -40.0, "pitch_hz": 160.0, "pitch_spread": 1.0, "pause_share": 0.45}
    first = voice_signal(scores, quiet, [usual], at=0.0)
    known = voice_signal(scores, quiet, [usual] * 3, at=0.0)
    assert first.energy_shift == 0
    assert known.energy_shift < -0.4
    assert known.detail == "Quieter, lower, flatter and with more pauses than usual"


def test_matrix_keeps_every_reading_of_a_moment_and_stays_bounded() -> None:
    matrix = MoodMatrix(limit=3)
    signals = {"face": HAPPY_FACE, "voice": SAD_VOICE}
    mood = combine(signals, now=0.0)
    assert mood is not None
    for moment in range(5):
        matrix.add(float(moment), "face", signals, mood)
    assert len(matrix.rows) == 3
    row = dict(zip(COLUMNS, matrix.rows[-1], strict=True))
    assert row["time"] == 4.0
    assert row["face_happiness"] == pytest.approx(0.9)
    assert row["voice_sad"] == pytest.approx(0.8)
    assert row["words_joy"] is None
    assert row["pleasantness"] == mood.pleasantness
    assert len(COLUMNS) > 45
    matrix.clear()
    assert not matrix.rows
