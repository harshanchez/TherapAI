"""Local, quality-gated facial-expression observations for the desktop app.

MediaPipe supplies face/hand geometry for cropping, quality checks, and the visible
overlay. EmotiEffLib performs the primary pixel-based expression inference through
ONNX Runtime.

These outputs describe visible expression patterns, not a person's internal emotional
state. Callers must preserve that distinction when presenting or using a reading.
"""

from __future__ import annotations

import sys
from collections import deque
from dataclasses import dataclass, field
from math import atan2, degrees, hypot, isfinite
from pathlib import Path
from time import monotonic, sleep
from types import ModuleType
from typing import Any
from urllib.request import urlopen

from platformdirs import user_cache_dir

from therapai.desktop.calibration import PersonalExpressionCalibrator
from therapai.desktop.no_uploads import block_uploads

EMOTIEFF_MODEL_NAME = "enet_b2_8"
EMOTIEFF_MODEL_VERSION = "emotiefflib-enet-b2-8-onnx-v1"


def _import_mediapipe_tasks() -> tuple[Any, Any]:
    """Import MediaPipe Tasks without loading TensorFlow's documentation package.

    MediaPipe treats TensorFlow as an optional dependency used only for API-doc
    decorators. Temporarily marking that optional package unavailable prevents an
    unrelated system TensorFlow installation from entering the desktop process.

    MediaPipe also imports Matplotlib, but only for plotting helpers TherapAI never calls.
    An empty stand-in during the import avoids more than a second of loading.
    """

    tensorflow_was_unloaded = "tensorflow" not in sys.modules
    if tensorflow_was_unloaded:
        sys.modules["tensorflow"] = None  # type: ignore[assignment]
    matplotlib_stand_ins: dict[str, ModuleType] = {}
    if "matplotlib" not in sys.modules:
        package = ModuleType("matplotlib")
        package.__path__ = []
        pyplot = ModuleType("matplotlib.pyplot")
        package.pyplot = pyplot  # type: ignore[attr-defined]
        matplotlib_stand_ins = {"matplotlib": package, "matplotlib.pyplot": pyplot}
        sys.modules.update(matplotlib_stand_ins)
    try:
        from mediapipe.tasks.python import (  # type: ignore[reportMissingImports]
            BaseOptions,
            vision,
        )
    finally:
        if tensorflow_was_unloaded and sys.modules.get("tensorflow") is None:
            sys.modules.pop("tensorflow", None)
        for name, stand_in in matplotlib_stand_ins.items():
            if sys.modules.get(name) is stand_in:
                del sys.modules[name]
    return BaseOptions, vision


@dataclass(frozen=True)
class ExpressionModelCapabilities:
    """Describe optional outputs without guessing from an arbitrary tensor shape."""

    model_name: str
    valence_index: int | None = None
    arousal_index: int | None = None

    @property
    def supports_valence_arousal(self) -> bool:
        return self.valence_index is not None and self.arousal_index is not None


@dataclass(frozen=True)
class EmotionReading:
    label: str
    confidence: float
    frame_aspect: float
    scores: dict[str, float]
    overlay: list[dict[str, float | str]]
    connections: list[dict[str, float | str]]
    model_version: str
    quality_score: float
    quality_reason: str
    valence: float | None
    arousal: float | None
    stable: bool
    quality_metrics: dict[str, float] = field(default_factory=dict)
    geometry_provider: str = "mediapipe-face-landmarker"
    alignment_applied: bool = False
    decision_state: str = "unknown"
    affect_dimensions_supported: bool = False
    uncalibrated_label: str = ""
    calibration_applied: bool = False
    calibration_examples: int = 0
    calibration_strength: float = 0.0

    def metadata(self) -> dict[str, object]:
        return {
            "model_version": self.model_version,
            "quality_score": self.quality_score,
            "quality_reason": self.quality_reason,
            "valence": self.valence,
            "arousal": self.arousal,
            "stable": self.stable,
            "quality_metrics": self.quality_metrics,
            "geometry_provider": self.geometry_provider,
            "alignment_applied": self.alignment_applied,
            "decision_state": self.decision_state,
            "affect_dimensions_supported": self.affect_dimensions_supported,
            "uncalibrated_label": self.uncalibrated_label,
            "calibration_applied": self.calibration_applied,
            "calibration_examples": self.calibration_examples,
            "calibration_strength": self.calibration_strength,
        }


