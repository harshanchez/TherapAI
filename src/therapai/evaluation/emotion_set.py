"""Manifest-driven, offline evaluation for visible-expression observations.

The evaluator deliberately labels *posed visible expressions*, not a participant's
internal emotional state. Raw images remain in a git-ignored local directory; JSON
reports contain pseudonymous identifiers and measurements, never image paths.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import ceil
from pathlib import Path, PurePosixPath
from statistics import fmean
from time import perf_counter, process_time
from typing import Protocol

from therapai.desktop.emotion import EmotionReading

EXPRESSIONS = (
    "anger",
    "contempt",
    "disgust",
    "fear",
    "happiness",
    "neutral",
    "sadness",
    "surprise",
)
LIGHTING = ("normal", "dim", "bright", "side", "backlit")
EYEWEAR = ("none", "clear_glasses")
ANGLES = ("front", "left", "right", "up", "down")
DISTANCES = ("near", "normal", "far")
STATUSES = ("pending", "ready", "excluded")
CONSENT_VALUES = ("yes", "no")
IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".webp"}
MANIFEST_COLUMNS = (
    "sample_id",
    "subject_id",
    "sequence_id",
    "frame_index",
    "image_path",
    "target_expression",
    "lighting",
    "eyewear",
    "angle",
    "distance",
    "status",
    "consent",
    "source",
    "notes",
)
_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")


class ManifestValidationError(ValueError):
    """Raised when evaluation data is unsafe, ambiguous, or incomplete."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        super().__init__("\n".join(self.errors))


@dataclass(frozen=True)
class EvaluationSample:
    sample_id: str
    subject_id: str
    sequence_id: str
    frame_index: int
    image_path: str
    target_expression: str
    lighting: str
    eyewear: str
    angle: str
    distance: str
    status: str
    consent: str
    source: str
    notes: str = ""

    @property
    def conditions(self) -> dict[str, str]:
        return {
            "lighting": self.lighting,
            "eyewear": self.eyewear,
            "angle": self.angle,
            "distance": self.distance,
        }

    @property
    def ready(self) -> bool:
        return self.status == "ready" and self.consent == "yes"


@dataclass(frozen=True)
class FrameResult:
    sample_id: str
    subject_id: str
    sequence_id: str
    frame_index: int
    target_expression: str
    lighting: str
    eyewear: str
    angle: str
    distance: str
    prediction: str
    stable: bool
    decision_state: str
    confidence: float
    quality_score: float
    quality_reason: str
    valence: float | None
    arousal: float | None
    model_version: str
    inference_error: str = ""


class EmotionAnalyzerProtocol(Protocol):
    """The small analyzer surface needed by the batch runner."""

    def reset_temporal_state(self) -> None: ...

    def analyze_file(self, image_path: str) -> EmotionReading: ...


class BenchmarkAnalyzerProtocol(EmotionAnalyzerProtocol, Protocol):
    """Analyzer lifecycle used for a fair, warmed model benchmark."""

    def prepare(self) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class ModelBenchmark:
    status: str
    error: str
    results: list[FrameResult]
    performance: dict[str, int | float | None]


@dataclass(frozen=True)
class FineTuningPolicy:
    """Minimum evidence required before custom training is worth human review."""

    minimum_subjects: int = 5
    minimum_sequences: int = 80
    minimum_measured_frames: int = 300
    minimum_sequences_per_expression: int = 5
    minimum_decision_coverage: float = 0.65
    maximum_quality_rejection_rate: float = 0.20
    maximum_inference_error_rate: float = 0.02
    minimum_residual_stable_errors: int = 25
    minimum_residual_error_rate: float = 0.10
    minimum_systematic_confusion_errors: int = 8
    minimum_systematic_confusion_subjects: int = 3
    minimum_systematic_confusion_rate: float = 0.15


class _TimedAnalyzer:
    def __init__(self, analyzer: EmotionAnalyzerProtocol) -> None:
        self._analyzer = analyzer
        self.latencies_ms: list[float] = []

    def reset_temporal_state(self) -> None:
        self._analyzer.reset_temporal_state()

    def analyze_file(self, image_path: str) -> EmotionReading:
        started = perf_counter()
        try:
            return self._analyzer.analyze_file(image_path)
        finally:
            self.latencies_ms.append((perf_counter() - started) * 1000.0)


def _clean(value: object) -> str:
    return str(value or "").strip()


def _choice(
    value: object,
    *,
    field: str,
    allowed: Sequence[str],
    row_number: int,
    errors: list[str],
) -> str:
    normalized = _clean(value).casefold()
    if normalized not in allowed:
        errors.append(
            f"row {row_number}: {field} must be one of {', '.join(allowed)}; got {value!r}"
        )
    return normalized


