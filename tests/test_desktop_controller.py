from __future__ import annotations

from concurrent.futures import Future
from pathlib import Path
from time import monotonic

import pytest
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtMultimedia import QVideoFrame, QVideoSink

from therapai.application.service import TherapAIService
from therapai.desktop import controller as controller_module
from therapai.desktop.camera import SharedCameraView
from therapai.desktop.controller import DesktopController
from therapai.desktop.emotion import EMOTIEFF_MODEL_VERSION, EmotionAnalyzer
from therapai.desktop.messages import MessageListModel
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import DeterministicWellbeingResponder
from therapai.providers.speech import GeminiVoice
from therapai.security.encryption import TextCipher


def make_controller(tmp_path: Path) -> tuple[DesktopController, TherapAIService]:
    if QCoreApplication.instance() is None:
        QCoreApplication([])
    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()),
        DeterministicWellbeingResponder(),
    )
    return DesktopController(service), service


def test_only_replies_to_spoken_messages_are_read_aloud(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    spoken: list[str] = []
    monkeypatch.setattr(controller._voice._speaker, "say", lambda text, *_: spoken.append(text))

    controller._apply_chat_result("A reply to typing.", "", False)
    controller._voice._speak_next = True
    controller._apply_chat_result("A reply to talking.", "", False)

    assert spoken == ["A reply to talking."]
    controller.close()
    service.close()


def test_deleting_everything_also_removes_the_personal_words(
    tmp_path: Path, saved_settings: QSettings
) -> None:
    controller, service = make_controller(tmp_path)
    controller._voice.set_words("Aarav")
    controller.delete_all_data()
    controller.close()
    service.close()
    saved_settings.sync()
    assert controller._voice._words == ""
    assert not saved_settings.contains("voice/words")


def test_shared_camera_failure_does_not_fall_back_to_competing_qt_camera(
    tmp_path: Path,
) -> None:
    controller, service = make_controller(tmp_path)
    controller._shared_camera_generation = 7
    controller._camera_mode = "shared"
    controller._qt_camera_enabled = False

    controller._apply_shared_camera_failure("Temporary shared-camera failure.", 7)

    assert controller._camera_mode == "shared"
    assert controller._qt_camera_enabled is False
    assert controller._camera_live is False
    assert "Retrying shared camera access" in controller._camera_status
    controller.close()
    service.close()


def test_shared_camera_frame_is_sent_to_dedicated_painted_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    controller._shared_preview_backend = "painted"
    received: list[QImage] = []
    monkeypatch.setattr(
        SharedCameraView,
        "publish_frame",
        classmethod(
        lambda _cls, image: received.append(image.copy()) or True
        ),
    )
    controller._shared_camera_generation = 5
    controller._camera_mode = "shared"
    controller._is_thinking = True
    image = QImage(4, 3, QImage.Format.Format_RGB32)
    image.fill(QColor(30, 100, 180))

    controller._apply_shared_camera_frame(image, 5)

    rendered = received[0]
    assert rendered.isNull() is False
    assert rendered.pixelColor(2, 1) == QColor(30, 100, 180)
    assert controller._camera_live is True
    controller.close()
    service.close()


def test_shared_camera_frame_uses_native_video_sink_by_default(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    sink = QVideoSink()
    sink.videoFrameChanged.connect(controller._on_video_frame)
    controller._video_sink = sink
    controller._shared_camera_generation = 9
    controller._camera_mode = "shared"
    controller._is_thinking = True
    image = QImage(4, 3, QImage.Format.Format_RGB32)
    image.fill(QColor(18, 72, 146))

    controller._apply_shared_camera_frame(image, 9)

    rendered = sink.videoFrame().toImage()
    assert controller.shared_preview_backend == "video_sink"
    assert rendered.isNull() is False
    assert rendered.pixelColor(2, 1) == QColor(18, 72, 146)
    controller.close()
    service.close()


def test_normal_camera_path_uses_qt_before_shared_capture(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)

    controller._start_preferred_camera()

    assert controller._camera_mode == "qt"
    assert controller._qt_camera_enabled is True
    assert "local camera preview" in controller._camera_status.casefold()
    controller.close()
    service.close()


def test_qt_camera_error_uses_shared_capture_as_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    starts: list[tuple[str, str]] = []
    monkeypatch.setattr(
        type(controller._shared_camera), "available", property(lambda _camera: True)
    )
    monkeypatch.setattr(
        controller._shared_camera,
        "start",
        lambda device_id, device_name: starts.append((device_id, device_name)) or 12,
    )
    controller._camera_mode = "qt"

    controller.report_qt_camera_error("Device is busy")

    assert starts == [(controller._selected_camera_id, controller._selected_camera_name)]
    assert controller._camera_mode == "initializing"
    assert controller._qt_camera_enabled is False
    assert "shared camera" in controller._camera_status.casefold()
    controller.close()
    service.close()


def test_invalid_native_shared_preview_falls_back_without_stopping_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BrokenSink:
        def setVideoFrame(self, _frame: QVideoFrame) -> None:  # noqa: N802
            raise RuntimeError("Internal C++ object has already been deleted")

    controller, service = make_controller(tmp_path)
    controller._video_sink = BrokenSink()
    controller._shared_camera_generation = 8
    controller._camera_mode = "shared"
    rendered: list[QImage] = []
    analyzed: list[QVideoFrame] = []
    monkeypatch.setattr(
        SharedCameraView,
        "publish_frame",
        classmethod(lambda _cls, image: rendered.append(image.copy()) or True),
    )
    monkeypatch.setattr(controller, "_on_video_frame", lambda frame: analyzed.append(frame))
    image = QImage(4, 3, QImage.Format.Format_RGB32)
    image.fill(QColor(18, 72, 146))

    controller._apply_shared_camera_frame(image, 8)

    assert controller.shared_preview_backend == "painted"
    assert rendered[0].pixelColor(2, 1) == QColor(18, 72, 146)
    assert len(analyzed) == 1
    controller.close()
    service.close()


def test_painted_shared_preview_requires_explicit_environment_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("THERAPAI_SHARED_PREVIEW_BACKEND", "painted")

    controller, service = make_controller(tmp_path)

    assert controller.shared_preview_backend == "painted"
    controller.close()
    service.close()


def test_runtime_preview_probe_verifies_varied_rendered_pixels(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._camera_mode = "shared"
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.fillRect(0, 0, 32, 18, QColor(220, 40, 60))
    painter.fillRect(32, 0, 32, 18, QColor(40, 210, 90))
    painter.fillRect(0, 18, 32, 18, QColor(50, 100, 230))
    painter.fillRect(32, 18, 32, 18, QColor(235, 180, 40))
    painter.end()

    controller.inspect_preview_image(image)

    assert controller.preview_probe_complete is True
    assert "verified" in controller._preview_integrity_status.casefold()
    assert "preview verified" in controller._camera_status.casefold()
    controller.close()
    service.close()


def test_runtime_preview_probe_reports_background_only_after_three_attempts(
    tmp_path: Path,
) -> None:
    controller, service = make_controller(tmp_path)
    controller._camera_mode = "shared"
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(QColor(16, 29, 42))

    for _ in range(3):
        controller.inspect_preview_image(image)

    assert controller.preview_probe_complete is True
    assert "background-only" in controller._preview_integrity_status
    assert "not visible" in controller._camera_status
    controller.close()
    service.close()


def test_live_qimage_analysis_stays_in_memory(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    received: list[tuple[object, dict[str, object]]] = []
    expected = object()
    controller._emotion_analyzer.analyze_frame = (  # type: ignore[method-assign]
        lambda frame, **kwargs: received.append((frame, kwargs)) or expected
    )
    image = QImage(3, 2, QImage.Format.Format_RGB32)
    image.fill(QColor(10, 20, 30))

    result = controller._analyze_qimage(image)

    frame, options = received[0]
    assert result is expected
    assert frame.shape == (2, 3, 3)  # type: ignore[attr-defined]
    assert frame[0, 0].tolist() == [30, 20, 10]  # type: ignore[index]
    assert options == {"maximum_edge": EmotionAnalyzer.LIVE_MAXIMUM_EDGE}
    controller.close()
    service.close()


def test_stalled_shared_camera_restarts_shared_mode_instead_of_qt(
    tmp_path: Path,
) -> None:
    controller, service = make_controller(tmp_path)
    sink = QVideoSink()
    sink.videoFrameChanged.connect(controller._on_video_frame)
    controller._video_sink = sink
    controller._camera_mode = "shared"
    controller._last_camera_frame_at = monotonic() - 7
    restarts: list[bool] = []
    controller._start_shared_camera = lambda _reason: restarts.append(True)  # type: ignore[method-assign]

    controller._camera_frame_timed_out()

    assert restarts == [True]
    assert controller._camera_mode == "shared"
    assert controller._qt_camera_enabled is False
    controller.close()
    service.close()


def test_response_source_reports_gemini_and_offline_fallback(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._provider_label = "Gemini 3.5 Flash · cloud"

    controller._apply_chat_result("Hello", "", False)
    assert controller.last_response_source == "Gemini 3.5 Flash"

    controller._apply_chat_result(
        "Gemini secondary response",
        "provider_fallback:GPT-OSS 120B on Groq:Gemini quota reached.",
        False,
    )
    assert controller.last_response_source == "GPT-OSS 120B on Groq"
    assert "quota" in controller._status
    controller.close()
    service.close()


def test_context_uses_only_one_fresh_expression_snapshot(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    service.create_check_in(2, 3, 5, "A difficult day")
    service.record_expression_observation(
        "sad", 0.74, {"sad": 0.74, "neutral": 0.26}, "test-model"
    )
    controller._emotion_label = "sad"
    controller._emotion_confidence = 0.74
    controller._emotion_is_stable = True
    controller._emotion_quality_score = 0.81
    controller._emotion_model_version = "test-model"
    controller._emotion_valence = -0.42
    controller._emotion_arousal = 0.18
    controller._emotion_dimensions_supported = True
    controller._last_emotion_reading_at = monotonic()

    context = controller._wellbeing_context()

    assert context is not None
    assert "mood 2/5" in context
    assert "stress 5/5" in context
    assert "sad (74% model confidence," in context
    assert "Single stable on-device facial-expression observation" in context
    assert "81% frame quality" in context
    assert "valence -0.42" in context
    assert "model test-model" in context
    assert "Recent expression-estimate samples" not in context
    assert "Explicit user statements always outrank inferred signals" in context
    controller.close()
    service.close()


def test_stale_expression_snapshot_is_not_sent_to_chat(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._emotion_label = "sad"
    controller._emotion_confidence = 0.91
    controller._emotion_is_stable = True
    controller._last_emotion_reading_at = monotonic() - 11

    context = controller._wellbeing_context()

    assert context is None
    controller.close()
    service.close()


def test_unknown_expression_is_never_sent_to_chat_context(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._emotion_label = "Unknown"
    controller._emotion_confidence = 0.92
    controller._emotion_is_stable = True
    controller._last_emotion_reading_at = monotonic()

    assert controller._wellbeing_context() is None
    controller.close()
    service.close()


def test_unknown_expression_is_never_persisted_even_if_marked_stable(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)

    controller._apply_emotion_result(
        "Unknown",
        0.91,
        16 / 9,
        {"neutral": 0.51, "sadness": 0.49},
        [],
        [],
        {
            "stable": True,
            "decision_state": "unknown",
            "model_version": "test-model",
            "quality_score": 0.9,
            "quality_reason": "Recent frames conflict.",
        },
    )

    assert service.list_expression_observations() == []
    assert controller._last_emotion_reading_at == 0
    controller.close()
    service.close()


def test_stable_expression_persists_model_quality_and_dimensional_signals(
    tmp_path: Path,
) -> None:
    controller, service = make_controller(tmp_path)

    controller._apply_emotion_result(
        "Sadness",
        0.71,
        16 / 9,
        {"sadness": 0.71, "neutral": 0.29},
        [],
        [],
        {
            "stable": True,
            "model_version": "emotieff-test",
            "quality_score": 0.82,
            "quality_reason": "Stable across recent frames.",
            "quality_metrics": {
                "face_area_ratio": 0.18,
                "brightness": 128.0,
                "sharpness": 80.0,
                "roll_degrees": -9.0,
                "yaw_ratio": 0.12,
                "edge_clearance": 0.08,
                "eye_separation_ratio": 0.45,
            },
            "alignment_applied": True,
            "valence": -0.44,
            "arousal": 0.16,
            "affect_dimensions_supported": True,
        },
    )

    observations = service.list_expression_observations()
    assert len(observations) == 1
    assert observations[0].model_version == "emotieff-test"
    assert observations[0].scores["observation_quality"] == 0.82
    assert observations[0].scores["valence_01"] == pytest.approx(0.28)
    assert observations[0].scores["arousal_01"] == pytest.approx(0.58)
    assert observations[0].scores["quality_brightness"] == pytest.approx(128 / 255)
    assert observations[0].scores["quality_roll_degrees"] == pytest.approx(0.1)
    assert "aligned" in controller._emotion_status
    controller.close()
    service.close()


def test_unsupported_model_dimensions_are_not_displayed_stored_or_sent(
    tmp_path: Path,
) -> None:
    controller, service = make_controller(tmp_path)

    controller._apply_emotion_result(
        "Neutral",
        0.76,
        16 / 9,
        {"neutral": 0.76, "happiness": 0.24},
        [],
        [],
        {
            "stable": True,
            "model_version": "expression-only-test",
            "quality_score": 0.87,
            "quality_reason": "Stable across recent frames.",
            "valence": 0.99,
            "arousal": 0.99,
            "affect_dimensions_supported": False,
        },
    )

    observation = service.list_expression_observations()[0]
    context = controller._wellbeing_context()
    assert "valence_01" not in observation.scores
    assert "arousal_01" not in observation.scores
    assert controller.emotion_dimensions_summary == ""
    assert context is not None
    assert "valence" not in context
    assert "arousal" not in context
    controller.close()
    service.close()


def test_user_can_correct_latest_expression_and_it_outranks_following_model_reading(
    tmp_path: Path,
) -> None:
    controller, service = make_controller(tmp_path)
    metadata = {
        "stable": True,
        "model_version": "emotieff-test",
        "quality_score": 0.84,
        "quality_reason": "Stable across recent frames.",
        "uncalibrated_label": "happiness",
    }
    controller._apply_emotion_result(
        "Happiness",
        0.72,
        16 / 9,
        {"happiness": 0.72, "neutral": 0.28},
        [],
        [],
        metadata,
    )

    assert controller.emotion_can_correct is True
    controller.correct_expression("Sadness")
    controller._apply_emotion_result(
        "Happiness",
        0.75,
        16 / 9,
        {"happiness": 0.75, "neutral": 0.25},
        [],
        [],
        metadata,
    )

    corrections = service.list_expression_corrections()
    context = controller._wellbeing_context()
    assert len(corrections) == 1
    assert corrections[0].corrected_label == "sadness"
    assert corrections[0].source_label == "happiness"
    assert context is not None
    assert "Explicit user correction" in context
    assert "Sadness" in context
    assert "model confidence" not in context
    assert "you chose Sadness" in controller._emotion_history_summary
    controller.close()
    service.close()


def test_dismissed_expression_is_not_sent_or_used_for_calibration(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._apply_emotion_result(
        "Neutral",
        0.78,
        16 / 9,
        {"neutral": 0.78, "sadness": 0.22},
        [],
        [],
        {
            "stable": True,
            "model_version": "emotieff-test",
            "quality_score": 0.88,
            "quality_reason": "Stable across recent frames.",
            "uncalibrated_label": "neutral",
        },
    )

    controller.dismiss_expression()

    correction = service.list_expression_corrections()[0]
    assert correction.dismissed is True
    assert controller._wellbeing_context() is None
    assert controller.emotion_can_correct is False
    assert "excluded from calibration" in controller._emotion_feedback_status
    controller.close()
    service.close()


def test_personal_calibration_is_opt_in_and_profile_scoped(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)

    assert controller.personal_calibration_enabled is False
    controller.set_personal_calibration_enabled(True)

    assert service.personal_calibration_enabled() is True
    assert controller.personal_calibration_enabled is True
    assert "Three corrections" in controller._personal_calibration_summary
    controller.close()
    service.close()


def test_three_confirmed_corrections_activate_personal_calibration(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    metadata = {
        "stable": True,
        "model_version": EMOTIEFF_MODEL_VERSION,
        "quality_score": 0.86,
        "quality_reason": "Stable across recent frames.",
        "uncalibrated_label": "happiness",
    }
    for _ in range(3):
        controller._apply_emotion_result(
            "Happiness",
            0.60,
            16 / 9,
            {"happiness": 0.60, "neutral": 0.40},
            [],
            [],
            metadata,
        )
        controller.correct_expression("Neutral")

    controller.set_personal_calibration_enabled(True)
    calibrated = controller._emotion_analyzer._personal_calibrator.apply(
        {"happiness": 0.60, "neutral": 0.40}
    )

    assert calibrated.applied is True
    assert calibrated.examples == 3
    assert calibrated.scores["neutral"] > calibrated.scores["happiness"]
    assert "calibrate 1 raw expression class" in controller._personal_calibration_summary
    controller.close()
    service.close()


def test_corrections_of_an_earlier_model_do_not_bend_the_current_one(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    metadata = {
        "stable": True,
        "model_version": "an-earlier-model",
        "quality_score": 0.86,
        "quality_reason": "Stable across recent frames.",
        "uncalibrated_label": "happiness",
    }
    for _ in range(3):
        controller._apply_emotion_result(
            "Happiness", 0.60, 16 / 9, {"happiness": 0.60, "neutral": 0.40}, [], [], metadata
        )
        controller.correct_expression("Neutral")

    controller.set_personal_calibration_enabled(True)

    scores = {"happiness": 0.60, "neutral": 0.40}
    assert controller._emotion_analyzer._personal_calibrator.apply(scores).applied is False
    assert len(service.list_expression_corrections()) == 3
    controller.close()
    service.close()


def displayed_messages(controller: DesktopController) -> list[tuple[str, str]]:
    model = controller._message_model
    return [
        (
            model.data(model.index(row), MessageListModel.ROLE),
            model.data(model.index(row), MessageListModel.CONTENT),
        )
        for row in range(model.rowCount())
    ]


def test_chat_shows_pending_message_then_final_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    monkeypatch.setattr(controller._executor, "submit", lambda *_args: Future())
    controller._age_confirmed = True

    controller.send_message("  I had a long day  ")
    assert displayed_messages(controller) == [
        ("user", "I had a long day"),
        ("assistant", "Thinking…"),
    ]

    controller._apply_chat_chunk("That sounds tiring.")
    controller._apply_chat_result("That sounds tiring.", "", False)

    assert displayed_messages(controller) == [
        ("user", "I had a long day"),
        ("assistant", "That sounds tiring."),
    ]
    controller.close()
    service.close()


def test_failed_reply_removes_the_unsent_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    monkeypatch.setattr(controller._executor, "submit", lambda *_args: Future())
    controller._age_confirmed = True
    controller.send_message("Hello")

    controller._apply_chat_failure("Cloud chat is unavailable.")

    assert displayed_messages(controller) == []
    controller.close()
    service.close()


def test_starting_shows_no_greeting_and_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)

    def no_requests(*_args: object) -> None:
        raise AssertionError("Starting the app must not send anything.")

    monkeypatch.setattr(controller._executor, "submit", no_requests)

    controller.set_age_confirmed(True)

    assert displayed_messages(controller) == []
    assert service.list_conversations() == []
    assert controller._is_thinking is False
    assert controller._status == "Ready when you are."
    controller.close()
    service.close()


def test_the_last_chat_is_shown_and_continued_at_the_next_start(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    earlier = service.create_conversation()
    service.send_message(earlier.id, "My exam is on Monday.")

    controller.set_age_confirmed(True)

    assert displayed_messages(controller)[0] == ("user", "My exam is on Monday.")
    assert controller._conversation_id == earlier.id

    controller.new_chat()

    assert displayed_messages(controller) == []
    assert controller._conversation_id is None
    assert service.list_messages(earlier.id), "a new chat must not delete the old one"
    controller.close()
    service.close()


def test_a_new_chat_waits_for_the_reply_on_its_way(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._apply_chat_result("Hello", "", False)
    controller._is_thinking = True
    controller.new_chat()
    assert displayed_messages(controller)
    controller.close()
    service.close()


def test_deleting_all_data_clears_the_displayed_chat(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._apply_chat_result("Hello", "", False)
    assert displayed_messages(controller)

    controller.delete_all_data()

    assert displayed_messages(controller) == []
    controller.close()
    service.close()


class FakeSink(QVideoSink):
    pass


def test_camera_starts_by_itself_once_age_is_confirmed(tmp_path: Path, saved_settings: QSettings) -> None:
    saved_settings.remove("camera/enabled")
    saved_settings.sync()
    controller, service = make_controller(tmp_path)
    controller._session_initialization_started = True
    controller.attach_video_sink(FakeSink(controller))
    assert controller._qt_camera_enabled is False

    controller.set_age_confirmed(True)
    assert controller._qt_camera_enabled is True
    controller.close()
    service.close()


def test_turning_the_camera_off_forgets_the_last_reading(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._age_confirmed = True
    controller.attach_video_sink(FakeSink(controller))
    controller._emotion_label = "Sadness"
    controller._emotion_confidence = 0.9
    controller._emotion_is_stable = True
    controller._last_emotion_reading_at = monotonic()
    controller._last_user_correction_at = monotonic()
    controller._last_user_correction_label = "Sadness"
    assert controller._wellbeing_context() is not None

    controller.set_camera_enabled(False)

    assert controller._qt_camera_enabled is False
    assert controller._camera_frame_watchdog.isActive() is False
    assert controller._wellbeing_context() is None
    # A result that was still being computed must not bring the reading back.
    controller._apply_emotion_result("Anger", 0.9, 1.7, {}, [], [], {"stable": True})
    assert controller._emotion_label == "No reading yet"
    controller.close()
    service.close()


def test_age_and_camera_choices_are_remembered(tmp_path: Path) -> None:
    controller, service = make_controller(tmp_path)
    controller._session_initialization_started = True
    controller.set_age_confirmed(True)
    controller.set_camera_enabled(False)
    controller.close()

    reopened = DesktopController(service)
    assert reopened._age_confirmed is True
    assert reopened._camera_enabled is False
    reopened.close()
    service.close()


def test_the_chat_is_opened_once_for_a_returning_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    started: list[bool] = []
    monkeypatch.setattr(controller, "_initialize_session", lambda: started.append(True))
    controller.resume_session()
    assert started == []
    controller._age_confirmed = True
    controller.resume_session()
    assert started == [True]
    controller.close()
    service.close()


@pytest.mark.parametrize(
    ("label", "phrase"),
    [("Sadness", "Looks sad"), ("neutral", "Looks neutral"), ("Uncertain", "No clear reading")],
)
def test_expression_is_described_as_how_it_looks(tmp_path: Path, label: str, phrase: str) -> None:
    controller, service = make_controller(tmp_path)
    controller._emotion_label = label
    assert controller.property("expression_phrase") == phrase
    controller.close()
    service.close()


def test_lost_camera_view_is_reported_instead_of_waiting_forever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    controller._age_confirmed = True
    controller._video_sink = FakeSink(controller)
    monkeypatch.setattr(controller, "_video_sink_is_usable", lambda: False)
    controller.retry_camera()
    assert "could not be shown" in controller._camera_status
    controller.close()
    service.close()


def test_support_messages_and_offline_chat_never_use_geminis_voice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, service = make_controller(tmp_path)
    calls: list[bool] = []
    monkeypatch.setattr(
        controller._voice, "reply", lambda _text, on_this_pc=False: calls.append(on_this_pc)
    )
    controller._apply_chat_result("An ordinary reply.", "", False)
    controller._apply_chat_result("Please contact local emergency help.", "", True)
    assert calls == [False, True]

    monkeypatch.setenv("THERAPAI_SECRETS_FILE", str(tmp_path / "none.env"))
    monkeypatch.setattr(controller_module, "gemini_voice_from_secrets", lambda: GeminiVoice("key"))
    monkeypatch.setattr(
        controller_module, "local_chat_provider", lambda: (DeterministicWellbeingResponder(), "Offline")
    )
    controller.reload_chat_secrets()
    assert controller._voice.property("gemini_available") is True
    controller.use_local_mode()
    assert controller._voice.property("gemini_available") is False
    controller.close()
    service.close()