@dataclass(frozen=True)
class FaceGeometry:
    """Geometry derived by MediaPipe; never an emotion classification."""

    min_x: float
    min_y: float
    max_x: float
    max_y: float
    left_eye: tuple[float, float]
    right_eye: tuple[float, float]
    roll_degrees: float
    yaw_ratio: float
    area_ratio: float
    edge_clearance: float


@dataclass(frozen=True)
class FaceFrameQuality:
    score: float
    passed: bool
    reason: str
    metrics: dict[str, float]


@dataclass(frozen=True)
class StabilizedEmotion:
    label: str
    confidence: float
    scores: dict[str, float]
    valence: float | None
    arousal: float | None
    stable: bool
    reason: str
    state: str


@dataclass(frozen=True)
class _FramePrediction:
    scores: dict[str, float]
    valence: float | None
    arousal: float | None
    quality: float


class EmotionStabilizer:
    """Quality-weight noisy frames and abstain unless a label is dependable."""

    def __init__(
        self,
        *,
        window_size: int = 6,
        minimum_samples: int = 3,
        minimum_confidence: float = 0.34,
        minimum_margin: float = 0.06,
        minimum_agreement: float = 0.50,
        switch_windows: int = 2,
        minimum_quality: float = 0.45,
        recency_decay: float = 0.78,
        unknown_reset_frames: int = 4,
    ) -> None:
        self._frames: deque[_FramePrediction] = deque(maxlen=window_size)
        self._minimum_samples = minimum_samples
        self._minimum_confidence = minimum_confidence
        self._minimum_margin = minimum_margin
        self._minimum_agreement = minimum_agreement
        self._switch_windows = switch_windows
        self._minimum_quality = minimum_quality
        self._recency_decay = recency_decay
        self._unknown_reset_frames = unknown_reset_frames
        self._stable_label: str | None = None
        self._switch_candidate: str | None = None
        self._switch_count = 0
        self._unknown_count = 0

    def reset(self) -> None:
        self._frames.clear()
        self._stable_label = None
        self._switch_candidate = None
        self._switch_count = 0
        self._unknown_count = 0

    def reject(self, quality_score: float, reason: str) -> StabilizedEmotion:
        """Register a frame rejected before inference and release stale state over time."""

        self._register_unknown()
        return StabilizedEmotion(
            "Unknown",
            0.0,
            {},
            None,
            None,
            False,
            reason,
            "quality_rejected",
        )

    def update(
        self,
        scores: dict[str, float],
        valence: float | None = None,
        arousal: float | None = None,
        quality_score: float = 1.0,
    ) -> StabilizedEmotion:
        quality = max(0.0, min(1.0, float(quality_score)))
        if quality < self._minimum_quality:
            return self.reject(
                quality,
                f"Frame quality {quality:.0%} is below the reliable-reading threshold.",
            )
        normalized = {
            str(label).strip().casefold(): max(0.0, min(1.0, float(value)))
            for label, value in scores.items()
            if str(label).strip()
        }
        score_total = sum(normalized.values())
        if not normalized or score_total <= 0:
            self._register_unknown()
            return StabilizedEmotion(
                "Unknown", 0.0, {}, None, None, False, "No usable model scores.", "unknown"
            )
        normalized = {label: value / score_total for label, value in normalized.items()}
        self._frames.append(_FramePrediction(normalized, valence, arousal, quality))

        aggregate: dict[str, float] = {}
        total_weight = 0.0
        votes: dict[str, float] = {}
        frame_count = len(self._frames)
        for index, frame in enumerate(self._frames):
            age = frame_count - index - 1
            weight = (self._recency_decay**age) * frame.quality
            total_weight += weight
            top_label = max(frame.scores, key=frame.scores.get)  # type: ignore[arg-type]
            votes[top_label] = votes.get(top_label, 0.0) + weight
            for label, value in frame.scores.items():
                aggregate[label] = aggregate.get(label, 0.0) + value * weight
        aggregate = {label: value / total_weight for label, value in aggregate.items()}
        ranked = sorted(aggregate.items(), key=lambda item: item[1], reverse=True)
        candidate, confidence = ranked[0]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0.0
        margin = confidence - runner_up
        agreement = votes.get(candidate, 0.0) / total_weight
        mean_valence = self._weighted_optional("valence")
        mean_arousal = self._weighted_optional("arousal")

        if len(self._frames) < self._minimum_samples:
            return StabilizedEmotion(
                "Unknown",
                confidence,
                aggregate,
                mean_valence,
                mean_arousal,
                False,
                f"Gathering a stable reading ({len(self._frames)}/{self._minimum_samples}).",
                "warming",
            )
        if (
            confidence < self._minimum_confidence
            or margin < self._minimum_margin
            or agreement < self._minimum_agreement
        ):
            self._switch_candidate = None
            self._switch_count = 0
            self._register_unknown()
            return StabilizedEmotion(
                "Unknown",
                confidence,
                aggregate,
                mean_valence,
                mean_arousal,
                False,
                "Recent frames do not agree strongly enough for a stable reading.",
                "unknown",
            )

        if self._stable_label is None:
            self._stable_label = candidate
        elif candidate != self._stable_label:
            if self._switch_candidate == candidate:
                self._switch_count += 1
            else:
                self._switch_candidate = candidate
                self._switch_count = 1
            if self._switch_count < self._switch_windows:
                return StabilizedEmotion(
                    self._stable_label.title(),
                    confidence,
                    aggregate,
                    mean_valence,
                    mean_arousal,
                    False,
                    "Holding the previous reading while confirming a possible change.",
                    "transition",
                )
            self._stable_label = candidate
        self._switch_candidate = None
        self._switch_count = 0
        self._unknown_count = 0
        return StabilizedEmotion(
            self._stable_label.title(),
            confidence,
            aggregate,
            mean_valence,
            mean_arousal,
            True,
            "Stable across recent frames.",
            "stable",
        )

    def _register_unknown(self) -> None:
        self._unknown_count += 1
        self._switch_candidate = None
        self._switch_count = 0
        if self._unknown_count < self._unknown_reset_frames:
            return
        self._frames.clear()
        self._stable_label = None
        self._unknown_count = 0

    def _weighted_optional(self, field: str) -> float | None:
        values: list[tuple[float, float]] = []
        frame_count = len(self._frames)
        for index, frame in enumerate(self._frames):
            value = getattr(frame, field)
            if value is not None:
                age = frame_count - index - 1
                weight = (self._recency_decay**age) * frame.quality
                values.append((weight, float(value)))
        if not values:
            return None
        total_weight = sum(weight for weight, _value in values)
        return sum(weight * value for weight, value in values) / total_weight