def _identifier(
    value: object, *, field: str, row_number: int, errors: list[str]
) -> str:
    cleaned = _clean(value)
    if not _SAFE_IDENTIFIER.fullmatch(cleaned):
        errors.append(
            f"row {row_number}: {field} must be a short pseudonymous identifier using letters, numbers, '.', '_' or '-'"
        )
    return cleaned


def _safe_relative_image_path(
    value: object, *, row_number: int, errors: list[str]
) -> str:
    cleaned = _clean(value).replace("\\", "/")
    path = PurePosixPath(cleaned)
    if not cleaned or path.is_absolute() or ".." in path.parts:
        errors.append(
            f"row {row_number}: image_path must be a relative path inside the evaluation directory"
        )
    if path.suffix.casefold() not in IMAGE_SUFFIXES:
        errors.append(
            f"row {row_number}: image_path must end in {', '.join(sorted(IMAGE_SUFFIXES))}"
        )
    return path.as_posix()


def _parse_row(row: dict[str, str], row_number: int, errors: list[str]) -> EvaluationSample:
    try:
        frame_index = int(_clean(row.get("frame_index")))
        if frame_index < 0:
            raise ValueError
    except ValueError:
        errors.append(f"row {row_number}: frame_index must be a non-negative integer")
        frame_index = 0

    source = _clean(row.get("source"))
    if not source:
        errors.append(f"row {row_number}: source is required for provenance")

    return EvaluationSample(
        sample_id=_identifier(
            row.get("sample_id"), field="sample_id", row_number=row_number, errors=errors
        ),
        subject_id=_identifier(
            row.get("subject_id"), field="subject_id", row_number=row_number, errors=errors
        ),
        sequence_id=_identifier(
            row.get("sequence_id"), field="sequence_id", row_number=row_number, errors=errors
        ),
        frame_index=frame_index,
        image_path=_safe_relative_image_path(
            row.get("image_path"), row_number=row_number, errors=errors
        ),
        target_expression=_choice(
            row.get("target_expression"),
            field="target_expression",
            allowed=EXPRESSIONS,
            row_number=row_number,
            errors=errors,
        ),
        lighting=_choice(
            row.get("lighting"),
            field="lighting",
            allowed=LIGHTING,
            row_number=row_number,
            errors=errors,
        ),
        eyewear=_choice(
            row.get("eyewear"),
            field="eyewear",
            allowed=EYEWEAR,
            row_number=row_number,
            errors=errors,
        ),
        angle=_choice(
            row.get("angle"),
            field="angle",
            allowed=ANGLES,
            row_number=row_number,
            errors=errors,
        ),
        distance=_choice(
            row.get("distance"),
            field="distance",
            allowed=DISTANCES,
            row_number=row_number,
            errors=errors,
        ),
        status=_choice(
            row.get("status"),
            field="status",
            allowed=STATUSES,
            row_number=row_number,
            errors=errors,
        ),
        consent=_choice(
            row.get("consent"),
            field="consent",
            allowed=CONSENT_VALUES,
            row_number=row_number,
            errors=errors,
        ),
        source=source,
        notes=_clean(row.get("notes")),
    )


def load_manifest(
    manifest_path: str | Path, *, require_images: bool = False
) -> list[EvaluationSample]:
    """Load and validate a manifest without allowing paths outside its directory."""

    manifest = Path(manifest_path).resolve()
    if not manifest.is_file():
        raise ManifestValidationError([f"manifest does not exist: {manifest}"])

    errors: list[str] = []
    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in MANIFEST_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise ManifestValidationError(
                [f"manifest is missing columns: {', '.join(missing)}"]
            )
        samples = [_parse_row(row, index, errors) for index, row in enumerate(reader, start=2)]

    seen_samples: set[str] = set()
    seen_frames: set[tuple[str, int]] = set()
    sequence_signatures: dict[str, tuple[str, ...]] = {}
    manifest_root = manifest.parent
    for sample in samples:
        if sample.sample_id in seen_samples:
            errors.append(f"duplicate sample_id: {sample.sample_id}")
        seen_samples.add(sample.sample_id)
        frame_key = (sample.sequence_id, sample.frame_index)
        if frame_key in seen_frames:
            errors.append(
                f"duplicate frame_index {sample.frame_index} in sequence {sample.sequence_id}"
            )
        seen_frames.add(frame_key)
        signature = (
            sample.subject_id,
            sample.target_expression,
            sample.lighting,
            sample.eyewear,
            sample.angle,
            sample.distance,
        )
        previous = sequence_signatures.setdefault(sample.sequence_id, signature)
        if previous != signature:
            errors.append(
                f"sequence {sample.sequence_id} mixes subjects, targets, or capture conditions"
            )
        if sample.status == "ready" and sample.consent != "yes":
            errors.append(
                f"sample {sample.sample_id} is ready but consent is not recorded as yes"
            )
        if require_images and sample.ready:
            candidate = (manifest_root / sample.image_path).resolve()
            try:
                candidate.relative_to(manifest_root)
            except ValueError:
                errors.append(f"sample {sample.sample_id} resolves outside the evaluation directory")
            else:
                if not candidate.is_file():
                    errors.append(f"sample {sample.sample_id} image is missing")

    if not samples:
        errors.append("manifest has no sample rows")
    if errors:
        raise ManifestValidationError(errors)
    return samples


