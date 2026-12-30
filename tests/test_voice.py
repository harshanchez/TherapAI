from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from therapai.desktop.voice import LocalTranscriber, delete_leftover_recordings


class FakeWhisper:
    """Stands in for faster-whisper, whose real model needs a cached download."""

    def __init__(self, *, cached: bool) -> None:
        self.cached = cached
        self.load_options: list[dict[str, Any]] = []

    def __call__(self, _name: str, **options: Any) -> FakeWhisper:
        self.load_options.append(options)
        if options.get("local_files_only") and not self.cached:
            raise FileNotFoundError("model is not cached")
        return self

    def transcribe(self, _path: str, **_options: Any) -> tuple[list[SimpleNamespace], None]:
        return [SimpleNamespace(text=" hello ")], None


def install(monkeypatch: pytest.MonkeyPatch, whisper: FakeWhisper) -> None:
    module = ModuleType("faster_whisper")
    module.WhisperModel = whisper  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", module)


def test_preloaded_model_is_reused_for_transcription(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whisper = FakeWhisper(cached=True)
    install(monkeypatch, whisper)
    audio = tmp_path / "voice.wav"
    audio.write_bytes(b"audio")
    transcriber = LocalTranscriber()

    transcriber.preload()

    assert transcriber.transcribe(str(audio)) == "hello"
    assert len(whisper.load_options) == 1


def test_preload_never_downloads_and_transcription_still_can(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whisper = FakeWhisper(cached=False)
    install(monkeypatch, whisper)
    audio = tmp_path / "voice.wav"
    audio.write_bytes(b"audio")
    transcriber = LocalTranscriber()

    transcriber.preload()

    assert whisper.load_options[0]["local_files_only"] is True
    assert transcriber.transcribe(str(audio)) == "hello"
    assert not whisper.load_options[1].get("local_files_only")


def test_recordings_left_by_a_crash_are_deleted_at_the_next_start(tmp_path: Path) -> None:
    leftover = tmp_path / "therapai-voice-1700000000000.wav"
    unrelated = tmp_path / "holiday.wav"
    leftover.write_bytes(b"voice")
    unrelated.write_bytes(b"music")

    delete_leftover_recordings(tmp_path)

    assert not leftover.exists()
    assert unrelated.exists()