class _OnnxExpressionModel:
    """Minimal EmotiEffLib ONNX adapter without importing its TensorFlow helpers."""

    LABELS = (
        "anger",
        "contempt",
        "disgust",
        "fear",
        "happiness",
        "neutral",
        "sadness",
        "surprise",
    )
    MEAN = (0.485, 0.456, 0.406)
    STD = (0.229, 0.224, 0.225)
    CAPABILITIES = {
        # EmotiEffLib's MTL contract is 8 expression logits, valence, arousal.
        "enet_b0_8_va_mtl": ExpressionModelCapabilities(
            "enet_b0_8_va_mtl",
            valence_index=8,
            arousal_index=9,
        ),
    }

    def __init__(
        self,
        model_name: str = EMOTIEFF_MODEL_NAME,
        *,
        allow_asset_downloads: bool = True,
    ) -> None:
        import onnxruntime as ort  # type: ignore[reportMissingImports]

        cached_path = Path.home() / ".emotiefflib" / f"{model_name}.onnx"
        if not allow_asset_downloads and not cached_path.is_file():
            raise RuntimeError(
                f"Offline evaluation requires the cached EmotiEff model: {cached_path}"
            )
        if cached_path.is_file():
            path = str(cached_path)
        else:
            from emotiefflib.utils import (  # type: ignore[reportMissingImports]
                get_model_path_onnx,
            )

            path = get_model_path_onnx(model_name)
        ort.set_default_logger_severity(3)
        session_options = ort.SessionOptions()
        session_options.intra_op_num_threads = 2
        session_options.inter_op_num_threads = 1
        session_options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self._session = ort.InferenceSession(
            path,
            sess_options=session_options,
            providers=["CPUExecutionProvider"],
        )
        model_input = self._session.get_inputs()[0]
        self._input_name = model_input.name
        self._input_size = int(model_input.shape[2])
        self._capabilities = self.CAPABILITIES.get(
            model_name,
            ExpressionModelCapabilities(model_name),
        )

    @property
    def supports_valence_arousal(self) -> bool:
        return self._capabilities.supports_valence_arousal

    def predict(
        self, face_crop: Any, cv2: Any, np: Any
    ) -> tuple[dict[str, float], float | None, float | None]:
        # OpenCV supplies BGR pixels; EmotiEff was trained with RGB ImageNet statistics.
        rgb_face = cv2.cvtColor(face_crop, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb_face, (self._input_size, self._input_size)).astype("float32") / 255.0
        for channel in range(3):
            resized[..., channel] = (resized[..., channel] - self.MEAN[channel]) / self.STD[
                channel
            ]
        tensor = resized.transpose(2, 0, 1)[np.newaxis, ...]
        output = np.asarray(
            self._session.run(None, {self._input_name: tensor})[0],
            dtype="float32",
        )[0]
        if len(output) < len(self.LABELS):
            raise RuntimeError(
                f"Expression model returned {len(output)} values; expected at least "
                f"{len(self.LABELS)}."
            )
        logits = output[: len(self.LABELS)]
        exponentials = np.exp(logits - np.max(logits))
        probabilities = exponentials / exponentials.sum()
        scores = {
            label: float(probabilities[index]) for index, label in enumerate(self.LABELS)
        }
        valence = self._optional_dimension(output, self._capabilities.valence_index)
        arousal = self._optional_dimension(output, self._capabilities.arousal_index)
        return scores, valence, arousal

    @staticmethod
    def _optional_dimension(output: Any, index: int | None) -> float | None:
        if index is None or index >= len(output):
            return None
        value = float(output[index])
        if not isfinite(value):
            return None
        return max(-1.0, min(1.0, value))