def _scenario_key(
    expression: str, lighting: str, eyewear: str, angle: str, distance: str
) -> tuple[str, str, str, str, str]:
    return expression, lighting, eyewear, angle, distance


def _scenarios(profile: str) -> list[tuple[str, str, str, str, str]]:
    baseline = [_scenario_key(label, "normal", "none", "front", "normal") for label in EXPRESSIONS]
    if profile == "smoke":
        variations: list[tuple[str, str, str, str, str]] = []
        for index, lighting in enumerate(LIGHTING[1:]):
            variations.append(_scenario_key(EXPRESSIONS[index], lighting, "none", "front", "normal"))
        variations.append(_scenario_key("neutral", "normal", "clear_glasses", "front", "normal"))
        for index, angle in enumerate(ANGLES[1:]):
            variations.append(_scenario_key(EXPRESSIONS[index + 4], "normal", "none", angle, "normal"))
        variations.extend(
            [
                _scenario_key("happiness", "normal", "none", "front", "near"),
                _scenario_key("sadness", "normal", "none", "front", "far"),
            ]
        )
        return baseline + variations
    if profile == "core":
        scenarios = list(baseline)
        scenarios.extend(
            _scenario_key(label, lighting, "none", "front", "normal")
            for lighting in LIGHTING[1:]
            for label in EXPRESSIONS
        )
        scenarios.extend(
            _scenario_key(label, "normal", "clear_glasses", "front", "normal")
            for label in EXPRESSIONS
        )
        scenarios.extend(
            _scenario_key(label, "normal", "none", angle, "normal")
            for angle in ANGLES[1:]
            for label in EXPRESSIONS
        )
        scenarios.extend(
            _scenario_key(label, "normal", "none", "front", distance)
            for distance in ("near", "far")
            for label in EXPRESSIONS
        )
        return scenarios
    if profile == "full":
        return [
            _scenario_key(expression, lighting, eyewear, angle, distance)
            for expression in EXPRESSIONS
            for lighting in LIGHTING
            for eyewear in EYEWEAR
            for angle in ANGLES
            for distance in DISTANCES
        ]
    raise ValueError(f"unknown profile: {profile}")


def scaffold_evaluation_set(
    root: str | Path,
    *,
    profile: str = "core",
    subject_id: str = "participant-001",
    frames_per_sequence: int = 5,
) -> Path:
    """Create a pending, balanced shot list without creating or assuming consent."""

    if not _SAFE_IDENTIFIER.fullmatch(subject_id):
        raise ValueError("subject_id must be a pseudonymous safe identifier")
    if frames_per_sequence < 3:
        raise ValueError("frames_per_sequence must be at least 3 for temporal smoothing")
    root_path = Path(root).resolve()
    root_path.mkdir(parents=True, exist_ok=True)
    manifest_path = root_path / "manifest.csv"
    if manifest_path.exists():
        raise FileExistsError(f"refusing to overwrite existing manifest: {manifest_path}")

    rows: list[dict[str, object]] = []
    for sequence_number, scenario in enumerate(_scenarios(profile), start=1):
        expression, lighting, eyewear, angle, distance = scenario
        sequence_id = f"seq-{sequence_number:04d}"
        sequence_dir = root_path / "images" / subject_id / sequence_id
        sequence_dir.mkdir(parents=True, exist_ok=True)
        for frame_index in range(frames_per_sequence):
            sample_id = f"{sequence_id}-frame-{frame_index:02d}"
            rows.append(
                {
                    "sample_id": sample_id,
                    "subject_id": subject_id,
                    "sequence_id": sequence_id,
                    "frame_index": frame_index,
                    "image_path": f"images/{subject_id}/{sequence_id}/{sample_id}.jpg",
                    "target_expression": expression,
                    "lighting": lighting,
                    "eyewear": eyewear,
                    "angle": angle,
                    "distance": distance,
                    "status": "pending",
                    "consent": "no",
                    "source": "self_capture",
                    "notes": "",
                }
            )
    with manifest_path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)  # type: ignore[arg-type]
    return manifest_path


