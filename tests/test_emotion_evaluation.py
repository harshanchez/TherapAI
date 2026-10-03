from __future__ import annotations

import csv
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import pytest

from therapai.desktop.emotion import EmotionAnalyzer, EmotionReading
from therapai.evaluation.emotion_set import (
    MANIFEST_COLUMNS,
    EvaluationSample,
    FineTuningPolicy,
    FrameResult,
    ManifestValidationError,
    assess_fine_tuning_readiness,
    benchmark_analyzer,
    build_report,
    coverage_audit,
    evaluate_samples,
    load_manifest,
    scaffold_evaluation_set,
)


def _write_manifest(path: Path, samples: list[EvaluationSample]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        for sample in samples:
            writer.writerow(asdict(sample))  # type: ignore[arg-type]


def _sample(
    sample_id: str,
    *,
    sequence_id: str = "seq-0001",
    frame_index: int = 0,
    image_path: str | None = None,
    expression: str = "happiness",
) -> EvaluationSample:
    return EvaluationSample(
        sample_id=sample_id,
        subject_id="participant-001",
        sequence_id=sequence_id,
        frame_index=frame_index,
        image_path=image_path or f"images/{sample_id}.jpg",
        target_expression=expression,
        lighting="normal",
        eyewear="none",
        angle="front",
        distance="normal",
        status="ready",
        consent="yes",
        source="self_capture",
    )


def _reading(label: str, *, stable: bool, state: str) -> EmotionReading:
    return EmotionReading(
        label=label,
        confidence=0.82,
        frame_aspect=4 / 3,
        scores={label.casefold(): 0.82},
        overlay=[],
        connections=[],
        model_version="test-model",
        quality_score=0.91,
        quality_reason="Stable across recent frames." if stable else "Gathering.",
        valence=0.4,
        arousal=0.2,
        stable=stable,
        decision_state=state,
        affect_dimensions_supported=True,
    )


def test_core_scaffold_has_balanced_condition_coverage(tmp_path: Path) -> None:
    manifest = scaffold_evaluation_set(tmp_path / "emotion-v1")
    samples = load_manifest(manifest)
    audit = coverage_audit(samples)

    assert len(samples) == 480
    assert audit["sequences"] == 96
    assert audit["ready_samples"] == 0
    coverage = cast(dict[str, dict[str, int]], audit["coverage"])
    assert all(count > 0 for count in coverage["lighting"].values())
    assert all(count > 0 for count in coverage["eyewear"].values())
    assert all(count > 0 for count in coverage["angle"].values())
    assert all(count > 0 for count in coverage["distance"].values())
    assert all(count == 60 for count in coverage["target_expression"].values())


def test_manifest_rejects_path_traversal_and_ready_without_consent(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.csv"
    unsafe = _sample("frame-01", image_path="../private/photo.jpg")
    unsafe = EvaluationSample(**{**asdict(unsafe), "consent": "no"})
    _write_manifest(manifest, [unsafe])

    with pytest.raises(ManifestValidationError) as caught:
        load_manifest(manifest)

    assert "relative path inside" in str(caught.value)
    assert "consent is not recorded" in str(caught.value)


def test_manifest_requires_ready_images_but_allows_pending_shot_list(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.csv"
    ready = _sample("frame-01")
    _write_manifest(manifest, [ready])

    assert load_manifest(manifest, require_images=False) == [ready]
    with pytest.raises(ManifestValidationError, match="image is missing"):
        load_manifest(manifest, require_images=True)


def test_offline_analyzer_refuses_to_download_missing_landmark_asset(tmp_path: Path) -> None:
    analyzer = EmotionAnalyzer(allow_asset_downloads=False)

    with pytest.raises(RuntimeError, match="Offline evaluation requires"):
        analyzer._ensure_task_asset(tmp_path / "missing.task", "https://example.invalid/model")


def test_evaluator_resets_smoothing_and_orders_each_sequence(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.csv"
    samples = [
        _sample("b-2", sequence_id="seq-b", frame_index=2, expression="sadness"),
        _sample("a-1", sequence_id="seq-a", frame_index=1),
        _sample("a-0", sequence_id="seq-a", frame_index=0),
        _sample("a-2", sequence_id="seq-a", frame_index=2),
        _sample("b-0", sequence_id="seq-b", frame_index=0, expression="sadness"),
        _sample("b-1", sequence_id="seq-b", frame_index=1, expression="sadness"),
    ]
    _write_manifest(manifest, samples)
    for sample in samples:
        image = tmp_path / sample.image_path
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"fixture")

    class FakeAnalyzer:
        def __init__(self) -> None:
            self.reset_count = 0
            self.sequence_frame = 0
            self.paths: list[str] = []

        def reset_temporal_state(self) -> None:
            self.reset_count += 1
            self.sequence_frame = 0

        def analyze_file(self, image_path: str) -> EmotionReading:
            self.paths.append(Path(image_path).stem)
            self.sequence_frame += 1
            label = "Happiness" if "a-" in image_path else "Sadness"
            return _reading(
                label,
                stable=self.sequence_frame >= 3,
                state="stable" if self.sequence_frame >= 3 else "warming",
            )

    analyzer = FakeAnalyzer()
    results = evaluate_samples(manifest, load_manifest(manifest, require_images=True), analyzer=analyzer)

    assert analyzer.reset_count == 2
    assert analyzer.paths == ["a-0", "a-1", "a-2", "b-0", "b-1", "b-2"]
    assert [result.stable for result in results] == [False, False, True, False, False, True]


def test_report_scores_abstention_and_contains_no_image_paths(tmp_path: Path) -> None:
    samples = [
        _sample("one", frame_index=0),
        _sample("two", frame_index=1),
        _sample("three", frame_index=2),
    ]

    class FakeAnalyzer:
        def __init__(self) -> None:
            self.index = 0

        def reset_temporal_state(self) -> None:
            self.index = 0

        def analyze_file(self, image_path: str) -> EmotionReading:
            del image_path
            self.index += 1
            return _reading(
                "Happiness",
                stable=self.index == 3,
                state="stable" if self.index == 3 else "warming",
            )

    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, samples)
    results = evaluate_samples(manifest, samples, analyzer=FakeAnalyzer())
    report = build_report(samples, results)

    overall = cast(dict[str, Any], report["overall"])
    assert overall["decision_coverage"] == pytest.approx(1 / 3)
    assert overall["selective_accuracy"] == 1.0
    assert overall["effective_accuracy"] == pytest.approx(1 / 3)
    assert "image_path" not in str(report)
    assert report["task"] == "posed_visible_expression_classification"
    readiness = cast(dict[str, Any], report["fine_tuning_readiness"])
    assert readiness["decision"] == "collect_more_evaluation_data"
    assert readiness["automatic_training_allowed"] is False


def test_model_benchmark_reports_confusion_stability_unknown_cpu_and_latency(
    tmp_path: Path,
) -> None:
    samples = [
        _sample("one", frame_index=0),
        _sample("two", frame_index=1),
        _sample("three", frame_index=2),
    ]

    class FakeBenchmarkAnalyzer:
        def __init__(self) -> None:
            self.frame = 0
            self.closed = False

        def prepare(self) -> None:
            return

        def reset_temporal_state(self) -> None:
            self.frame = 0

        def analyze_file(self, image_path: str) -> EmotionReading:
            del image_path
            self.frame += 1
            stable = self.frame >= 2
            label = "Happiness"
            reading = _reading(label, stable=stable, state="stable" if stable else "warming")
            return EmotionReading(
                **{
                    **asdict(reading),
                    "model_version": "pretrained-test-model",
                }
            )

        def close(self) -> None:
            self.closed = True

    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, samples)
    analyzer = FakeBenchmarkAnalyzer()
    benchmark = benchmark_analyzer(manifest, samples, analyzer=analyzer)
    report = build_report(samples, benchmark.results)
    overall = cast(dict[str, Any], report["overall"])

    assert overall["stability_rate"] == pytest.approx(2 / 3)
    assert overall["unknown_rate"] == pytest.approx(1 / 3)
    assert overall["confusion_matrix"]["happiness"]["happiness"] == 2
    assert benchmark.performance["mean_latency_ms"] is not None
    assert benchmark.performance["normalized_cpu_capacity_percent"] is not None
    assert analyzer.closed is True
    assert "image_path" not in str(report)


def test_fine_tuning_gate_requires_repeatable_cross_subject_residual_errors() -> None:
    lighting = ("normal", "dim", "bright", "side", "backlit")
    eyewear = ("none", "clear_glasses")
    angles = ("front", "left", "right", "up", "down")
    distances = ("near", "normal", "far")
    results: list[FrameResult] = []
    for index in range(15):
        prediction = "neutral" if index < 10 else "happiness"
        results.append(
            FrameResult(
                sample_id=f"sample-{index}",
                subject_id=f"participant-{index % 3}",
                sequence_id=f"sequence-{index}",
                frame_index=0,
                target_expression="happiness",
                lighting=lighting[index % len(lighting)],
                eyewear=eyewear[index % len(eyewear)],
                angle=angles[index % len(angles)],
                distance=distances[index % len(distances)],
                prediction=prediction,
                stable=True,
                decision_state="stable",
                confidence=0.8,
                quality_score=0.9,
                quality_reason="Stable across recent frames.",
                valence=None,
                arousal=None,
                model_version="pretrained-test",
            )
        )
    policy = FineTuningPolicy(
        minimum_subjects=3,
        minimum_sequences=10,
        minimum_measured_frames=10,
        minimum_sequences_per_expression=0,
        minimum_residual_stable_errors=5,
        minimum_systematic_confusion_errors=5,
        minimum_systematic_confusion_subjects=3,
        minimum_systematic_confusion_rate=0.20,
    )

    readiness = assess_fine_tuning_readiness(results, policy=policy)

    assert readiness["decision"] == "candidate_for_human_review"
    assert readiness["eligible_for_human_review"] is True
    assert readiness["automatic_training_allowed"] is False
    confusions = cast(list[dict[str, Any]], readiness["systematic_confusions"])
    assert confusions[0]["target"] == "happiness"
    assert confusions[0]["prediction"] == "neutral"
    assert confusions[0]["subjects"] == 3
