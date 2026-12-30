"""Combine what a face, a voice and words show into one cautious mood guess.

Everything here is an estimate of what is visible or audible. None of it measures what a
person feels, and none of it may be used to diagnose. Positions use two lines: how pleasant
something seems (-1 low to 1 good) and how much energy it has (-1 quiet to 1 lively).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import exp, hypot, isfinite, log2
from statistics import median

# Where each label sits. These are hand-placed after Russell's circle of affect, not measured.
POSITIONS: dict[str, dict[str, tuple[float, float]]] = {
    "face": {
        "anger": (-0.65, 0.75),
        "contempt": (-0.55, 0.20),
        "disgust": (-0.70, 0.35),
        "fear": (-0.60, 0.70),
        "happiness": (0.85, 0.45),
        "neutral": (0.0, 0.0),
        "sadness": (-0.75, -0.45),
        "surprise": (0.15, 0.80),
    },
    "voice": {
        "neutral": (0.0, 0.0),
        "happy": (0.80, 0.50),
        "angry": (-0.65, 0.80),
        "sad": (-0.75, -0.50),
    },
    "words": {
        "admiration": (0.65, 0.25),
        "amusement": (0.75, 0.50),
        "anger": (-0.70, 0.75),
        "annoyance": (-0.55, 0.45),
        "approval": (0.40, 0.0),
        "caring": (0.55, -0.10),
        "confusion": (-0.25, 0.25),
        "curiosity": (0.25, 0.35),
        "desire": (0.35, 0.45),
        "disappointment": (-0.60, -0.30),
        "disapproval": (-0.50, 0.25),
        "disgust": (-0.70, 0.40),
        "embarrassment": (-0.50, 0.25),
        "excitement": (0.75, 0.80),
        "fear": (-0.65, 0.70),
        "gratitude": (0.75, 0.05),
        "grief": (-0.90, -0.45),
        "joy": (0.90, 0.50),
        "love": (0.85, 0.20),
        "nervousness": (-0.45, 0.65),
        "optimism": (0.60, 0.25),
        "pride": (0.70, 0.35),
        "realization": (0.05, 0.15),
        "relief": (0.55, -0.40),
        "remorse": (-0.65, -0.20),
        "sadness": (-0.80, -0.50),
        "surprise": (0.15, 0.80),
        "neutral": (0.0, 0.0),
    },
}
FEATURES = ("loudness_db", "pitch_hz", "pitch_spread", "pause_share")
SOURCES = tuple(POSITIONS)

# The words written around the graph.
PLACES: tuple[tuple[str, float, float], ...] = (
    ("alert", 0.08, 0.86),
    ("excited", 0.52, 0.70),
    ("cheerful", 0.78, 0.38),
    ("pleased", 0.86, 0.02),
    ("content", 0.78, -0.34),
    ("relaxed", 0.52, -0.66),
    ("calm", 0.10, -0.86),
    ("drained", -0.42, -0.74),
    ("sad", -0.75, -0.42),
    ("upset", -0.86, 0.0),
    ("frustrated", -0.76, 0.36),
    ("tense", -0.42, 0.74),
)

# How much each source counts, and how many seconds it stays relevant. What someone says
# outranks how they look or sound.
_WEIGHT = {"face": 0.30, "voice": 0.30, "words": 0.40}
_FADE = {"face": 5.0, "voice": 60.0, "words": 90.0}
_EXPIRES = {"face": 12.0, "voice": 180.0, "words": 240.0}
_VERBS = {"face": "face looks", "voice": "voice sounds", "words": "words sound"}
_MISMATCH = 0.45
_USUAL_AFTER = 3


@dataclass(frozen=True)
class Signal:
    source: str
    scores: Mapping[str, float]
    at: float = 0.0
    # Only for a voice: how much livelier it is than this person's other recordings.
    energy_shift: float = 0.0
    features: Mapping[str, float] = field(default_factory=dict)
    detail: str = ""

    @property
    def usable(self) -> dict[str, float]:
        known = POSITIONS[self.source]
        return {
            label: min(1.0, float(score))
            for label, score in self.scores.items()
            if label in known and isfinite(score) and score > 0
        }

    @property
    def position(self) -> tuple[float, float] | None:
        scores = self.usable
        total = sum(scores.values())
        if total <= 0:
            return None
        known = POSITIONS[self.source]
        pleasantness = sum(known[label][0] * score for label, score in scores.items()) / total
        energy = sum(known[label][1] * score for label, score in scores.items()) / total
        return _limit(pleasantness), _limit(energy + self.energy_shift)

    @property
    def clarity(self) -> float:
        """How much this says beyond "neutral"."""

        scores = self.usable
        total = sum(scores.values())
        if total <= 0:
            return 0.0
        shown = 1.0 - scores.get("neutral", 0.0) / total
        return max(shown, min(1.0, abs(self.energy_shift)))

    @property
    def strongest(self) -> list[tuple[str, float]]:
        return sorted(self.usable.items(), key=lambda item: -item[1])


@dataclass(frozen=True)
class Mood:
    pleasantness: float
    energy: float
    label: str
    note: str
    shares: dict[str, float]


def _limit(value: float) -> float:
    return max(-1.0, min(1.0, value))


def describe(pleasantness: float, energy: float) -> str:
    distance = hypot(pleasantness, energy)
    if distance < 0.15:
        return "even"
    word = max(
        PLACES,
        key=lambda place: (place[1] * pleasantness + place[2] * energy)
        / hypot(place[1], place[2]),
    )[0]
    return word if distance >= 0.4 else f"a little {word}"


def combine(signals: Mapping[str, Signal], now: float) -> Mood | None:
    """Weigh the signals that are still fresh, or return None when there are none."""

    weights: dict[str, float] = {}
    positions: dict[str, tuple[float, float]] = {}
    for source, signal in signals.items():
        age = max(0.0, now - signal.at)
        position = signal.position
        if position is None or age > _EXPIRES[source]:
            continue
        # A neutral reading still counts a little: it pulls the guess towards the middle.
        weights[source] = _WEIGHT[source] * exp(-age / _FADE[source]) * (0.25 + 0.75 * signal.clarity)
        positions[source] = position
    total = sum(weights.values())
    if total <= 0:
        return None
    shares = {source: weight / total for source, weight in weights.items()}
    pleasantness = sum(positions[source][0] * share for source, share in shares.items())
    energy = sum(positions[source][1] * share for source, share in shares.items())
    return Mood(
        _limit(pleasantness),
        _limit(energy),
        describe(pleasantness, energy),
        _compare(positions),
        shares,
    )


def _compare(positions: Mapping[str, tuple[float, float]]) -> str:
    if len(positions) == 1:
        return f"From your {next(iter(positions))} only."
    brightest = max(positions, key=lambda source: positions[source][0])
    lowest = min(positions, key=lambda source: positions[source][0])
    if positions[brightest][0] - positions[lowest][0] >= _MISMATCH:
        return f"Your {_VERBS[brightest]} brighter than your {_VERBS[lowest]}."
    names = [source for source in SOURCES if source in positions]
    joined = " and ".join([", ".join(names[:-1]), names[-1]])
    return f"Your {joined} agree."


def voice_signal(
    scores: Mapping[str, float],
    features: Mapping[str, float],
    earlier: Sequence[Mapping[str, float]],
    at: float,
) -> Signal:
    """Judge how a voice sounds against the same person's earlier recordings.

    Microphones and voices differ too much for loudness or pitch to mean anything alone.
    """

    if len(earlier) < _USUAL_AFTER or any(name not in features for name in FEATURES):
        return Signal("voice", scores, at, features=features, detail="Still learning your usual voice")
    usual = {name: median(item[name] for item in earlier) for name in FEATURES}
    louder = (features["loudness_db"] - usual["loudness_db"]) / 8.0
    higher = 0.0
    if features["pitch_hz"] > 0 and usual["pitch_hz"] > 0:
        higher = 12 * log2(features["pitch_hz"] / usual["pitch_hz"]) / 4.0
    varied = (features["pitch_spread"] - usual["pitch_spread"]) / 2.0
    fluent = (usual["pause_share"] - features["pause_share"]) / 0.25
    changes = [_limit(change) for change in (louder, higher, varied, fluent)]
    names = (
        ("louder", "quieter"),
        ("higher", "lower"),
        ("more varied", "flatter"),
        ("with fewer pauses", "with more pauses"),
    )
    heard = [up if change > 0 else down for change, (up, down) in zip(changes, names, strict=True) if abs(change) >= 0.4]
    if heard:
        joined = " and ".join(part for part in (", ".join(heard[:-1]), heard[-1]) if part)
        detail = f"{joined[0].upper()}{joined[1:]} than usual"
    else:
        detail = "Much like your usual voice"
    return Signal("voice", scores, at, 0.7 * sum(changes) / len(changes), features, detail)


COLUMNS: tuple[str, ...] = (
    "time",
    "changed",
    *(f"{source}_{label}" for source in SOURCES for label in POSITIONS[source]),
    *(f"voice_{name}" for name in FEATURES),
    "voice_energy_shift",
    *(f"{source}_share" for source in SOURCES),
    "pleasantness",
    "energy",
    "label",
)


class MoodMatrix:
    """One row per moment, one column per reading. It lives in memory only."""

    def __init__(self, limit: int = 1_800) -> None:
        self.rows: deque[tuple[float | str | None, ...]] = deque(maxlen=limit)

    def add(self, at: float, changed: str, signals: Mapping[str, Signal], mood: Mood) -> None:
        cells: list[float | str | None] = [at, changed]
        for source in SOURCES:
            signal = signals.get(source)
            scores = signal.usable if signal and source in mood.shares else None
            for label in POSITIONS[source]:
                cells.append(None if scores is None else scores.get(label, 0.0))
        voice = signals.get("voice") if "voice" in mood.shares else None
        cells.extend(voice.features.get(name) if voice else None for name in FEATURES)
        cells.append(voice.energy_shift if voice else None)
        cells.extend(mood.shares.get(source, 0.0) for source in SOURCES)
        cells.extend((mood.pleasantness, mood.energy, mood.label))
        self.rows.append(tuple(cells))

    def clear(self) -> None:
        self.rows.clear()