def coverage_audit(samples: Sequence[EvaluationSample]) -> dict[str, object]:
    """Describe manifest coverage without treating pending data as measured results."""

    ready = [sample for sample in samples if sample.ready]
    sequences = {sample.sequence_id for sample in samples}
    ready_sequences = {sample.sequence_id for sample in ready}
    return {
        "samples": len(samples),
        "sequences": len(sequences),
        "ready_samples": len(ready),
        "ready_sequences": len(ready_sequences),
        "subjects": len({sample.subject_id for sample in samples}),
        "status_counts": dict(sorted(Counter(sample.status for sample in samples).items())),
        "coverage": {
            "target_expression": _coverage_values(samples, "target_expression", EXPRESSIONS),
            "lighting": _coverage_values(samples, "lighting", LIGHTING),
            "eyewear": _coverage_values(samples, "eyewear", EYEWEAR),
            "angle": _coverage_values(samples, "angle", ANGLES),
            "distance": _coverage_values(samples, "distance", DISTANCES),
        },
    }


def _coverage_values(
    samples: Sequence[EvaluationSample], field: str, values: Sequence[str]
) -> dict[str, int]:
    counts = Counter(getattr(sample, field) for sample in samples)
    return {value: counts.get(value, 0) for value in values}


def _reading_result(sample: EvaluationSample, reading: EmotionReading) -> FrameResult:
    prediction = reading.label.strip().casefold()
    if not reading.stable or prediction not in EXPRESSIONS:
        prediction = "unknown"
    return FrameResult(
        sample_id=sample.sample_id,
        subject_id=sample.subject_id,
        sequence_id=sample.sequence_id,
        frame_index=sample.frame_index,
        target_expression=sample.target_expression,
        lighting=sample.lighting,
        eyewear=sample.eyewear,
        angle=sample.angle,
        distance=sample.distance,
        prediction=prediction,
        stable=reading.stable,
        decision_state=reading.decision_state,
        confidence=float(reading.confidence),
        quality_score=float(reading.quality_score),
        quality_reason=reading.quality_reason,
        valence=reading.valence,
        arousal=reading.arousal,
        model_version=reading.model_version,
    )


def evaluate_samples(
    manifest_path: str | Path,
    samples: Sequence[EvaluationSample],
    *,
    analyzer: EmotionAnalyzerProtocol,
) -> list[FrameResult]:
    """Evaluate ready sequences in order and reset temporal state per sequence."""

    root = Path(manifest_path).resolve().parent
    grouped: dict[str, list[EvaluationSample]] = defaultdict(list)
    for sample in samples:
        if sample.ready:
            grouped[sample.sequence_id].append(sample)
    if not grouped:
        raise ManifestValidationError(
            ["no ready, consented samples; capture images and mark status=ready, consent=yes"]
        )

    results: list[FrameResult] = []
    for sequence_id in sorted(grouped):
        analyzer.reset_temporal_state()
        for sample in sorted(grouped[sequence_id], key=lambda item: item.frame_index):
            try:
                reading = analyzer.analyze_file(str(root / sample.image_path))
                results.append(_reading_result(sample, reading))
            except Exception as exc:  # Keep the batch useful and report the failure safely.
                results.append(
                    FrameResult(
                        sample_id=sample.sample_id,
                        subject_id=sample.subject_id,
                        sequence_id=sample.sequence_id,
                        frame_index=sample.frame_index,
                        target_expression=sample.target_expression,
                        lighting=sample.lighting,
                        eyewear=sample.eyewear,
                        angle=sample.angle,
                        distance=sample.distance,
                        prediction="unknown",
                        stable=False,
                        decision_state="inference_error",
                        confidence=0.0,
                        quality_score=0.0,
                        quality_reason="Inference failed.",
                        valence=None,
                        arousal=None,
                        model_version="unavailable",
                        # Avoid copying local paths or biometric file names into reports.
                        inference_error=type(exc).__name__,
                    )
                )
    return results


def _safe_ratio(numerator: int | float, denominator: int | float) -> float | None:
    return float(numerator / denominator) if denominator else None


