"""Qt view-model for the live TherapAI desktop dashboard."""

from __future__ import annotations

import logging
import os
import tempfile
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import UUID

from PySide6.QtCore import Property, QObject, QSettings, QTimer, QUrl, Signal, Slot
from PySide6.QtMultimedia import QVideoFrame, QVideoSink
from PySide6.QtTextToSpeech import QTextToSpeech
from shiboken6 import isValid

from therapai.application.service import TherapAIService
from therapai.desktop import system
from therapai.desktop.calibration import (
    EXPRESSION_LABELS,
    canonical_expression_label,
)
from therapai.desktop.camera import SharedCameraView, WindowsSharedCamera
from therapai.desktop.emotion import EMOTIEFF_MODEL_VERSION, EmotionAnalyzer
from therapai.desktop.frames import preview_pixel_metrics, qimage_to_bgr
from therapai.desktop.messages import MessageListModel
from therapai.desktop.mood import MoodTracker
from therapai.desktop.tone import read_samples
from therapai.desktop.voice import LocalTranscriber
from therapai.providers.chat import (
    desktop_chat_provider_from_secrets,
    local_chat_provider,
    test_gemini_connection_from_secrets,
)
from therapai.security.secrets import secrets_file_path

logger = logging.getLogger(__name__)

NO_READING = "No reading yet"
IDLE_VOICE = "Microphone ready"
# Check-in answers from 1 to 5, in the words the person chooses and later reads back.
CHECK_IN_CHOICES = {
    "mood": ["Very low", "Low", "Okay", "Good", "Very good"],
    "energy": ["Drained", "Low", "Steady", "Good", "High"],
    "stress": ["Calm", "Mild", "Some", "High", "Very high"],
}
# How a visible expression looks. Never phrased as what the person feels.
EXPRESSION_PHRASES = {
    "anger": "Looks angry",
    "contempt": "Looks contemptuous",
    "disgust": "Looks disgusted",
    "fear": "Looks fearful",
    "happiness": "Looks happy",
    "neutral": "Looks neutral",
    "sadness": "Looks sad",
    "surprise": "Looks surprised",
}


def open_settings() -> QSettings:
    return QSettings("TherapAI", "TherapAI")


