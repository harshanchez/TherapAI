from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from therapai.desktop.emotion import (
    EMOTIEFF_MODEL_NAME,
    EMOTIEFF_MODEL_VERSION,
    EmotionAnalyzer,
    EmotionReading,
    EmotionStabilizer,
    ExpressionModelCapabilities,
    _import_mediapipe_tasks,
    _OnnxExpressionModel,
)


def test_mediapipe_import_does_not_start_tensorflow_runtime() -> None:
    assert "tensorflow" not in sys.modules

    base_options, vision = _import_mediapipe_tasks()

    assert base_options is not None
    assert vision.FaceLandmarker is not None
    assert "tensorflow" not in sys.modules


def test_stabilizer_waits_for_multiple_agreeing_frames() -> None:
    stabilizer = EmotionStabilizer(minimum_samples=3)
    scores = {"happiness": 0.72, "neutral": 0.18, "sadness": 0.10}

    first = stabilizer.update(scores, valence=0.65, arousal=0.40)
    second = stabilizer.update(scores, valence=0.62, arousal=0.38)
    third = stabilizer.update(scores, valence=0.60, arousal=0.36)

    assert first.stable is False
    assert second.stable is False
    assert third.stable is True
    assert third.label == "Happiness"
    assert third.confidence == pytest.approx(0.72)
    expected_valence = (0.78**2 * 0.65 + 0.78 * 0.62 + 0.60) / (0.78**2 + 0.78 + 1)
    assert third.valence == pytest.approx(expected_valence)


def test_stabilizer_rejects_ambiguous_predictions() -> None:
    stabilizer = EmotionStabilizer(minimum_samples=3)
    ambiguous = {"neutral": 0.35, "sadness": 0.32, "happiness": 0.30}

    result = None
    for _ in range(4):
        result = stabilizer.update(ambiguous)

    assert result is not None
    assert result.stable is False
    assert result.label == "Unknown"
    assert result.state == "unknown"
    assert "do not agree strongly enough" in result.reason


def test_stabilizer_requires_confirmation_before_switching_labels() -> None:
    stabilizer = EmotionStabilizer(window_size=3, minimum_samples=3, switch_windows=2)
    happy = {"happiness": 0.82, "neutral": 0.10, "sadness": 0.08}
    sad = {"sadness": 0.84, "neutral": 0.09, "happiness": 0.07}
    initial = stabilizer.update(happy)
    for _ in range(2):
        initial = stabilizer.update(happy)
    assert initial.label == "Happiness"

    stabilizer.update(sad)
    switching = stabilizer.update(sad)
    switched = stabilizer.update(sad)

    assert switching.stable is False
    assert switching.label == "Happiness"
    assert switching.state == "transition"
    assert switched.stable is True
    assert switched.label == "Sadness"


def test_stabilizer_rejects_low_quality_frames_without_polluting_window() -> None:
    stabilizer = EmotionStabilizer(minimum_samples=3, minimum_quality=0.50)
    happy = {"happiness": 0.86, "neutral": 0.14}

    rejected = stabilizer.update(happy, quality_score=0.30)
    first_good = stabilizer.update(happy, quality_score=0.90)

    assert rejected.label == "Unknown"
    assert rejected.state == "quality_rejected"
    assert first_good.label == "Unknown"
    assert "1/3" in first_good.reason


def test_repeated_unknown_frames_release_stale_hysteresis_state() -> None:
    stabilizer = EmotionStabilizer(
        window_size=3,
        minimum_samples=3,
        unknown_reset_frames=2,
    )
    happy = {"happiness": 0.85, "neutral": 0.15}
    stable = None
    for _ in range(3):
        stable = stabilizer.update(happy)
    assert stable is not None
    assert stable.stable is True

    stabilizer.reject(0.1, "Too dark")
    released = stabilizer.reject(0.1, "Too dark")
    warming = stabilizer.update({"sadness": 0.88, "neutral": 0.12})

    assert released.label == "Unknown"
    assert warming.label == "Unknown"
    assert "1/3" in warming.reason