def _macro_f1(results: Sequence[FrameResult]) -> float | None:
    stable = [result for result in results if result.stable]
    labels = sorted({result.target_expression for result in results})
    if not stable or not labels:
        return None
    scores: list[float] = []
    for label in labels:
        true_positive = sum(
            result.target_expression == label and result.prediction == label for result in stable
        )
        false_positive = sum(
            result.target_expression != label and result.prediction == label for result in stable
        )
        false_negative = sum(
            result.target_expression == label and result.prediction != label for result in stable
        )
        denominator = 2 * true_positive + false_positive + false_negative
        scores.append((2 * true_positive / denominator) if denominator else 0.0)
    return fmean(scores)


def _metrics(results: Sequence[FrameResult], *, detailed: bool = True) -> dict[str, object]:
    stable = [result for result in results if result.stable]
    correct = [result for result in stable if result.prediction == result.target_expression]
    sequence_groups: dict[str, list[FrameResult]] = defaultdict(list)
    for result in results:
        sequence_groups[result.sequence_id].append(result)
    final_predictions: list[FrameResult] = []
    for sequence in sequence_groups.values():
        stable_sequence = [result for result in sequence if result.stable]
        if stable_sequence:
            final_predictions.append(max(stable_sequence, key=lambda item: item.frame_index))
    final_correct = [
        result for result in final_predictions if result.prediction == result.target_expression
    ]
    payload: dict[str, object] = {
        "frames": len(results),
        "sequences": len(sequence_groups),
        "stable_decisions": len(stable),
        "stability_rate": _safe_ratio(len(stable), len(results)),
        "unknown_rate": _safe_ratio(
            sum(result.prediction == "unknown" for result in results), len(results)
        ),
        "decision_coverage": _safe_ratio(len(stable), len(results)),
        "abstention_rate": _safe_ratio(len(results) - len(stable), len(results)),
        "selective_accuracy": _safe_ratio(len(correct), len(stable)),
        "effective_accuracy": _safe_ratio(len(correct), len(results)),
        "macro_f1_on_stable_decisions": _macro_f1(results),
        "end_sequence_coverage": _safe_ratio(len(final_predictions), len(sequence_groups)),
        "end_sequence_selective_accuracy": _safe_ratio(
            len(final_correct), len(final_predictions)
        ),
        "quality_rejection_rate": _safe_ratio(
            sum(result.decision_state == "quality_rejected" for result in results), len(results)
        ),
        "inference_error_rate": _safe_ratio(
            sum(bool(result.inference_error) for result in results), len(results)
        ),
        "mean_confidence": fmean(result.confidence for result in results) if results else None,
        "mean_quality_score": fmean(result.quality_score for result in results) if results else None,
        "mean_valence": _mean_optional(result.valence for result in results),
        "mean_arousal": _mean_optional(result.arousal for result in results),
    }
    if detailed:
        payload["decision_states"] = dict(
            sorted(Counter(result.decision_state for result in results).items())
        )
        payload["quality_reasons"] = dict(
            sorted(Counter(result.quality_reason for result in results).items())
        )
        payload["confusion_matrix"] = _confusion_matrix(results)
    return payload