class DesktopController(QObject):
    """Keeps QML declarative while chat/network work stays off the UI thread."""

    state_changed = Signal()
    chat_chunk = Signal(str)
    chat_completed = Signal(str, str, bool)
    chat_failed = Signal(str)
    connection_test_completed = Signal()
    connection_test_failed = Signal(str)
    emotion_completed = Signal(str, float, float, dict, list, list, dict)
    emotion_failed = Signal(str)
    voice_transcribed = Signal(str)
    voice_failed = Signal(str)
    # Hands text back to the message box when it could not be sent.
    message_returned = Signal(str)
    camera_restart_requested = Signal()

    def __init__(
        self,
        service: TherapAIService,
        provider_label: str | None = None,
    ) -> None:
        super().__init__()
        self._service = service
        self._settings = open_settings()
        self._age_confirmed = bool(self._settings.value("profile/age_confirmed", False, type=bool))
        # On unless the person has turned it off. It never opens before the first screen.
        self._camera_enabled = bool(self._settings.value("camera/enabled", True, type=bool))
        self._conversation_id: UUID | None = None
        # Completed messages shown in this session. The encrypted copy lives in the repository.
        self._history: list[tuple[str, str]] = []
        self._message_model = MessageListModel()
        self._pending_message = ""
        self._streaming_reply = ""
        self._session_initialization_started = False
        self._is_thinking = False
        self._discard_next_reply = False
        self._unfinished_recordings: set[Path] = set()
        self._provider_label = provider_label or "Offline companion · built-in"
        self._last_response_source = "No response yet"
        self._connection_test_running = False
        self._status = "Ready when you are."
        self._voice_status = IDLE_VOICE
        self._emotion_label = NO_READING
        self._emotion_confidence = 0.0
        self._emotion_status = "Current expression results will appear here."
        self._emotion_is_stable = False
        self._emotion_decision_state = "unknown"
        self._emotion_model_version = "not-loaded"
        self._emotion_quality_score = 0.0
        self._emotion_valence: float | None = None
        self._emotion_arousal: float | None = None
        self._emotion_dimensions_supported = False
        self._emotion_uncalibrated_label = ""
        self._emotion_user_corrected = False
        self._last_user_correction_label = ""
        self._last_user_correction_at = 0.0
        self._emotion_can_correct = False
        self._emotion_feedback_status = ""
        self._current_emotion_observation_id: UUID | None = None
        self._personal_calibration_enabled = self._service.personal_calibration_enabled()
        self._personal_calibration_summary = ""
        self._landmark_overlay: list[dict[str, float | str]] = []
        self._landmark_connections: list[dict[str, float | str]] = []
        self._emotion_frame_aspect = 16 / 9
        self._emotion_history_summary = self._format_emotion_history()
        self._camera_devices: list[dict[str, str]] = []
        self._selected_camera_id = str(self._settings.value("camera/device_id", ""))
        self._selected_camera_name = str(self._settings.value("camera/device_name", ""))
        self._camera_mode = "initializing" if self._camera_enabled else "off"
        self._camera_status = "Opening the camera…" if self._camera_enabled else "Camera is off."
        requested_preview_backend = os.getenv(
            "THERAPAI_SHARED_PREVIEW_BACKEND", "video_sink"
        ).strip().casefold()
        self._preferred_shared_preview_backend = (
            "painted" if requested_preview_backend == "painted" else "video_sink"
        )
        self._shared_preview_backend = self._preferred_shared_preview_backend
        self._preview_probe_attempts = 0
        self._preview_pixels_verified = False
        self._preview_integrity_status = "Preview pixels have not been checked yet."
        self._camera_live = False
        self._qt_camera_enabled = False
        self._camera_attempt_started_at = monotonic()
        self._last_camera_frame_at = 0.0
        self._camera_recovery_attempts = 0
        self._shared_camera_generation = 0
        self._shared_camera = WindowsSharedCamera(self)
        self._shared_camera.devices_discovered.connect(self._apply_camera_devices)
        self._shared_camera.frame_ready.connect(self._apply_shared_camera_frame)
        self._shared_camera.started.connect(self._apply_shared_camera_started)
        self._shared_camera.failed.connect(self._apply_shared_camera_failure)
        self._emotion_analyzer = EmotionAnalyzer()
        self._refresh_personal_calibration()
        self._transcriber = LocalTranscriber()
        self._mood = MoodTracker(bool(self._settings.value("mood/enabled", True, type=bool)), self)
        speech_engines = QTextToSpeech.availableEngines()
        speech_engine = next(
            (name for name in ("sapi", "winrt") if name in speech_engines),
            next((name for name in speech_engines if name != "mock"), ""),
        )
        self._speech = QTextToSpeech(speech_engine, self) if speech_engine else QTextToSpeech(self)
        # Slightly faster than the system default while remaining calm and intelligible.
        self._speech.setRate(0.18)
        self._speak_next_reply = False
        self._speaking_reply = False
        self._speech.stateChanged.connect(self._on_speech_state_changed)
        self._emotion_busy = False
        self._next_emotion_frame_at = 0.0
        self._last_emotion_reading_at = 0.0
        self._video_sink: Any | None = None
        self._video_sink_destroy_signal: Any | None = None
        self._camera_frame_seen = False
        self._shared_camera_retry_timer = QTimer(self)
        self._shared_camera_retry_timer.setSingleShot(True)
        self._shared_camera_retry_timer.setInterval(1_200)
        self._shared_camera_retry_timer.timeout.connect(
            self._restart_shared_camera_after_failure
        )
        self._camera_frame_watchdog = QTimer(self)
        self._camera_frame_watchdog.setInterval(2_500)
        self._camera_frame_watchdog.timeout.connect(self._camera_frame_timed_out)
        self._model_result_watchdog = QTimer(self)
        self._model_result_watchdog.setSingleShot(True)
        self._model_result_watchdog.setInterval(20_000)
        self._model_result_watchdog.timeout.connect(self._model_result_timed_out)
        self._secrets_signature = self._current_secrets_signature()
        self._secrets_watch_timer = QTimer(self)
        self._secrets_watch_timer.setInterval(1_500)
        self._secrets_watch_timer.timeout.connect(self._reload_secrets_if_changed)
        self._secrets_watch_timer.start()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="therapai-local")
        # One worker keeps speech-model loading and transcription in order and off chat's pool.
        self._voice_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="therapai-voice")
        self.chat_completed.connect(self._apply_chat_result)
        self.chat_chunk.connect(self._apply_chat_chunk)
        self.chat_failed.connect(self._apply_chat_failure)
        self.connection_test_completed.connect(self._apply_connection_test_success)
        self.connection_test_failed.connect(self._apply_connection_test_failure)
        self.emotion_completed.connect(self._apply_emotion_result)
        self.emotion_failed.connect(self._apply_emotion_failure)
        self.voice_transcribed.connect(self._apply_voice_transcript)
        self.voice_failed.connect(self._apply_voice_failure)

    @Property(bool, notify=state_changed)
    def age_confirmed(self) -> bool:
        return self._age_confirmed

    @Property(QObject, constant=True)
    def mood(self) -> MoodTracker:
        return self._mood

    @Slot(bool)
    def set_mood_enabled(self, enabled: bool) -> None:
        self._settings.setValue("mood/enabled", enabled)
        self._mood.set_enabled(enabled)

    @Property(bool, notify=state_changed)
    def camera_enabled(self) -> bool:
        return self._camera_enabled

    @Property(str, notify=state_changed)
    def expression_phrase(self) -> str:
        return EXPRESSION_PHRASES.get(self._emotion_label.casefold(), "No clear reading")

    @Property(bool, notify=state_changed)
    def voice_is_idle(self) -> bool:
        return self._voice_status == IDLE_VOICE

    @Property(dict, constant=True)
    def check_in_choices(self) -> dict[str, list[str]]:
        return CHECK_IN_CHOICES

    @Property(str, notify=state_changed)
    def status(self) -> str:
        return self._status

    @Property(str, notify=state_changed)
    def provider_label(self) -> str:
        return self._provider_label

    @Property(str, notify=state_changed)
    def last_response_source(self) -> str:
        return self._last_response_source

    @Property(bool, notify=state_changed)
    def connection_test_running(self) -> bool:
        return self._connection_test_running

    @Property(str, constant=True)
    def secrets_file_location(self) -> str:
        return str(secrets_file_path())

    @Property(bool, notify=state_changed)
    def is_thinking(self) -> bool:
        return self._is_thinking

    @Property(str, notify=state_changed)
    def voice_status(self) -> str:
        return self._voice_status

    @Property(list, notify=state_changed)
    def camera_devices(self) -> list[dict[str, str]]:
        return self._camera_devices

    @Property(int, notify=state_changed)
    def selected_camera_index(self) -> int:
        for index, item in enumerate(self._camera_devices):
            if item["id"] == self._selected_camera_id:
                return index
        selected_name = self._selected_camera_name.strip().casefold()
        if selected_name:
            for index, item in enumerate(self._camera_devices):
                if item["name"].strip().casefold() == selected_name:
                    return index
        return 0 if self._camera_devices else -1

    @Property(str, notify=state_changed)
    def selected_camera_name(self) -> str:
        return self._selected_camera_name

    @Property(str, notify=state_changed)
    def camera_status(self) -> str:
        return self._camera_status

    @Property(str, notify=state_changed)
    def camera_mode(self) -> str:
        return self._camera_mode

    @Property(str, notify=state_changed)
    def shared_preview_backend(self) -> str:
        """Renderer selected for WinRT frames; `painted` is an emergency rollback."""

        return self._shared_preview_backend

    @Property(bool, notify=state_changed)
    def preview_probe_complete(self) -> bool:
        return self._preview_pixels_verified or self._preview_probe_attempts >= 3

    @Property(str, notify=state_changed)
    def preview_integrity_status(self) -> str:
        return self._preview_integrity_status

    @Property(bool, notify=state_changed)
    def camera_live(self) -> bool:
        return self._camera_live

    @Property(bool, notify=state_changed)
    def qt_camera_enabled(self) -> bool:
        return self._qt_camera_enabled

    @Property(str, notify=state_changed)
    def emotion_label(self) -> str:
        return self._emotion_label

    @Property(float, notify=state_changed)
    def emotion_confidence(self) -> float:
        return self._emotion_confidence

    @Property(str, notify=state_changed)
    def emotion_status(self) -> str:
        return self._emotion_status

    @Property(str, notify=state_changed)
    def emotion_dimensions_summary(self) -> str:
        if (
            not self._emotion_dimensions_supported
            or self._emotion_valence is None
            or self._emotion_arousal is None
        ):
            return ""
        return (
            f"Valence {self._emotion_valence:+.2f}  ·  "
            f"Arousal {self._emotion_arousal:+.2f}"
        )

    @Property(list, notify=state_changed)
    def landmark_overlay(self) -> list[dict[str, float | str]]:
        return self._landmark_overlay

    @Property(list, notify=state_changed)
    def landmark_connections(self) -> list[dict[str, float | str]]:
        return self._landmark_connections

    @Property(float, notify=state_changed)
    def emotion_frame_aspect(self) -> float:
        return self._emotion_frame_aspect

    @Property(str, notify=state_changed)
    def emotion_history_summary(self) -> str:
        return self._emotion_history_summary

    @Property(bool, notify=state_changed)
    def emotion_can_correct(self) -> bool:
        return self._emotion_can_correct

    @Property(str, notify=state_changed)
    def emotion_feedback_status(self) -> str:
        return self._emotion_feedback_status

    @Property(list, constant=True)
    def expression_correction_labels(self) -> list[str]:
        return [
            "Anger",
            "Contempt",
            "Disgust",
            "Fear",
            "Happiness",
            "Neutral",
            "Sadness",
            "Surprise",
        ]

    @Property(bool, constant=True)
    def system_reduces_motion(self) -> bool:
        return system.reduces_motion()

    @Property(bool, notify=state_changed)
    def personal_calibration_enabled(self) -> bool:
        return self._personal_calibration_enabled

    @Property(str, notify=state_changed)
    def personal_calibration_summary(self) -> str:
        return self._personal_calibration_summary

    @Property(QObject, constant=True)
    def conversation_model(self) -> MessageListModel:
        return self._message_model

    def _refresh_messages(self) -> None:
        messages = list(self._history)
        if self._pending_message:
            messages.append(("user", self._pending_message))
            messages.append(("assistant", self._streaming_reply or "Thinking…"))
        self._message_model.sync(messages)

    @Property(str, notify=state_changed)
    def check_in_summary(self) -> str:
        items = self._service.list_check_ins()[:5]
        if not items:
            return "No check-ins yet. Your first one stays on this PC."
        return "\n".join(
            f"{item.created_at.astimezone().strftime('%d %b %H:%M')}  "
            + ", ".join(
                f"{name} {CHECK_IN_CHOICES[name.casefold()][value - 1].casefold()}"
                for name, value in (
                    ("Mood", item.mood),
                    ("Energy", item.energy),
                    ("Stress", item.stress),
                )
            )
            for item in items
        )

    @Slot(bool)
    def set_age_confirmed(self, confirmed: bool) -> None:
        was_confirmed = self._age_confirmed
        self._age_confirmed = confirmed
        self._settings.setValue("profile/age_confirmed", confirmed)
        self._status = (
            "Ready when you are."
            if confirmed
            else "Confirm that you are 18+ to send messages or save check-ins."
        )
        self.state_changed.emit()
        if confirmed and not was_confirmed:
            self._start_camera_if_allowed()
            self.resume_session()

    @Slot()
    def clear_status(self) -> None:
        """Forget the last message when another page opens, unless a reply is on its way."""

        if not self._is_thinking and self._status:
            self._status = ""
            self.state_changed.emit()

    @Slot()
    def resume_session(self) -> None:
        """Open a conversation once per launch, for someone who has confirmed their age."""

        if self._age_confirmed and not self._session_initialization_started:
            self._initialize_session()

    def _initialize_session(self) -> None:
        self._session_initialization_started = True
        if self._conversation_id is None:
            self._conversation_id = self._service.create_conversation("TherapAI session").id
        self._history.append(("assistant", self._service.greet(self._conversation_id)))
        self._refresh_messages()
        self.state_changed.emit()

    @Slot()
    def reload_chat_secrets(self) -> None:
        provider, label = desktop_chat_provider_from_secrets()
        self._service.set_chat_model(provider)
        self._provider_label = label
        self._secrets_signature = self._current_secrets_signature()
        self._status = (
            "Gemini credentials loaded from the user-only secrets file."
            if label.startswith("Gemini")
            else (
                f"No usable Gemini key found at {secrets_file_path()}. "
                "Cloud chat is unavailable until it is configured; local mode is optional."
            )
        )
        self.state_changed.emit()

    def _current_secrets_signature(self) -> tuple[bool, int, int]:
        path = secrets_file_path()
        try:
            metadata = path.stat()
        except OSError:
            return False, 0, 0
        return True, metadata.st_mtime_ns, metadata.st_size

    @Slot()
    def _reload_secrets_if_changed(self) -> None:
        signature = self._current_secrets_signature()
        if signature == self._secrets_signature:
            return
        self._secrets_signature = signature
        self.reload_chat_secrets()

    @Slot()
    def test_chat_connection(self) -> None:
        if self._connection_test_running:
            return
        self._connection_test_running = True
        self._status = "Testing Gemini without saving a chat message…"
        self.state_changed.emit()
        future = self._executor.submit(test_gemini_connection_from_secrets)
        future.add_done_callback(self._handle_connection_test_future)

    def _handle_connection_test_future(self, future: Future[Any]) -> None:
        try:
            future.result()
        except Exception as exc:
            self.connection_test_failed.emit(str(exc))
        else:
            self.connection_test_completed.emit()

    @Slot()
    def _apply_connection_test_success(self) -> None:
        self._connection_test_running = False
        self._status = "Gemini connection verified. The diagnostic prompt was not retained."
        self.state_changed.emit()

    @Slot(str)
    def _apply_connection_test_failure(self, message: str) -> None:
        self._connection_test_running = False
        self._status = f"Gemini connection test failed: {message}"
        self.state_changed.emit()

    @Slot()
    def use_local_mode(self) -> None:
        provider, label = local_chat_provider()
        self._service.set_chat_model(provider)
        self._provider_label = label
        self._status = (
            "Using the installed local AI model."
            if label.startswith("Local AI")
            else "Using the built-in offline companion. No cloud connection is required."
        )
        self.state_changed.emit()

    def _eligible(self) -> bool:
        if self._age_confirmed:
            return True
        self._status = "Confirm that you are 18+ to send messages or save check-ins."
        self.state_changed.emit()
        return False

    @Slot(int, int, int, str, result=bool)
    def save_check_in(self, mood: int, energy: int, stress: int, note: str) -> bool:
        """Save the answers, or return False so the page keeps them. 0 means not answered."""

        if not self._eligible():
            return False
        answers = {"mood": mood, "energy": energy, "stress": stress}
        missing = [name for name, value in answers.items() if not 1 <= value <= 5]
        if missing:
            self._status = f"Choose an answer for {' and '.join(missing)} first."
            self.state_changed.emit()
            return False
        self._service.create_check_in(mood, energy, stress, note)
        self._status = "Check-in saved on this PC."
        self.state_changed.emit()
        return True

    @Slot(str, result=bool)
    def send_message(self, content: str) -> bool:
        """Start sending, or return False so the caller keeps the text."""

        if not self._eligible() or not content.strip() or self._is_thinking:
            return False
        self._interrupt_speech()
        self._mood.said(content)
        if self._conversation_id is None:
            self._conversation_id = self._service.create_conversation().id
        wellbeing_context = self._wellbeing_context()
        self._pending_message = content.strip()
        self._streaming_reply = ""
        self._is_thinking = True
        self._status = "TherapAI is thinking…"
        self._refresh_messages()
        self.state_changed.emit()
        future = self._executor.submit(
            self._service.send_message_stream,
            self._conversation_id,
            content,
            wellbeing_context,
            self.chat_chunk.emit,
        )
        future.add_done_callback(self._handle_chat_future)
        return True

    def _wellbeing_context(self) -> str | None:
        """Build bounded, user-correctable context for the next model turn."""

        context: list[str] = [
            "The following is private context supplied by the TherapAI client. Explicit user "
            "statements always outrank inferred signals. Never diagnose from these values."
        ]
        check_ins = self._service.list_check_ins()
        if check_ins:
            latest = check_ins[0]
            context.append(
                "Latest explicit check-in: "
                f"mood {latest.mood}/5, energy {latest.energy}/5, stress {latest.stress}/5."
            )
        reading_age = monotonic() - self._last_emotion_reading_at
        correction_age = monotonic() - self._last_user_correction_at
        correction_is_fresh = (
            self._last_user_correction_at > 0 and correction_age <= 10
        )
        if correction_is_fresh:
            context.append(
                "Explicit user correction of the latest on-device facial-expression "
                f"observation: the visible expression should be labeled "
                f"{self._last_user_correction_label} ({correction_age:.1f} seconds old). "
                "This correction outranks the model output, "
                "but it still describes a visible expression rather than proving an internal "
                "emotional state."
            )
        if (
            not correction_is_fresh
            and self._last_emotion_reading_at > 0
            and reading_age <= 10
            and self._emotion_confidence > 0
            and self._emotion_is_stable
            and self._emotion_label.casefold()
            not in {"unknown", "uncertain", "no face detected", "no reading yet"}
        ):
            dimensional_context = ""
            if (
                self._emotion_dimensions_supported
                and self._emotion_valence is not None
                and self._emotion_arousal is not None
            ):
                dimensional_context = (
                    f", valence {self._emotion_valence:+.2f}, "
                    f"arousal {self._emotion_arousal:+.2f}"
                )
            context.append(
                "Single stable on-device facial-expression observation aggregated from recent "
                f"frames immediately before this message: {self._emotion_label} "
                f"({self._emotion_confidence:.0%} model confidence, "
                f"{self._emotion_quality_score:.0%} frame quality{dimensional_context}, "
                f"{reading_age:.1f} seconds old; model {self._emotion_model_version}). "
                "This describes a visible expression pattern, not the user's internal emotional "
                "state. Treat it as noisy optional context and ask rather than assert."
            )
        return "\n".join(context) if len(context) > 1 else None

    @Slot(str)
    def _apply_chat_chunk(self, cumulative_content: str) -> None:
        if not self._is_thinking or self._discard_next_reply:
            return
        self._streaming_reply = cumulative_content
        self._status = "TherapAI is responding…"
        self._refresh_messages()
        self.state_changed.emit()

    def _handle_chat_future(self, future: Future[Any]) -> None:
        try:
            reply = future.result()
        except (
            Exception
        ) as exc:  # Provider errors must be presented without crashing the Qt process.
            self.chat_failed.emit(str(exc))
            return
        self.chat_completed.emit(reply.content, reply.reason or "", reply.safety_routed)

    @Slot(str, str, bool)
    def _apply_chat_result(self, content: str, reason: str, safety_routed: bool) -> None:
        if self._drop_reply_to_deleted_chat():
            return
        if self._pending_message:
            self._history.append(("user", self._pending_message))
        self._history.append(("assistant", content))
        self._pending_message = ""
        self._streaming_reply = ""
        self._refresh_messages()
        self._is_thinking = False
        if safety_routed:
            self._last_response_source = "TherapAI safety route"
            self._status = "Support message shown. Consider reaching someone you trust now."
        elif reason.startswith("provider_fallback:"):
            _, answered_by, provider_error = reason.split(":", 2)
            self._last_response_source = answered_by
            self._status = f"{answered_by} answered instead. {provider_error}"
        else:
            self._last_response_source = (
                self._provider_label.partition(" ·")[0]
                if self._provider_label.startswith("Gemini")
                else self._provider_label
            )
            self._status = f"Answered by {self._last_response_source}. Saved on this PC."
        if self._speak_next_reply:
            self._speak_next_reply = False
            self._speaking_reply = True
            self._voice_status = "TherapAI is speaking…"
            self._speech.say(content)
        self.state_changed.emit()

    def _drop_reply_to_deleted_chat(self) -> bool:
        """Finish the request that was running when its conversation was deleted."""

        if not self._discard_next_reply:
            return False
        self._discard_next_reply = False
        self._is_thinking = False
        self._speak_next_reply = False
        self._streaming_reply = ""
        self._refresh_messages()
        self.state_changed.emit()
        return True

    @Slot(str)
    def _apply_chat_failure(self, message: str) -> None:
        if self._drop_reply_to_deleted_chat():
            return
        if self._pending_message:
            self.message_returned.emit(self._pending_message)
        self._pending_message = ""
        self._streaming_reply = ""
        self._refresh_messages()
        self._is_thinking = False
        self._speak_next_reply = False
        self._status = f"Chat connection failed: {message}"
        self.state_changed.emit()

    @Slot(str)
    def analyze_emotion_frame(self, image_path: str) -> None:
        """Analyze an ephemeral QML camera snapshot without persisting the frame."""

        if self._emotion_busy:
            return
        self._emotion_busy = True
        future = self._executor.submit(self._emotion_analyzer.analyze_file, image_path)
        future.add_done_callback(lambda result: self._handle_emotion_future(result, image_path))

    @Slot(QVideoSink)
    def attach_video_sink(self, sink: QVideoSink | None) -> None:
        """Attach the QML sink used by normal Qt camera preview and analysis."""

        if sink is self._video_sink:
            return
        previous_sink = self._video_sink
        if previous_sink is not None and self._video_sink_is_usable():
            try:
                previous_sink.videoFrameChanged.disconnect(self._on_video_frame)
            except (RuntimeError, TypeError):
                pass
        if self._video_sink_destroy_signal is not None and isValid(
            self._video_sink_destroy_signal
        ):
            try:
                self._video_sink_destroy_signal.destroyed.disconnect(
                    self._on_video_sink_destroyed
                )
            except (RuntimeError, TypeError):
                pass
        self._video_sink = sink
        self._video_sink_destroy_signal = None
        if sink is None:
            self._camera_frame_watchdog.stop()
            self._shared_camera.stop()
            return
        self._camera_frame_seen = False
        self._camera_live = False
        self._last_camera_frame_at = 0.0
        sink.videoFrameChanged.connect(self._on_video_frame)
        sink.destroyed.connect(self._on_video_sink_destroyed)
        self._video_sink_destroy_signal = sink
        self._start_camera_if_allowed()
        self.state_changed.emit()

    def _start_camera_if_allowed(self) -> None:
        if not self._camera_enabled or not self._age_confirmed:
            return
        if self._video_sink_is_usable():
            self._start_preferred_camera()
            self._camera_frame_watchdog.start()
        elif self._video_sink is not None:
            self.camera_bridge_failed()

    @Slot(bool)
    def set_camera_enabled(self, enabled: bool) -> None:
        """Turn the camera on or off and remember the choice."""

        self._camera_enabled = enabled
        self._settings.setValue("camera/enabled", enabled)
        if enabled:
            self._camera_status = "Opening the camera…"
            self._camera_recovery_attempts = 0
            self._start_camera_if_allowed()
            self.state_changed.emit()
            return
        self._camera_frame_watchdog.stop()
        self._model_result_watchdog.stop()
        self._shared_camera_retry_timer.stop()
        self._shared_camera.stop()
        self._shared_camera_generation = -1  # Frames still on their way are ignored.
        self._qt_camera_enabled = False
        self._camera_mode = "off"
        self._camera_live = False
        self._camera_frame_seen = False
        self._camera_status = "Camera is off."
        self._forget_expression()
        self.state_changed.emit()

    def _forget_expression(self) -> None:
        """Drop the current reading so it is neither shown nor sent with a message."""

        self._emotion_label = NO_READING
        self._emotion_confidence = 0.0
        self._emotion_is_stable = False
        self._emotion_status = "Current expression results will appear here."
        self._mood.forget_face()
        self._emotion_valence = None
        self._emotion_arousal = None
        self._emotion_dimensions_supported = False
        self._emotion_can_correct = False
        self._emotion_feedback_status = ""
        self._current_emotion_observation_id = None
        self._last_emotion_reading_at = 0.0
        self._last_user_correction_label = ""
        self._last_user_correction_at = 0.0
        self._landmark_overlay = []
        self._landmark_connections = []

    def _start_preferred_camera(self) -> None:
        """Use the normal Qt path first; shared capture is only a contention fallback."""

        self._camera_attempt_started_at = monotonic()
        self._camera_live = False
        self._preview_probe_attempts = 0
        self._preview_pixels_verified = False
        self._preview_integrity_status = "Using the local camera preview."
        self._enable_qt_camera("Opening local camera preview and expression analysis…")

    def _start_shared_camera(self, reason: str) -> None:
        """Use Windows shared capture only after the normal camera route cannot run."""

        if not self._shared_camera.available:
            self._camera_mode = "qt"
            self._qt_camera_enabled = True
            self._camera_status = f"{reason} Windows shared camera support is unavailable."
            self.state_changed.emit()
            return
        if self._video_sink_is_usable():
            self._shared_preview_backend = self._preferred_shared_preview_backend
        self._camera_mode = "initializing"
        self._camera_status = f"{reason} Requesting shared camera access from Windows…"
        self._qt_camera_enabled = False
        self._camera_attempt_started_at = monotonic()
        logger.info("Requesting Windows shared-camera access after Qt camera fallback: %s", reason)
        self._shared_camera_generation = self._shared_camera.start(
            self._selected_camera_id,
            self._selected_camera_name,
        )
        self.state_changed.emit()

    def _video_sink_is_usable(self) -> bool:
        """Avoid calling a Python wrapper whose QML-owned Qt object has been destroyed."""

        if self._video_sink is None:
            return False
        try:
            return isValid(self._video_sink)
        except TypeError:
            # Test doubles and future adapters can supply a compatible Python sink.
            return True

    @Slot(QObject)
    def _on_video_sink_destroyed(self, _object: QObject) -> None:
        """Keep incoming shared frames safe if QML tears down its native sink."""

        self._video_sink = None
        self._video_sink_destroy_signal = None
        if self._camera_mode == "shared":
            self._activate_painted_shared_preview(
                "Native camera preview was recreated; using compatibility rendering."
            )

    def _activate_painted_shared_preview(self, reason: str) -> None:
        """Show shared frames without depending on an invalid QML video sink."""

        if self._shared_preview_backend == "painted":
            return
        self._shared_preview_backend = "painted"
        self._preview_integrity_status = reason
        self._camera_status = (
            f"Shared camera live · {self._selected_camera_name or 'camera'} · compatibility preview"
        )
        logger.warning("Shared preview switched to painted compatibility path: %s", reason)
        self.state_changed.emit()

    @Slot(list, int)
    def _apply_camera_devices(self, devices: list[Any], generation: int) -> None:
        if generation != self._shared_camera_generation:
            return
        normalized = [
            {"id": str(item.get("id", "")), "name": str(item.get("name", "Camera"))}
            for item in devices
            if isinstance(item, dict) and item.get("id")
        ]
        self._camera_devices = normalized
        if normalized and not any(
            item["id"] == self._selected_camera_id for item in normalized
        ):
            self._selected_camera_id = normalized[0]["id"]
            self._selected_camera_name = normalized[0]["name"]
        self.state_changed.emit()

    @Slot(list)
    def sync_qt_camera_devices(self, devices: list[Any]) -> None:
        """Keep selection usable even when WinRT enumeration itself is unavailable."""

        if self._camera_mode == "shared" and self._camera_devices:
            return
        normalized = [
            {"id": str(item.get("id", "")), "name": str(item.get("name", "Camera"))}
            for item in devices
            if isinstance(item, dict) and item.get("name")
        ]
        if not normalized:
            return
        self._camera_devices = normalized
        if not self._selected_camera_name:
            self._selected_camera_id = normalized[0]["id"]
            self._selected_camera_name = normalized[0]["name"]
        self.state_changed.emit()

    @Slot(str, str, int)
    def _apply_shared_camera_started(self, device_id: str, name: str, generation: int) -> None:
        if generation != self._shared_camera_generation:
            return
        self._selected_camera_id = device_id
        self._selected_camera_name = name
        self._settings.setValue("camera/device_id", device_id)
        self._settings.setValue("camera/device_name", name)
        self._camera_mode = "shared"
        self._qt_camera_enabled = False
        self._camera_status = f"Shared camera active · {name}"
        self._camera_recovery_attempts = 0
        logger.info("Shared-camera backend active: %s", name)
        self.state_changed.emit()

    @Slot(object, int)
    def _apply_shared_camera_frame(self, image: Any, generation: int) -> None:
        if generation != self._shared_camera_generation:
            return
        first_shared_frame = not self._camera_frame_seen
        frame = QVideoFrame(image)
        if not frame.isValid():
            return
        use_native_sink = (
            self._shared_preview_backend == "video_sink" and self._video_sink_is_usable()
        )
        active_sink = self._video_sink
        if use_native_sink and active_sink is not None:
            # QVideoSink/VideoOutput renders through Qt's native scene graph. This removes the
            # Python QQuickPaintedItem from the normal frame path while retaining the same sink
            # used by Qt camera fallback and local analysis.
            try:
                active_sink.setVideoFrame(frame)
                preview_published = True
            except RuntimeError:
                # The QML-owned sink can disappear while a WinRT reader is still producing
                # frames. Do not let that render-only failure stop camera analysis.
                logger.exception("Native shared-camera preview sink became unavailable")
                self._video_sink = None
                self._activate_painted_shared_preview(
                    "Native preview was unavailable; compatibility preview is active."
                )
                use_native_sink = False
                preview_published = SharedCameraView.publish_frame(image)
        else:
            if self._shared_preview_backend == "video_sink":
                self._activate_painted_shared_preview(
                    "Native preview was unavailable; compatibility preview is active."
                )
            preview_published = SharedCameraView.publish_frame(image)
        if first_shared_frame:
            sample = image.scaled(8, 8)
            luminance = [
                sample.pixelColor(x, y).lightness()
                for y in range(sample.height())
                for x in range(sample.width())
            ]
            logger.info(
                "First shared-camera preview frame received: %dx%d, format=%s, "
                "sample-range=%d..%d",
                image.width(),
                image.height(),
                image.format().name,
                min(luminance, default=0),
                max(luminance, default=0),
            )
            if not preview_published:
                logger.warning("Shared-camera frame arrived before the painted view existed")
        # setVideoFrame emits videoFrameChanged, which is already connected to analysis. The
        # painted fallback has no sink signal, so it forwards the same frame explicitly.
        if not use_native_sink:
            self._on_video_frame(frame)

    @Slot(object)
    def inspect_preview_image(self, image: Any) -> None:
        """Verify the rendered shared preview from a reduced in-memory QML snapshot."""

        if (
            self._camera_mode != "shared"
            or self._shared_preview_backend != "video_sink"
            or self.preview_probe_complete
        ):
            return
        self._preview_probe_attempts += 1
        metrics = preview_pixel_metrics(image)
        if metrics["pixels_visible"]:
            self._preview_pixels_verified = True
            self._preview_integrity_status = "Rendered camera pixels verified locally."
            self._camera_status = (
                f"Shared camera live · {self._selected_camera_name or 'camera'} · preview verified"
            )
            logger.info("Shared preview pixel verification passed: %s", metrics)
        elif self._preview_probe_attempts >= 3:
            self._preview_integrity_status = (
                "Camera frames are arriving, but the rendered preview appears background-only."
            )
            self._camera_status = "Shared camera frames active · preview pixels not visible"
            logger.warning("Shared preview pixel verification failed: %s", metrics)
        else:
            self._preview_integrity_status = (
                f"Checking rendered camera pixels ({self._preview_probe_attempts}/3)."
            )
        self.state_changed.emit()

    @Slot(str, int)
    def _apply_shared_camera_failure(self, message: str, generation: int) -> None:
        if generation != self._shared_camera_generation:
            return
        # This path was selected only after the normal Qt route could not provide
        # frames. If the meeting client still owns the device, keep retrying the
        # share-compatible backend instead of reopening a competing Qt capture.
        self._camera_mode = "shared"
        self._qt_camera_enabled = False
        self._camera_live = False
        self._camera_status = f"{message} Retrying shared camera access…"
        logger.warning("Shared-camera access failed; retry scheduled: %s", message)
        self._shared_camera_retry_timer.start()
        self.state_changed.emit()

    @Slot()
    def _restart_shared_camera_after_failure(self) -> None:
        if self._camera_mode == "shared" and not self._camera_live:
            self._start_shared_camera("Shared camera reconnecting.")

    def _enable_qt_camera(self, reason: str) -> None:
        self._shared_camera.stop()
        self._camera_mode = "qt"
        self._camera_status = reason
        self._qt_camera_enabled = True
        self._camera_attempt_started_at = monotonic()
        self._last_camera_frame_at = 0.0
        self._camera_live = False
        self.camera_restart_requested.emit()
        self.state_changed.emit()

    @Slot(str)
    def select_camera(self, device_id: str) -> None:
        selected = next(
            (item for item in self._camera_devices if item["id"] == device_id),
            None,
        )
        if selected is None:
            return
        self._selected_camera_id = selected["id"]
        self._selected_camera_name = selected["name"]
        self._settings.setValue("camera/device_id", self._selected_camera_id)
        self._settings.setValue("camera/device_name", self._selected_camera_name)
        self._camera_recovery_attempts = 0
        self._start_camera_if_allowed()
        self.state_changed.emit()

    @Slot()
    def retry_camera(self) -> None:
        self._camera_recovery_attempts = 0
        self._start_camera_if_allowed()
        self.state_changed.emit()

    @Slot(str)
    def report_qt_camera_error(self, message: str) -> None:
        detail = message.strip() or "The Qt camera backend reported an unknown error."
        if self._camera_mode != "qt":
            return
        self._camera_live = False
        self._emotion_status = "Camera input is unavailable; local expression analysis is paused."
        if self._shared_camera.available:
            self._start_shared_camera(f"Qt camera error: {detail}")
            return
        self._camera_status = f"Qt camera error: {detail}"
        self.state_changed.emit()

    def _note_camera_frame(self) -> None:
        self._last_camera_frame_at = monotonic()
        if self._camera_live:
            return
        self._camera_live = True
        self._camera_frame_seen = True
        self._camera_recovery_attempts = 0
        if self._camera_mode == "shared":
            self._camera_status = f"Shared camera live · {self._selected_camera_name or 'camera'}"
        else:
            self._camera_status = f"Camera live · {self._selected_camera_name or 'system default'}"
        self.state_changed.emit()

    def _on_video_frame(self, frame: Any) -> None:
        now = monotonic()
        if not self._camera_enabled or not frame.isValid():
            return
        self._note_camera_frame()
        if self._is_thinking or self._emotion_busy or now < self._next_emotion_frame_at:
            return
        if self._emotion_label == NO_READING:
            self._model_result_watchdog.start()
        # A short rolling window needs several recent frames, while the busy guard prevents
        # inference from backing up on slower CPUs.
        # Face mesh, hand landmarks, and ONNX inference all run locally. Sampling at
        # roughly 1.5 FPS keeps the mesh responsive while avoiding sustained CPU/GIL
        # pressure that can make the QML dashboard feel unresponsive on normal PCs.
        self._next_emotion_frame_at = now + 0.65
        image = frame.toImage()
        if image.isNull():
            self._emotion_status = "The live camera frame could not be decoded."
            self.state_changed.emit()
            return
        self._emotion_busy = True
        future = self._executor.submit(self._analyze_qimage, image.copy())
        future.add_done_callback(self._handle_emotion_image_future)

    @Slot(QVideoFrame)
    def analyze_video_frame(self, frame: QVideoFrame) -> None:
        """Receive a QML QVideoSink frame and pass it through the throttled local pipeline."""

        self._on_video_frame(frame)

    @Slot()
    def camera_bridge_failed(self) -> None:
        logger.warning("The camera view is missing, so the camera was not opened")
        self._camera_status = (
            "The camera picture could not be shown. Close TherapAI and open it again."
        )
        self._emotion_status = "The local camera-analysis connection is unavailable."
        self.state_changed.emit()

    @Slot()
    def _camera_frame_timed_out(self) -> None:
        if not self._video_sink_is_usable() and self._camera_mode != "shared":
            return
        now = monotonic()
        last_activity = self._last_camera_frame_at or self._camera_attempt_started_at
        if now - last_activity < 6.0:
            return
        self._camera_live = False
        self._camera_recovery_attempts += 1
        logger.warning(
            "Camera frame watchdog timed out in %s mode (attempt %d)",
            self._camera_mode,
            self._camera_recovery_attempts,
        )
        self._emotion_status = "Camera frames stopped; local expression analysis is reconnecting."
        if self._camera_mode == "shared":
            self._camera_status = "Shared camera stalled · reconnecting…"
            self._start_shared_camera("Shared camera stalled.")
            return
        if self._camera_mode == "qt" and self._shared_camera.available:
            self._start_shared_camera("Local camera produced no frames.")
            return
        self._camera_status = "Camera produced no frames · restarting the Qt capture…"
        self._camera_attempt_started_at = now
        self.camera_restart_requested.emit()
        self.state_changed.emit()

    @Slot()
    def _model_result_timed_out(self) -> None:
        if self._emotion_label != NO_READING:
            return
        self._emotion_status = "A camera frame arrived, but the local model returned no result."
        self.state_changed.emit()

    def _analyze_qimage(self, image: Any) -> Any:
        """Convert a Qt-owned frame directly to BGR memory for local inference."""

        return self._emotion_analyzer.analyze_frame(
            qimage_to_bgr(image), maximum_edge=EmotionAnalyzer.LIVE_MAXIMUM_EDGE
        )

    def _handle_emotion_image_future(self, future: Future[Any]) -> None:
        try:
            reading = future.result()
        except Exception as exc:
            self.emotion_failed.emit(str(exc))
        else:
            self.emotion_completed.emit(
                reading.label,
                reading.confidence,
                reading.frame_aspect,
                reading.scores,
                reading.overlay,
                reading.connections,
                reading.metadata(),
            )
        finally:
            self._emotion_busy = False

    @Slot(object)
    def analyze_emotion_image(self, image: Any) -> None:
        """Persist a QML grab only long enough for the Python model to read it."""

        if image is None:
            return
        descriptor, image_path = tempfile.mkstemp(prefix="therapai-frame-", suffix=".png")
        os.close(descriptor)
        if not image.save(image_path, "PNG"):
            Path(image_path).unlink(missing_ok=True)
            self._emotion_status = "The camera snapshot could not be prepared."
            self.state_changed.emit()
            return
        self.analyze_emotion_frame(image_path)

    def _handle_emotion_future(self, future: Future[Any], image_path: str) -> None:
        try:
            reading = future.result()
        except Exception as exc:  # Optional vision packages/model failures stay in the UI.
            self.emotion_failed.emit(str(exc))
        else:
            self.emotion_completed.emit(
                reading.label,
                reading.confidence,
                reading.frame_aspect,
                reading.scores,
                reading.overlay,
                reading.connections,
                reading.metadata(),
            )
        finally:
            self._emotion_busy = False
            try:
                Path(image_path).unlink(missing_ok=True)
            except OSError:
                pass

    @Slot(str, float, float, dict, list, list, dict)
    def _apply_emotion_result(
        self,
        label: str,
        confidence: float,
        frame_aspect: float,
        scores: dict[str, float],
        overlay: list[Any],
        connections: list[Any],
        metadata: dict[str, Any],
    ) -> None:
        if not self._camera_enabled:
            return
        self._emotion_label = label
        self._emotion_user_corrected = False
        self._emotion_can_correct = False
        self._current_emotion_observation_id = None
        self._emotion_uncalibrated_label = str(
            metadata.get("uncalibrated_label", label)
        ).casefold()
        self._model_result_watchdog.stop()
        self._emotion_confidence = confidence
        self._emotion_frame_aspect = frame_aspect
        self._landmark_overlay = overlay
        self._landmark_connections = connections
        self._emotion_is_stable = bool(metadata.get("stable", False))
        self._emotion_decision_state = str(metadata.get("decision_state", "unknown"))
        self._emotion_model_version = str(metadata.get("model_version", "unknown"))
        self._emotion_quality_score = float(metadata.get("quality_score", 0.0))
        self._emotion_dimensions_supported = bool(
            metadata.get("affect_dimensions_supported", False)
        )
        valence = metadata.get("valence")
        arousal = metadata.get("arousal")
        self._emotion_valence = (
            float(valence)
            if self._emotion_dimensions_supported and isinstance(valence, int | float)
            else None
        )
        self._emotion_arousal = (
            float(arousal)
            if self._emotion_dimensions_supported and isinstance(arousal, int | float)
            else None
        )
        if confidence > 0 and scores:
            # The graph follows every usable picture, so it moves before a label settles.
            self._mood.face(scores)
        quality_reason = str(metadata.get("quality_reason", "No stable reading yet."))
        is_abstention = label.casefold() in {
            "unknown",
            "uncertain",
            "no face detected",
            "no reading yet",
        }
        if not self._emotion_is_stable or is_abstention or confidence <= 0:
            self._last_emotion_reading_at = 0.0
            self._emotion_status = quality_reason
        else:
            self._last_emotion_reading_at = monotonic()
            stored_scores = dict(scores)
            stored_scores["observation_quality"] = max(
                0.0, min(1.0, self._emotion_quality_score)
            )
            quality_metrics = metadata.get("quality_metrics", {})
            if isinstance(quality_metrics, dict):
                metric_scales = {
                    "face_area_ratio": 1.0,
                    "brightness": 255.0,
                    "sharpness": 200.0,
                    "roll_degrees": 90.0,
                    "yaw_ratio": 1.0,
                    "edge_clearance": 0.25,
                    "eye_separation_ratio": 1.0,
                }
                for metric_name, scale in metric_scales.items():
                    raw_value = quality_metrics.get(metric_name)
                    if isinstance(raw_value, int | float):
                        stored_scores[f"quality_{metric_name}"] = max(
                            0.0,
                            min(1.0, abs(float(raw_value)) / scale),
                        )
            if self._emotion_dimensions_supported and self._emotion_valence is not None:
                stored_scores["valence_01"] = (self._emotion_valence + 1.0) / 2.0
            if self._emotion_dimensions_supported and self._emotion_arousal is not None:
                stored_scores["arousal_01"] = (self._emotion_arousal + 1.0) / 2.0
            calibration_applied = bool(metadata.get("calibration_applied", False))
            calibration_examples = int(metadata.get("calibration_examples", 0))
            calibration_strength = float(metadata.get("calibration_strength", 0.0))
            stored_scores["personal_calibration_applied"] = (
                1.0 if calibration_applied else 0.0
            )
            stored_scores["personal_calibration_strength"] = max(
                0.0, min(1.0, calibration_strength)
            )
            stored_scores["personal_calibration_examples_01"] = max(
                0.0, min(1.0, calibration_examples / 20.0)
            )
            try:
                observation = self._service.record_expression_observation(
                    label,
                    confidence,
                    stored_scores,
                    self._emotion_model_version,
                )
            except Exception as exc:
                self._emotion_status = f"{confidence * 100:.0f}% confidence · save failed: {exc}"
            else:
                self._current_emotion_observation_id = observation.id
                self._emotion_can_correct = True
                observed_at = observation.created_at.astimezone().strftime("%H:%M:%S")
                alignment_label = (
                    " · aligned" if bool(metadata.get("alignment_applied", False)) else ""
                )
                self._emotion_status = (
                    f"Stable {confidence * 100:.0f}% · quality "
                    f"{self._emotion_quality_score * 100:.0f}%{alignment_label} · "
                    f"saved at {observed_at}"
                )
                if calibration_applied:
                    self._emotion_status += (
                        f" · personalized from {calibration_examples} corrections"
                    )
                self._emotion_history_summary = self._format_emotion_history()
        self.state_changed.emit()

    @Slot(str)
    def _apply_emotion_failure(self, message: str) -> None:
        if not self._camera_enabled:
            return
        self._model_result_watchdog.stop()
        self._landmark_overlay = []
        self._landmark_connections = []
        self._emotion_is_stable = False
        self._emotion_dimensions_supported = False
        self._emotion_valence = None
        self._emotion_arousal = None
        self._emotion_can_correct = False
        self._current_emotion_observation_id = None
        self._emotion_user_corrected = False
        self._last_emotion_reading_at = 0.0
        self._emotion_status = message
        self.state_changed.emit()

    def _refresh_personal_calibration(self) -> None:
        # A correction describes one model's mistakes, so it says nothing about another model.
        corrections = [
            item
            for item in self._service.list_expression_corrections()
            if item.model_version == EMOTIEFF_MODEL_VERSION
        ]
        examples = [
            (item.source_label, item.corrected_label)
            for item in corrections
            if item.corrected_label is not None
        ]
        self._emotion_analyzer.configure_personal_calibration(
            enabled=self._personal_calibration_enabled,
            examples=[(source, corrected) for source, corrected in examples if corrected],
        )
        counts: dict[str, int] = {}
        for source, _corrected in examples:
            counts[source] = counts.get(source, 0) + 1
        eligible_sources = sum(count >= 3 for count in counts.values())
        confirmed_count = len(examples)
        dismissed_count = sum(item.dismissed for item in corrections)
        if not self._personal_calibration_enabled:
            self._personal_calibration_summary = (
                f"Off · {confirmed_count} corrections and {dismissed_count} dismissals saved locally."
            )
        elif eligible_sources:
            self._personal_calibration_summary = (
                f"On · {confirmed_count} corrections calibrate {eligible_sources} raw "
                f"expression class{'es' if eligible_sources != 1 else ''}."
            )
        else:
            self._personal_calibration_summary = (
                f"On · {confirmed_count} corrections saved. Three corrections for the same "
                "raw class are required before scores change."
            )

    @Slot(bool)
    def set_personal_calibration_enabled(self, enabled: bool) -> None:
        self._service.set_personal_calibration_enabled(enabled)
        self._personal_calibration_enabled = bool(enabled)
        self._refresh_personal_calibration()
        self._emotion_feedback_status = (
            "Personal calibration enabled."
            if enabled
            else "Personal calibration disabled; corrections remain saved locally."
        )
        self.state_changed.emit()

    def _record_expression_feedback(self, corrected_label: str | None) -> None:
        if not self._emotion_can_correct or self._current_emotion_observation_id is None:
            self._emotion_feedback_status = "There is no current stable reading to correct."
            self.state_changed.emit()
            return
        predicted = canonical_expression_label(self._emotion_label)
        source = canonical_expression_label(self._emotion_uncalibrated_label or predicted)
        try:
            self._service.record_expression_correction(
                self._current_emotion_observation_id,
                predicted,
                source,
                corrected_label,
                self._emotion_model_version,
            )
        except Exception as exc:
            self._emotion_feedback_status = f"Correction could not be saved: {exc}"
            self.state_changed.emit()
            return

        self._emotion_can_correct = False
        self._refresh_personal_calibration()
        if corrected_label is None:
            self._emotion_label = "Dismissed by you"
            self._emotion_confidence = 0.0
            self._emotion_is_stable = False
            self._emotion_decision_state = "user_dismissed"
            self._last_emotion_reading_at = 0.0
            self._last_user_correction_label = ""
            self._last_user_correction_at = 0.0
            self._emotion_feedback_status = "Reading dismissed and excluded from calibration."
        else:
            self._emotion_label = corrected_label.title()
            self._emotion_confidence = 0.0
            self._emotion_is_stable = True
            self._emotion_decision_state = "user_corrected"
            self._emotion_user_corrected = True
            self._last_user_correction_label = corrected_label.title()
            self._last_user_correction_at = monotonic()
            self._emotion_dimensions_supported = False
            self._emotion_valence = None
            self._emotion_arousal = None
            self._last_emotion_reading_at = monotonic()
            self._emotion_feedback_status = (
                f"Saved your correction as {corrected_label.title()}. Your input outranks the model."
            )
        self._emotion_history_summary = self._format_emotion_history()
        self.state_changed.emit()

    @Slot(str)
    def correct_expression(self, corrected_label: str) -> None:
        corrected = canonical_expression_label(corrected_label)
        if corrected not in EXPRESSION_LABELS:
            self._emotion_feedback_status = "Choose a supported expression label."
            self.state_changed.emit()
            return
        self._record_expression_feedback(corrected)

    @Slot()
    def dismiss_expression(self) -> None:
        self._record_expression_feedback(None)

    def _format_emotion_history(self) -> str:
        observations = self._service.list_expression_observations(limit=10)
        if not observations:
            return "No saved expression readings yet."
        corrections = {
            item.observation_id: item for item in self._service.list_expression_corrections()
        }
        lines: list[str] = []
        for item in observations:
            suffix = ""
            correction = corrections.get(item.id)
            if correction is not None:
                if correction.dismissed:
                    suffix = "  · dismissed by you"
                elif correction.corrected_label is not None:
                    suffix = f"  · you chose {correction.corrected_label.title()}"
            lines.append(
                f"{item.created_at.astimezone().strftime('%d %b %H:%M:%S')}  "
                f"{item.label.title()}  {item.confidence:.0%}{suffix}"
            )
        return "\n".join(lines)

    @Slot(str)
    def finish_voice_recording(self, audio_path: str) -> None:
        """Transcribe a completed local recording and immediately send it to chat."""

        if audio_path.startswith("file:"):
            audio_path = QUrl(audio_path).toLocalFile()
        if not audio_path.strip():
            return
        if not self._eligible():
            self.discard_recording(audio_path)
            return
        self._voice_status = "Transcribing on this PC…"
        self._status = "Turning your voice into a message locally…"
        self.state_changed.emit()
        future = self._voice_executor.submit(self._transcriber.transcribe, audio_path)
        future.add_done_callback(lambda result: self._handle_voice_future(result, audio_path))

    @Slot(str)
    def recording_started(self, audio_path: str) -> None:
        """Remember the file so it is deleted even if the app closes before it is sent."""

        self._unfinished_recordings.add(Path(audio_path))

    @Slot(str)
    def discard_recording(self, audio_path: str) -> None:
        recording = Path(audio_path)
        if not self._delete_recording(recording):
            # The recorder can need a moment to let go of the file.
            QTimer.singleShot(1_000, lambda: self._delete_recording(recording))

    def _delete_recording(self, recording: Path) -> bool:
        """Delete one recording, or remember it so closing the app tries again."""

        try:
            recording.unlink(missing_ok=True)
        except OSError:
            self._unfinished_recordings.add(recording)
            return False
        self._unfinished_recordings.discard(recording)
        return True

    @Slot(str)
    def voice_recording_error(self, message: str) -> None:
        self._voice_status = f"Voice recorder error: {message}"
        self._status = self._voice_status
        self.state_changed.emit()

    def _handle_voice_future(self, future: Future[Any], audio_path: str) -> None:
        try:
            transcript = future.result()
        except Exception as exc:  # Optional transcription/model failures stay in the UI.
            self.voice_failed.emit(str(exc))
        else:
            self.voice_transcribed.emit(transcript)
            self._listen_for_tone(audio_path)
        finally:
            self._delete_recording(Path(audio_path))

    def _listen_for_tone(self, audio_path: str) -> None:
        """Copy the recording into memory for the tone reading, before its file is deleted."""

        if not self._mood.enabled:
            return
        try:
            self._mood.heard(read_samples(audio_path))
        except Exception:
            logger.warning("The recording could not be read for tone.")

    @Slot(str)
    def _apply_voice_transcript(self, transcript: str) -> None:
        if not self.send_message(transcript):
            self._voice_status = "Your words are in the message box, ready to send."
            self.message_returned.emit(transcript)
            self.state_changed.emit()
            return
        self._voice_status = f'Heard: “{transcript}” · sending to TherapAI'
        self._speak_next_reply = True
        self.state_changed.emit()

    def _on_speech_state_changed(self, state: QTextToSpeech.State) -> None:
        if state is QTextToSpeech.State.Speaking:
            self._voice_status = "TherapAI is speaking…"
        elif state is QTextToSpeech.State.Error:
            self._speaking_reply = False
            self._voice_status = f"Spoken reply unavailable: {self._speech.errorString()}"
        elif state is QTextToSpeech.State.Ready and self._speaking_reply:
            self._speaking_reply = False
            self._voice_status = IDLE_VOICE
        self.state_changed.emit()

    def _interrupt_speech(self, *, clear_pending_reply: bool = False) -> None:
        """Stop assistant audio before accepting new user input."""

        self._speaking_reply = False
        if clear_pending_reply:
            self._speak_next_reply = False
        self._speech.stop()

    @Slot(str)
    def _apply_voice_failure(self, message: str) -> None:
        self._voice_status = f"Voice chat unavailable: {message}"
        self._status = self._voice_status
        self.state_changed.emit()

    @Slot(bool)
    def set_voice_active(self, active: bool) -> None:
        if active:
            # This runs synchronously before QML starts the recorder, preventing the assistant's
            # own speaker output from becoming part of the user's next voice message.
            self._interrupt_speech(clear_pending_reply=True)
            # Load the speech model while the user is talking instead of after they finish.
            self._voice_executor.submit(self._transcriber.preload)
            self._mood.prepare_voice()
        self._voice_status = (
            "Recording locally · press again to send"
            if active
            else IDLE_VOICE
        )
        self.state_changed.emit()

    @Slot()
    def delete_all_data(self) -> None:
        self._service.delete_all()
        self._mood.delete()
        self._discard_next_reply = self._is_thinking
        self._conversation_id = None
        self._history.clear()
        self._pending_message = ""
        self._refresh_messages()
        self._personal_calibration_enabled = False
        self._refresh_personal_calibration()
        self._emotion_can_correct = False
        self._current_emotion_observation_id = None
        self._last_user_correction_label = ""
        self._last_user_correction_at = 0.0
        self._emotion_feedback_status = ""
        self._emotion_history_summary = self._format_emotion_history()
        self._status = (
            "All local check-ins, conversations, expression readings, and corrections "
            "have been deleted."
        )
        self.state_changed.emit()

    def close(self) -> None:
        self._shared_camera_retry_timer.stop()
        self.attach_video_sink(None)
        self._shared_camera.close()
        self._speech.stop()
        self._voice_executor.shutdown(wait=True, cancel_futures=True)
        self._mood.close()
        self._executor.shutdown(wait=True, cancel_futures=True)
        for recording in list(self._unfinished_recordings):
            self._delete_recording(recording)
        self._emotion_analyzer.close()
