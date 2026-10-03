"""Optional on-device speech-to-text for the desktop voice conversation."""

from __future__ import annotations

from pathlib import Path
from time import monotonic, sleep
from typing import Any


class LocalTranscriber:
    """Lazy faster-whisper adapter; no recording is uploaded by this class."""

    def __init__(self, model_name: str = "tiny.en") -> None:
        self._model_name = model_name
        self._model: Any | None = None

    def transcribe(self, audio_path: str) -> str:
        audio_file = Path(audio_path)
        deadline = monotonic() + 1.5
        while monotonic() < deadline and not audio_file.exists():
            sleep(0.05)
        if not audio_file.exists():
            raise RuntimeError("The voice recording was not created.")
        if self._model is None:
            try:
                from faster_whisper import WhisperModel  # type: ignore[reportMissingImports]
            except ImportError as exc:
                raise RuntimeError(
                    "Voice chat needs the optional transcription dependency. "
                    "Install TherapAI with the voice extra."
                ) from exc
            self._model = WhisperModel(self._model_name, device="cpu", compute_type="int8")
        model = self._model
        assert model is not None
        segments, _ = model.transcribe(audio_path, language="en", vad_filter=True)
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if not text:
            raise RuntimeError("No speech was detected. Try holding the button a little longer.")
        return text