def _mean_optional(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return fmean(present) if present else None


def _confusion_matrix(results: Sequence[FrameResult]) -> dict[str, dict[str, int]]:
    matrix: dict[str, dict[str, int]] = {}
    for target in EXPRESSIONS:
        target_results = [result for result in results if result.target_expression == target]
        if target_results:
            counts = Counter(result.prediction for result in target_results)
            matrix[target] = {
                prediction: counts.get(prediction, 0)
                for prediction in (*EXPRESSIONS, "unknown")
            }
    return matrix


def assess_fine_tuning_readiness(
    results: Sequence[FrameResult],
    *,
    policy: FineTuningPolicy | None = None,
) -> dict[str, object]:
    """Gate fine-tuning behind measured, cross-subject residual failure patterns."""

    gate = policy or FineTuningPolicy()
    subjects = {result.subject_id for result in results}
    sequences = {result.sequence_id for result in results}
    stable = [result for result in results if result.stable]
    sequence_results: dict[str, list[FrameResult]] = defaultdict(list)
    for result in results:
        sequence_results[result.sequence_id].append(result)
    final_stable_results: list[FrameResult] = []
    for sequence in sequence_results.values():
        stable_sequence = [result for result in sequence if result.stable]
        if stable_sequence:
            final_stable_results.append(
                max(stable_sequence, key=lambda result: result.frame_index)
            )
    classification_errors = [
        result
        for result in final_stable_results
        if result.prediction in EXPRESSIONS
        and result.prediction != result.target_expression
    ]
    metrics = _metrics(results, detailed=False)
    sequence_targets: dict[str, set[str]] = defaultdict(set)
    for result in results:
        sequence_targets[result.target_expression].add(result.sequence_id)

    blockers: list[dict[str, str]] = []

    def block(code: str, detail: str) -> None:
        blockers.append({"code": code, "detail": detail})

    if len(subjects) < gate.minimum_subjects:
        block(
            "dataset.subjects",
            f"Need at least {gate.minimum_subjects} consenting participants; measured {len(subjects)}.",
        )
    if len(sequences) < gate.minimum_sequences:
        block(
            "dataset.sequences",
            f"Need at least {gate.minimum_sequences} measured sequences; measured {len(sequences)}.",
        )
    if len(results) < gate.minimum_measured_frames:
        block(
            "dataset.frames",
            f"Need at least {gate.minimum_measured_frames} measured frames; measured {len(results)}.",
        )
    underrepresented = {
        label: len(sequence_targets.get(label, set()))
        for label in EXPRESSIONS
        if len(sequence_targets.get(label, set())) < gate.minimum_sequences_per_expression
    }
    if underrepresented:
        block(
            "dataset.expression_coverage",
            "Each expression needs at least "
            f"{gate.minimum_sequences_per_expression} measured sequences; shortfall: "
            + ", ".join(f"{label}={count}" for label, count in underrepresented.items()),
        )

    missing_conditions: dict[str, list[str]] = {}
    for dimension, expected in (
        ("lighting", LIGHTING),
        ("eyewear", EYEWEAR),
        ("angle", ANGLES),
        ("distance", DISTANCES),
    ):
        observed = {str(getattr(result, dimension)) for result in results}
        missing = [value for value in expected if value not in observed]
        if missing:
            missing_conditions[dimension] = missing
    if missing_conditions:
        block(
            "dataset.condition_coverage",
            "Missing measured conditions: "
            + "; ".join(
                f"{dimension}={','.join(values)}"
                for dimension, values in missing_conditions.items()
            ),
        )

    decision_coverage = metrics["decision_coverage"]
    quality_rejection_rate = metrics["quality_rejection_rate"]
    inference_error_rate = metrics["inference_error_rate"]
    if not isinstance(decision_coverage, int | float) or (
        decision_coverage < gate.minimum_decision_coverage
    ):
        block(
            "pipeline.stability",
            f"Decision coverage must be at least {gate.minimum_decision_coverage:.0%} before training data is blamed.",
        )
    if isinstance(quality_rejection_rate, int | float) and (
        quality_rejection_rate > gate.maximum_quality_rejection_rate
    ):
        block(
            "pipeline.quality_rejections",
            f"Quality rejection rate {quality_rejection_rate:.1%} exceeds the {gate.maximum_quality_rejection_rate:.0%} gate; fix capture, alignment, or quality thresholds first.",
        )
    if isinstance(inference_error_rate, int | float) and (
        inference_error_rate > gate.maximum_inference_error_rate
    ):
        block(
            "pipeline.inference_errors",
            f"Inference error rate {inference_error_rate:.1%} exceeds the {gate.maximum_inference_error_rate:.0%} gate; fix runtime failures first.",
        )

    pair_counts: Counter[tuple[str, str]] = Counter(
        (result.target_expression, result.prediction)
        for result in classification_errors
    )
    pair_subjects: dict[tuple[str, str], set[str]] = defaultdict(set)
    stable_targets = Counter(result.target_expression for result in final_stable_results)
    for result in classification_errors:
        pair_subjects[(result.target_expression, result.prediction)].add(result.subject_id)
    systematic_confusions: list[dict[str, object]] = []
    for (target, prediction), count in pair_counts.most_common():
        target_count = stable_targets[target]
        error_rate = count / target_count if target_count else 0.0
        subject_count = len(pair_subjects[(target, prediction)])
        if (
            count >= gate.minimum_systematic_confusion_errors
            and subject_count >= gate.minimum_systematic_confusion_subjects
            and error_rate >= gate.minimum_systematic_confusion_rate
        ):
            systematic_confusions.append(
                {
                    "target": target,
                    "prediction": prediction,
                    "errors": count,
                    "stable_target_frames": target_count,
                    "error_rate": error_rate,
                    "subjects": subject_count,
                }
            )

    residual_error_rate = _safe_ratio(
        len(classification_errors), len(final_stable_results)
    )
    structural_blockers = any(item["code"].startswith("dataset.") for item in blockers)
    pipeline_blockers = any(item["code"].startswith("pipeline.") for item in blockers)
    if structural_blockers:
        decision = "collect_more_evaluation_data"
    elif pipeline_blockers:
        decision = "improve_pipeline_before_fine_tuning"
    elif len(classification_errors) < gate.minimum_residual_stable_errors:
        decision = "fine_tuning_not_justified"
        block(
            "evidence.too_few_residual_errors",
            f"Only {len(classification_errors)} stable sequence-level classification errors remain; require at least {gate.minimum_residual_stable_errors} before considering custom training.",
        )
    elif residual_error_rate is None or residual_error_rate < gate.minimum_residual_error_rate:
        decision = "fine_tuning_not_justified"
        block(
            "evidence.low_residual_error_rate",
            f"Residual stable error rate must be at least {gate.minimum_residual_error_rate:.0%} to justify training risk and maintenance cost.",
        )
    elif not systematic_confusions:
        decision = "analyze_remaining_errors"
        block(
            "evidence.no_cross_subject_pattern",
            "Remaining errors are not yet a repeatable confusion pattern across enough participants.",
        )
    else:
        decision = "candidate_for_human_review"

    return {
        "decision": decision,
        "eligible_for_human_review": decision == "candidate_for_human_review",
        "automatic_training_allowed": False,
        "policy": asdict(gate),
        "measured": {
            "subjects": len(subjects),
            "sequences": len(sequences),
            "frames": len(results),
            "stable_frames": len(stable),
            "stable_sequence_decisions": len(final_stable_results),
            "stable_sequence_classification_errors": len(classification_errors),
            "residual_stable_sequence_error_rate": residual_error_rate,
            "decision_coverage": decision_coverage,
            "quality_rejection_rate": quality_rejection_rate,
            "inference_error_rate": inference_error_rate,
        },
        "systematic_confusions": systematic_confusions,
        "blockers": blockers,
        "required_before_training": [
            "Obtain separate, explicit consent that permits model training; evaluation consent is not training consent.",
            "Create participant-disjoint train, validation, and untouched test splits before viewing test outcomes.",
            "Document dataset provenance, retention, withdrawal, demographic coverage, and intended limitations.",
            "Review the base-model, dataset, and derived-weight licenses for commercial use.",
            "Re-run safety, privacy, condition-slice, latency, CPU, and regression evaluations on the candidate weights.",
            "Require a human approval; this report never starts training automatically.",
        ],
    }


def build_report(
    samples: Sequence[EvaluationSample], results: Sequence[FrameResult]
) -> dict[str, object]:
    """Build a path-free report with aggregate and condition-sliced measurements."""

    by_condition: dict[str, dict[str, object]] = {}
    for dimension, values in (
        ("lighting", LIGHTING),
        ("eyewear", EYEWEAR),
        ("angle", ANGLES),
        ("distance", DISTANCES),
        ("target_expression", EXPRESSIONS),
    ):
        slices: dict[str, object] = {}
        for value in values:
            subset = [result for result in results if getattr(result, dimension) == value]
            if subset:
                slices[value] = _metrics(subset, detailed=False)
        by_condition[dimension] = slices

    model_versions = sorted({result.model_version for result in results})
    return {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "task": "posed_visible_expression_classification",
        "interpretation_warning": (
            "These measurements evaluate visible-expression classification on consented, "
            "labeled captures. They do not validate inference of a person's internal emotion."
        ),
        "model_versions": model_versions,
        "dataset": coverage_audit(samples),
        "overall": _metrics(results),
        "by_condition": by_condition,
        "fine_tuning_readiness": assess_fine_tuning_readiness(results),
        "frames": [asdict(result) for result in results],
    }


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def _performance_metrics(
    latencies_ms: Sequence[float],
    *,
    model_load_wall_seconds: float,
    model_load_cpu_seconds: float,
    inference_wall_seconds: float,
    inference_cpu_seconds: float,
) -> dict[str, int | float | None]:
    logical_processors = max(1, os.cpu_count() or 1)
    single_core_equivalent = (
        100.0 * inference_cpu_seconds / inference_wall_seconds
        if inference_wall_seconds > 0
        else None
    )
    normalized_cpu = (
        min(100.0, single_core_equivalent / logical_processors)
        if single_core_equivalent is not None
        else None
    )
    return {
        "measured_frames": len(latencies_ms),
        "logical_processors": logical_processors,
        "model_load_latency_ms": model_load_wall_seconds * 1000.0,
        "model_load_cpu_seconds": model_load_cpu_seconds,
        "mean_latency_ms": fmean(latencies_ms) if latencies_ms else None,
        "p50_latency_ms": _percentile(latencies_ms, 0.50),
        "p95_latency_ms": _percentile(latencies_ms, 0.95),
        "p99_latency_ms": _percentile(latencies_ms, 0.99),
        "max_latency_ms": max(latencies_ms) if latencies_ms else None,
        "inference_wall_seconds": inference_wall_seconds,
        "inference_process_cpu_seconds": inference_cpu_seconds,
        "process_cpu_percent_single_core_equivalent": single_core_equivalent,
        "normalized_cpu_capacity_percent": normalized_cpu,
        "cpu_seconds_per_frame": _safe_ratio(inference_cpu_seconds, len(latencies_ms)),
        "throughput_frames_per_second": _safe_ratio(
            len(latencies_ms), inference_wall_seconds
        ),
    }


def benchmark_analyzer(
    manifest_path: str | Path,
    samples: Sequence[EvaluationSample],
    *,
    analyzer: BenchmarkAnalyzerProtocol,
) -> ModelBenchmark:
    """Prepare once, then measure end-to-end post-load frame processing."""

    if not any(sample.ready for sample in samples):
        raise ManifestValidationError(
            ["no ready, consented samples; capture images and mark status=ready, consent=yes"]
        )
    load_wall_started = perf_counter()
    load_cpu_started = process_time()
    try:
        analyzer.prepare()
    except Exception as exc:
        load_wall = perf_counter() - load_wall_started
        load_cpu = process_time() - load_cpu_started
        try:
            analyzer.close()
        except Exception:
            pass
        return ModelBenchmark(
            status="unavailable",
            error=f"{type(exc).__name__}: model preparation failed",
            results=[],
            performance=_performance_metrics(
                [],
                model_load_wall_seconds=load_wall,
                model_load_cpu_seconds=load_cpu,
                inference_wall_seconds=0.0,
                inference_cpu_seconds=0.0,
            ),
        )

    load_wall = perf_counter() - load_wall_started
    load_cpu = process_time() - load_cpu_started
    timed = _TimedAnalyzer(analyzer)
    inference_wall_started = perf_counter()
    inference_cpu_started = process_time()
    try:
        results = evaluate_samples(manifest_path, samples, analyzer=timed)
    finally:
        inference_wall = perf_counter() - inference_wall_started
        inference_cpu = process_time() - inference_cpu_started
        try:
            analyzer.close()
        except Exception:
            pass
    failed_frames = sum(bool(result.inference_error) for result in results)
    status = "ok"
    if failed_frames == len(results):
        status = "failed"
    elif failed_frames:
        status = "partial"
    errors = sorted({result.inference_error for result in results if result.inference_error})
    return ModelBenchmark(
        status=status,
        error=", ".join(errors),
        results=results,
        performance=_performance_metrics(
            timed.latencies_ms,
            model_load_wall_seconds=load_wall,
            model_load_cpu_seconds=load_cpu,
            inference_wall_seconds=inference_wall,
            inference_cpu_seconds=inference_cpu,
        ),
    )


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="therapai-emotion-eval",
        description="Build and run a local, consented visible-expression evaluation set.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    scaffold = commands.add_parser("scaffold", help="create a pending manifest and shot list")
    scaffold.add_argument("directory", type=Path)
    scaffold.add_argument("--profile", choices=("smoke", "core", "full"), default="core")
    scaffold.add_argument("--subject", default="participant-001")
    scaffold.add_argument("--frames-per-sequence", type=int, default=5)

    validate = commands.add_parser("validate", help="validate a manifest and show coverage")
    validate.add_argument("manifest", type=Path)
    validate.add_argument("--require-images", action="store_true")

    run = commands.add_parser("run", help="run local inference and write a JSON report")
    run.add_argument("manifest", type=Path)
    run.add_argument("--output", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "scaffold":
            manifest = scaffold_evaluation_set(
                args.directory,
                profile=args.profile,
                subject_id=args.subject,
                frames_per_sequence=args.frames_per_sequence,
            )
            samples = load_manifest(manifest)
            _print_json({"manifest": str(manifest), **coverage_audit(samples)})
            return 0
        if args.command == "validate":
            samples = load_manifest(args.manifest, require_images=args.require_images)
            _print_json(coverage_audit(samples))
            return 0
        if args.command == "run":
            samples = load_manifest(args.manifest, require_images=True)
            from therapai.desktop.emotion import EmotionAnalyzer

            benchmark = benchmark_analyzer(
                args.manifest,
                samples,
                analyzer=EmotionAnalyzer(
                    allow_asset_downloads=False,
                ),
            )
            if not benchmark.results:
                raise ValueError(benchmark.error or "Expression model produced no results.")
            report = build_report(samples, benchmark.results)
            report["performance"] = benchmark.performance
            output = args.output or args.manifest.with_name("report.json")
            _write_json(output, report)
            _print_json(
                {
                    "report": str(output),
                    "overall": report["overall"],
                    "performance": benchmark.performance,
                }
            )
            return 0
    except (FileExistsError, ManifestValidationError, ValueError) as exc:
        print(f"Evaluation failed:\n{exc}")
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