def test_reading_metadata_is_safe_for_qt_signal_transport() -> None:
    reading = EmotionReading(
        "Neutral",
        0.70,
        16 / 9,
        {"neutral": 0.70},
        [],
        [],
        "test-model",
        0.83,
        "Stable across recent frames.",
        0.1,
        -0.2,
        True,
    )

    assert reading.metadata() == {
        "model_version": "test-model",
        "quality_score": 0.83,
        "quality_reason": "Stable across recent frames.",
        "valence": 0.1,
        "arousal": -0.2,
        "stable": True,
        "quality_metrics": {},
        "geometry_provider": "mediapipe-face-landmarker",
        "alignment_applied": False,
        "decision_state": "unknown",
        "affect_dimensions_supported": False,
        "uncalibrated_label": "",
        "calibration_applied": False,
        "calibration_examples": 0,
        "calibration_strength": 0.0,
    }


def _face_points(*, right_eye_y: float = 0.45, nose_x: float = 0.50) -> list[SimpleNamespace]:
    points = [SimpleNamespace(x=0.50, y=0.50) for _ in range(468)]
    points[10] = SimpleNamespace(x=0.50, y=0.20)
    points[152] = SimpleNamespace(x=0.50, y=0.80)
    points[234] = SimpleNamespace(x=0.20, y=0.50)
    points[454] = SimpleNamespace(x=0.80, y=0.50)
    points[33] = SimpleNamespace(x=0.35, y=0.45)
    points[263] = SimpleNamespace(x=0.65, y=right_eye_y)
    points[1] = SimpleNamespace(x=nose_x, y=0.54)
    return points


def test_mediapipe_geometry_drives_alignment_and_quality_only() -> None:
    analyzer = EmotionAnalyzer()
    analyzer._cv2 = cv2
    checker = (np.indices((480, 640)).sum(axis=0) % 2 * 150 + 50).astype(np.uint8)
    frame = np.repeat(checker[:, :, np.newaxis], 3, axis=2)

    geometry = analyzer._face_geometry(_face_points(right_eye_y=0.51))
    aligned, quality = analyzer._aligned_face_crop_and_quality(frame, geometry)

    assert aligned is not None
    assert quality.passed is True
    assert quality.score > 0.5
    assert quality.metrics["roll_degrees"] == pytest.approx(11.31, abs=0.1)
    assert "MediaPipe eye alignment" in quality.reason


def test_quality_gate_rejects_large_yaw_before_emotion_inference() -> None:
    analyzer = EmotionAnalyzer()
    analyzer._cv2 = cv2
    checker = (np.indices((480, 640)).sum(axis=0) % 2 * 150 + 50).astype(np.uint8)
    frame = np.repeat(checker[:, :, np.newaxis], 3, axis=2)

    geometry = analyzer._face_geometry(_face_points(nose_x=0.79))
    aligned, quality = analyzer._aligned_face_crop_and_quality(frame, geometry)

    assert aligned is None
    assert quality.passed is False
    assert quality.metrics["yaw_ratio"] > 0.9
    assert "directly" in quality.reason