class EmotionAnalyzer:
    """Run local pixel-based inference with quality gates and temporal stabilization."""

    # The classifier receives a small face crop, so feeding full-HD frames only increases
    # landmarking cost. Keeping the long edge bounded preserves normalized overlays and
    # expression quality while protecting the desktop UI on average hardware.
    LIVE_MAXIMUM_EDGE = 640
    HAND_REFRESH_INTERVAL = 2

    def __init__(
        self,
        *,
        allow_asset_downloads: bool = True,
    ) -> None:
        self._emotion_model: _OnnxExpressionModel | None = None
        self._model_version = EMOTIEFF_MODEL_VERSION
        self._face_landmarker: Any | None = None
        self._hand_landmarker: Any | None = None
        self._face_connections: Any | None = None
        self._hand_connections: Any | None = None
        self._last_hand_result: Any | None = None
        self._hand_detection_frame_index = 0
        self._cv2: Any | None = None
        self._np: Any | None = None
        self._stabilizer = EmotionStabilizer()
        self._allow_asset_downloads = allow_asset_downloads
        self._personal_calibrator = PersonalExpressionCalibrator()

    @property
    def affect_dimensions_supported(self) -> bool:
        return bool(
            self._emotion_model is not None
            and self._emotion_model.supports_valence_arousal
        )

    def reset_temporal_state(self) -> None:
        """Start a fresh observation sequence without reloading model assets."""

        self._stabilizer.reset()

    def prepare(self) -> None:
        """Load local model assets before a timed inference run."""

        self._load()

    def configure_personal_calibration(
        self,
        *,
        enabled: bool,
        examples: list[tuple[str, str]],
    ) -> None:
        """Replace the in-memory profile calibration with consented local corrections."""

        self._personal_calibrator.configure(enabled=enabled, examples=examples)

    def _load(self) -> None:
        if self._emotion_model is not None:
            return
        try:
            import cv2  # type: ignore[reportMissingImports]
            import numpy as np  # type: ignore[reportMissingImports]
            BaseOptions, vision = _import_mediapipe_tasks()
        except ImportError as exc:
            raise RuntimeError(
                "Local expression analysis needs the optional vision dependencies. "
                "Install TherapAI with the vision extra."
            ) from exc

        block_uploads()  # Before MediaPipe starts, because starting is what it reports first.
        self._cv2 = cv2
        self._np = np
        cache_dir = Path(user_cache_dir("TherapAI")) / "mediapipe"
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            cache_dir = Path.cwd() / ".therapai-cache" / "mediapipe"
            cache_dir.mkdir(parents=True, exist_ok=True)
        face_asset = self._ensure_task_asset(
            cache_dir / "face_landmarker.task",
            "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task",
        )
        hand_asset = self._ensure_task_asset(
            cache_dir / "hand_landmarker.task",
            "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task",
        )
        self._face_landmarker = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(face_asset)),
                running_mode=vision.RunningMode.IMAGE,
                num_faces=1,
            )
        )
        self._hand_landmarker = vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(hand_asset)),
                running_mode=vision.RunningMode.IMAGE,
                num_hands=2,
            )
        )
        self._face_connections = vision.FaceLandmarksConnections.FACE_LANDMARKS_CONTOURS
        self._hand_connections = vision.HandLandmarksConnections.HAND_CONNECTIONS

        try:
            self._emotion_model = _OnnxExpressionModel(
                allow_asset_downloads=self._allow_asset_downloads
            )
        except Exception as exc:
            raise RuntimeError(
                "The pretrained expression model could not start. Ensure the vision "
                "dependencies are installed and the EmotiEff model is cached or downloadable."
            ) from exc

    def _ensure_task_asset(self, path: Path, url: str) -> Path:
        if path.exists():
            return path
        if not self._allow_asset_downloads:
            raise RuntimeError(
                f"Offline evaluation requires the cached MediaPipe asset: {path}"
            )
        try:
            with urlopen(url, timeout=45) as response:  # noqa: S310
                path.write_bytes(response.read())
        except Exception as exc:
            raise RuntimeError(
                "MediaPipe's local landmark model could not be downloaded. "
                "Check the network once, then try camera analysis again."
            ) from exc
        return path

    def analyze_file(self, image_path: str) -> EmotionReading:
        """Decode an evaluation image, then use the same in-memory live-frame path."""

        self._load()
        assert self._cv2 is not None

        deadline = monotonic() + 1.5
        frame = None
        while monotonic() < deadline:
            frame = self._cv2.imread(image_path)
            if frame is not None:
                break
            sleep(0.05)
        if frame is None:
            raise RuntimeError(
                "The camera frame could not be read for local analysis. Keep the preview visible and try again."
            )
        return self.analyze_frame(frame)

    def analyze_frame(
        self,
        frame: Any,
        *,
        maximum_edge: int | None = None,
    ) -> EmotionReading:
        """Analyze one OpenCV BGR frame without encoding it or touching the filesystem."""

        self._load()
        assert self._cv2 is not None
        assert self._np is not None
        assert self._face_landmarker is not None
        assert self._hand_landmarker is not None
        assert self._face_connections is not None
        assert self._hand_connections is not None

        if frame is None or not hasattr(frame, "shape") or len(frame.shape) < 2:
            raise RuntimeError("The live camera frame could not be decoded for local analysis.")
        if maximum_edge is not None and maximum_edge > 0:
            largest_edge = max(frame.shape[:2])
            if largest_edge > maximum_edge:
                scale = maximum_edge / largest_edge
                frame = self._cv2.resize(
                    frame,
                    (
                        max(1, round(frame.shape[1] * scale)),
                        max(1, round(frame.shape[0] * scale)),
                    ),
                    interpolation=self._cv2.INTER_AREA,
                )
        frame_height, frame_width = frame.shape[:2]
        frame_aspect = frame_width / frame_height if frame_height else 1.0
        import mediapipe as mp  # type: ignore[reportMissingImports]

        image = mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB),
        )
        face_result = self._face_landmarker.detect(image)
        if not face_result.face_landmarks:
            self._stabilizer.reset()
            return self._empty_reading("No face detected", frame_aspect, "No face was detected.")

        face_points = face_result.face_landmarks[0][:468]
        if (
            self._last_hand_result is None
            or self._hand_detection_frame_index % self.HAND_REFRESH_INTERVAL == 0
        ):
            self._last_hand_result = self._hand_landmarker.detect(image)
        self._hand_detection_frame_index += 1
        hand_result = self._last_hand_result
        overlay, connections = self._overlay(face_points, hand_result)
        geometry = self._face_geometry(face_points)
        crop, quality = self._aligned_face_crop_and_quality(frame, geometry)
        if crop is None:
            rejected = self._stabilizer.reject(quality.score, quality.reason)
            return EmotionReading(
                rejected.label,
                rejected.confidence,
                frame_aspect,
                rejected.scores,
                overlay,
                connections,
                self._model_version,
                quality.score,
                rejected.reason,
                rejected.valence,
                rejected.arousal,
                False,
                quality.metrics,
                alignment_applied=False,
                decision_state=rejected.state,
                affect_dimensions_supported=self.affect_dimensions_supported,
            )

        assert self._emotion_model is not None
        scores, valence, arousal = self._emotion_model.predict(
            crop,
            self._cv2,
            self._np,
        )

        calibration = self._personal_calibrator.apply(scores)

        stabilized = self._stabilizer.update(
            calibration.scores,
            valence,
            arousal,
            quality_score=quality.score,
        )
        return EmotionReading(
            stabilized.label,
            stabilized.confidence,
            frame_aspect,
            stabilized.scores,
            overlay,
            connections,
            self._model_version,
            quality.score,
            stabilized.reason,
            stabilized.valence,
            stabilized.arousal,
            stabilized.stable,
            quality.metrics,
            alignment_applied=True,
            decision_state=stabilized.state,
            affect_dimensions_supported=self.affect_dimensions_supported,
            uncalibrated_label=calibration.source_label,
            calibration_applied=calibration.applied,
            calibration_examples=calibration.examples,
            calibration_strength=calibration.strength,
        )

    def _empty_reading(self, label: str, aspect: float, reason: str) -> EmotionReading:
        return EmotionReading(
            label,
            0.0,
            aspect,
            {},
            [],
            [],
            self._model_version,
            0.0,
            reason,
            None,
            None,
            False,
            affect_dimensions_supported=self.affect_dimensions_supported,
        )

    def _overlay(
        self,
        face_points: list[Any],
        hand_result: Any,
    ) -> tuple[list[dict[str, float | str]], list[dict[str, float | str]]]:
        assert self._face_connections is not None
        assert self._hand_connections is not None
        overlay: list[dict[str, float | str]] = [
            {"x": float(point.x), "y": float(point.y), "group": "face"}
            for point in face_points
        ]
        connections: list[dict[str, float | str]] = [
            {
                "x1": float(face_points[connection.start].x),
                "y1": float(face_points[connection.start].y),
                "x2": float(face_points[connection.end].x),
                "y2": float(face_points[connection.end].y),
                "group": "face",
            }
            for connection in self._face_connections
            if connection.start < len(face_points) and connection.end < len(face_points)
        ]
        for index, hand in enumerate(hand_result.hand_landmarks):
            side = hand_result.handedness[index][0].category_name.casefold()
            overlay.extend(
                {"x": float(point.x), "y": float(point.y), "group": side}
                for point in hand
            )
            connections.extend(
                {
                    "x1": float(hand[connection.start].x),
                    "y1": float(hand[connection.start].y),
                    "x2": float(hand[connection.end].x),
                    "y2": float(hand[connection.end].y),
                    "group": side,
                }
                for connection in self._hand_connections
                if connection.start < len(hand) and connection.end < len(hand)
            )
        return overlay, connections

    @staticmethod
    def _face_geometry(face_points: list[Any]) -> FaceGeometry:
        """Extract location and pose from MediaPipe landmarks without inferring emotion."""

        if len(face_points) <= 454:
            raise RuntimeError("MediaPipe returned an incomplete face mesh.")
        raw_min_x = min(float(point.x) for point in face_points)
        raw_max_x = max(float(point.x) for point in face_points)
        raw_min_y = min(float(point.y) for point in face_points)
        raw_max_y = max(float(point.y) for point in face_points)
        min_x = max(0.0, raw_min_x)
        max_x = min(1.0, raw_max_x)
        min_y = max(0.0, raw_min_y)
        max_y = min(1.0, raw_max_y)
        face_width = max(0.0, max_x - min_x)
        face_height = max(0.0, max_y - min_y)

        left_eye = (float(face_points[33].x), float(face_points[33].y))
        right_eye = (float(face_points[263].x), float(face_points[263].y))
        nose_x = float(face_points[1].x)
        roll = degrees(
            atan2(
                right_eye[1] - left_eye[1],
                right_eye[0] - left_eye[0],
            )
        )
        half_width = max(face_width / 2.0, 1e-6)
        yaw_ratio = abs(nose_x - (min_x + max_x) / 2.0) / half_width
        edge_clearance = min(raw_min_x, raw_min_y, 1.0 - raw_max_x, 1.0 - raw_max_y)
        return FaceGeometry(
            min_x=min_x,
            min_y=min_y,
            max_x=max_x,
            max_y=max_y,
            left_eye=left_eye,
            right_eye=right_eye,
            roll_degrees=roll,
            yaw_ratio=yaw_ratio,
            area_ratio=face_width * face_height,
            edge_clearance=edge_clearance,
        )

    def _aligned_face_crop_and_quality(
        self,
        frame: Any,
        geometry: FaceGeometry,
    ) -> tuple[Any | None, FaceFrameQuality]:
        """Quality-gate a face and rotate its eyes level before pixel inference."""

        assert self._cv2 is not None
        height, width = frame.shape[:2]
        face_width = geometry.max_x - geometry.min_x
        face_height = geometry.max_y - geometry.min_y
        margin_x = face_width * 0.20
        margin_y = face_height * 0.25
        x1 = max(0, int((geometry.min_x - margin_x) * width))
        x2 = min(width, int((geometry.max_x + margin_x) * width))
        y1 = max(0, int((geometry.min_y - margin_y) * height))
        y2 = min(height, int((geometry.max_y + margin_y) * height))
        crop = frame[y1:y2, x1:x2]
        if geometry.area_ratio < 0.025 or crop.size == 0:
            quality = FaceFrameQuality(
                0.15,
                False,
                "Move a little closer so your face is clearly visible.",
                {"face_area_ratio": geometry.area_ratio},
            )
            return None, quality

        gray = self._cv2.cvtColor(crop, self._cv2.COLOR_BGR2GRAY)
        brightness = float(gray.mean())
        sharpness = float(self._cv2.Laplacian(gray, self._cv2.CV_64F).var())
        roll = abs(geometry.roll_degrees)
        eye_distance = hypot(
            geometry.right_eye[0] - geometry.left_eye[0],
            geometry.right_eye[1] - geometry.left_eye[1],
        )
        eye_separation = eye_distance / max(face_width, 1e-6)

        clamp = lambda value: min(1.0, max(0.0, value))  # noqa: E731
        size_quality = clamp((geometry.area_ratio - 0.025) / 0.10)
        light_quality = clamp(1.0 - abs(brightness - 130.0) / 130.0)
        sharp_quality = clamp(sharpness / 100.0)
        roll_quality = clamp(1.0 - roll / 35.0)
        yaw_quality = clamp(1.0 - geometry.yaw_ratio / 0.55)
        edge_quality = clamp(geometry.edge_clearance / 0.04)
        score = (
            0.25 * size_quality
            + 0.20 * light_quality
            + 0.20 * sharp_quality
            + 0.15 * roll_quality
            + 0.15 * yaw_quality
            + 0.05 * edge_quality
        )
        metrics = {
            "face_area_ratio": geometry.area_ratio,
            "brightness": brightness,
            "sharpness": sharpness,
            "roll_degrees": geometry.roll_degrees,
            "yaw_ratio": geometry.yaw_ratio,
            "edge_clearance": geometry.edge_clearance,
            "eye_separation_ratio": eye_separation,
        }

        reason = ""
        if brightness < 35:
            reason = "The face is too dark for a dependable reading."
        elif brightness > 235:
            reason = "The face is overexposed; reduce the light facing the camera."
        elif sharpness < 18:
            reason = "The face is blurred; hold still or improve the camera focus."
        elif roll > 30 or geometry.yaw_ratio > 0.55 or eye_separation < 0.20:
            reason = "Face the camera more directly for a dependable reading."
        elif geometry.edge_clearance < 0.005:
            reason = "Keep your full face inside the camera frame."
        if reason:
            return None, FaceFrameQuality(score, False, reason, metrics)

        eye_center = (
            ((geometry.left_eye[0] + geometry.right_eye[0]) * 0.5 * width) - x1,
            ((geometry.left_eye[1] + geometry.right_eye[1]) * 0.5 * height) - y1,
        )
        rotation = self._cv2.getRotationMatrix2D(
            eye_center,
            geometry.roll_degrees,
            1.0,
        )
        aligned = self._cv2.warpAffine(
            crop,
            rotation,
            (crop.shape[1], crop.shape[0]),
            flags=self._cv2.INTER_LINEAR,
            borderMode=self._cv2.BORDER_REFLECT_101,
        )
        return aligned, FaceFrameQuality(
            score,
            True,
            "Frame quality passed; MediaPipe eye alignment applied.",
            metrics,
        )

    def close(self) -> None:
        for landmarker in (self._face_landmarker, self._hand_landmarker):
            if landmarker is not None:
                landmarker.close()
