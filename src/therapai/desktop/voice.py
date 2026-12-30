"""Optional on-device speech-to-text for the desktop voice conversation."""

from __future__ import annotations

import logging
from pathlib import Path
from time import monotonic, sleep
from typing import Any

logger = logging.getLogger(__name__)


def delete_leftover_recordings(directory: Path) -> None:
    """Remove recordings that a crash or power loss kept from being deleted."""

    for recording in directory.glob("therapai-voice-*.wav"):
        try:
            recording.unlink(missing_ok=True)
        except OSError:
            logger.warning("A leftover voice recording is in use and could not be deleted.")


class LocalTranscriber:
    """Lazy faster-whisper adapter; no recording is uploaded by this class."""

    def __init__(self, model_name: str = "tiny.en") -> None:
        self._model_name = model_name
        self._model: Any | None = None

    def _load(self, *, local_files_only: bool = False) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel  # type: ignore[reportMissingImports]

            self._model = WhisperModel(
                self._model_name,
                device="cpu",
                compute_type="int8",
                local_files_only=local_files_only,
            )
        return self._model

    def preload(self) -> None:
        """Load an already cached model early; never download, and never raise.

        Run this on the same single worker as ``transcribe`` so the two cannot overlap.
        """

        try:
            self._load(local_files_only=True)
        except Exception:
            logger.info("Speech model was not preloaded; it will load on first use.")

    def transcribe(self, audio_path: str) -> str:
        audio_file = Path(audio_path)
        deadline = monotonic() + 1.5
        while monotonic() < deadline and not audio_file.exists():
            sleep(0.05)
        if not audio_file.exists():
            raise RuntimeError("The voice recording was not created.")
        try:
            model = self._load()
        except ImportError as exc:
            raise RuntimeError(
                "Voice chat needs the optional transcription dependency. "
                "Install TherapAI with the voice extra."
            ) from exc
        segments, _ = model.transcribe(audio_path, language="en", vad_filter=True)
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if not text:
            raise RuntimeError("No speech was detected. Try again a little closer to the microphone.")
        return text