def test_emotieff_receives_rgb_pixels_not_mediapipe_landmarks() -> None:
    captured: dict[str, np.ndarray] = {}

    class FakeSession:
        def run(self, _outputs: object, inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
            captured["tensor"] = inputs["input"]
            return [np.zeros((1, 10), dtype=np.float32)]

    model = object.__new__(_OnnxExpressionModel)
    model._session = FakeSession()  # type: ignore[assignment]
    model._input_name = "input"
    model._input_size = 224
    model._capabilities = ExpressionModelCapabilities(
        "enet_b0_8_va_mtl", valence_index=8, arousal_index=9
    )
    red_bgr = np.zeros((8, 8, 3), dtype=np.uint8)
    red_bgr[:, :, 2] = 255

    model.predict(red_bgr, cv2, np)

    tensor = captured["tensor"]
    assert tensor.shape == (1, 3, 224, 224)
    assert tensor[0, 0, 0, 0] > 2.0  # Red is channel 0 after BGR -> RGB conversion.
    assert tensor[0, 2, 0, 0] < -1.0


def test_mtl_model_decodes_valence_and_arousal_after_expression_logits() -> None:
    class FakeSession:
        def run(self, _outputs: object, _inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
            output = np.zeros((1, 10), dtype=np.float32)
            output[0, 8] = -0.42
            output[0, 9] = 0.31
            return [output]

    model = object.__new__(_OnnxExpressionModel)
    model._session = FakeSession()  # type: ignore[assignment]
    model._input_name = "input"
    model._input_size = 224
    model._capabilities = ExpressionModelCapabilities(
        "enet_b0_8_va_mtl", valence_index=8, arousal_index=9
    )

    scores, valence, arousal = model.predict(np.zeros((8, 8, 3), dtype=np.uint8), cv2, np)

    assert sum(scores.values()) == pytest.approx(1.0)
    assert valence == pytest.approx(-0.42)
    assert arousal == pytest.approx(0.31)
    assert model.supports_valence_arousal is True


def test_model_without_dimensional_capability_does_not_invent_values() -> None:
    class FakeSession:
        def run(self, _outputs: object, _inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
            return [np.zeros((1, 8), dtype=np.float32)]

    model = object.__new__(_OnnxExpressionModel)
    model._session = FakeSession()  # type: ignore[assignment]
    model._input_name = "input"
    model._input_size = 224
    model._capabilities = ExpressionModelCapabilities("expression-only")

    _scores, valence, arousal = model.predict(
        np.zeros((8, 8, 3), dtype=np.uint8), cv2, np
    )

    assert valence is None
    assert arousal is None
    assert model.supports_valence_arousal is False


def test_invalid_dimensional_outputs_are_discarded() -> None:
    output = np.zeros(10, dtype=np.float32)
    output[8] = np.nan
    output[9] = np.inf

    assert _OnnxExpressionModel._optional_dimension(output, 8) is None
    assert _OnnxExpressionModel._optional_dimension(output, 9) is None


def test_mediapipe_import_skips_matplotlib_and_leaves_it_importable() -> None:
    # A fresh interpreter is required: another test may already have imported either package.
    script = """
import sys
from therapai.desktop.emotion import _import_mediapipe_tasks
_import_mediapipe_tasks()
assert not [name for name in sys.modules if name.split(".")[0] == "matplotlib"]
import matplotlib.pyplot
assert callable(matplotlib.pyplot.figure)
"""
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("size", [224, 260])
def test_face_is_resized_to_what_the_model_file_asks_for(
    size: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import onnxruntime

    seen: list[tuple[int, ...]] = []

    class FakeSession:
        def __init__(self, *_args: object, **_options: object) -> None: ...

        def get_inputs(self) -> list[SimpleNamespace]:
            return [SimpleNamespace(name="input", shape=["batch_size", 3, size, size])]

        def run(self, _outputs: object, inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
            seen.append(inputs["input"].shape)
            return [np.zeros((1, 8), dtype=np.float32)]

    monkeypatch.setattr(onnxruntime, "InferenceSession", FakeSession)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".emotiefflib").mkdir()
    (tmp_path / ".emotiefflib" / f"{EMOTIEFF_MODEL_NAME}.onnx").write_bytes(b"model")

    _OnnxExpressionModel(allow_asset_downloads=False).predict(
        np.zeros((8, 8, 3), dtype=np.uint8), cv2, np
    )

    assert seen == [(1, 3, size, size)]


def test_expression_model_is_the_stronger_one() -> None:
    assert EMOTIEFF_MODEL_NAME == "enet_b2_8"
    assert "b2" in EMOTIEFF_MODEL_VERSION
