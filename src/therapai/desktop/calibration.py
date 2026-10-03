"""Bounded, opt-in personal calibration for visible-expression scores."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from threading import RLock

from therapai.domain.models import VISIBLE_EXPRESSION_LABELS

EXPRESSION_LABELS = VISIBLE_EXPRESSION_LABELS
LABEL_ALIASES = {
    "angry": "anger",
    "ecstatic": "happiness",
    "happy": "happiness",
    "sad": "sadness",
}


def canonical_expression_label(label: str) -> str:
    normalized = label.strip().casefold()
    return LABEL_ALIASES.get(normalized, normalized)


@dataclass(frozen=True)
class CalibrationResult:
    scores: dict[str, float]
    source_label: str
    applied: bool
    examples: int
    strength: float


class PersonalExpressionCalibrator:
    """Blend local corrections into scores without modifying model weights."""

    def __init__(self, *, minimum_examples: int = 3, maximum_strength: float = 0.60) -> None:
        if minimum_examples < 1:
            raise ValueError("minimum_examples must be positive")
        if not 0 < maximum_strength < 1:
            raise ValueError("maximum_strength must be between zero and one")
        self._minimum_examples = minimum_examples
        self._maximum_strength = maximum_strength
        self._enabled = False
        self._examples: dict[str, tuple[str, ...]] = {}
        self._lock = RLock()

    def configure(self, *, enabled: bool, examples: Iterable[tuple[str, str]]) -> None:
        grouped: dict[str, list[str]] = defaultdict(list)
        for source, corrected in examples:
            canonical_source = canonical_expression_label(source)
            canonical_corrected = canonical_expression_label(corrected)
            if (
                canonical_source in EXPRESSION_LABELS
                and canonical_corrected in EXPRESSION_LABELS
            ):
                grouped[canonical_source].append(canonical_corrected)
        with self._lock:
            self._enabled = bool(enabled)
            self._examples = {
                source: tuple(corrections) for source, corrections in grouped.items()
            }

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def example_count(self) -> int:
        with self._lock:
            return sum(len(examples) for examples in self._examples.values())

    @property
    def calibrated_source_count(self) -> int:
        with self._lock:
            return sum(
                len(examples) >= self._minimum_examples
                for examples in self._examples.values()
            )

    def apply(self, scores: Mapping[str, float]) -> CalibrationResult:
        normalized: dict[str, float] = {}
        for label, value in scores.items():
            canonical = canonical_expression_label(str(label))
            if canonical not in EXPRESSION_LABELS:
                continue
            normalized[canonical] = normalized.get(canonical, 0.0) + max(0.0, float(value))
        total = sum(normalized.values())
        if total <= 0:
            return CalibrationResult({}, "", False, 0, 0.0)
        normalized = {label: value / total for label, value in normalized.items()}
        source = max(normalized, key=normalized.get)  # type: ignore[arg-type]
        with self._lock:
            enabled = self._enabled
            examples = self._examples.get(source, ())
        if not enabled or len(examples) < self._minimum_examples:
            return CalibrationResult(normalized, source, False, len(examples), 0.0)

        distribution = Counter(examples)
        example_count = len(examples)
        strength = min(
            self._maximum_strength,
            0.25 + 0.05 * (example_count - self._minimum_examples),
        )
        calibrated = {
            label: (1.0 - strength) * normalized.get(label, 0.0)
            + strength * (distribution.get(label, 0) / example_count)
            for label in EXPRESSION_LABELS
        }
        calibrated_total = sum(calibrated.values())
        calibrated = {
            label: value / calibrated_total
            for label, value in calibrated.items()
            if value > 0
        }
        return CalibrationResult(
            calibrated,
            source,
            True,
            example_count,
            strength,
        )
