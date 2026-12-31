from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import numpy as np
import pytest

from therapai.desktop import models
from therapai.desktop.voice import LocalTranscriber, delete_leftover_recordings, personal_words


class FakeRecognizer:
    """Stands in for the speech model, which is a large download."""

    def __init__(self) -> None:
        self.loads: list[dict[str, Any]] = []
        self.hotwords: list[str | None] = []
        self.text = " Hello there. "

    def from_transducer(self, **options: Any) -> FakeRecognizer:
        self.loads.append(options)
        return self

    def create_stream(self, hotwords: str | None = None) -> Any:
        self.hotwords.append(hotwords)
        return SimpleNamespace(
            accept_waveform=lambda _rate, _samples: None, result=SimpleNamespace(text=self.text)
        )

    def decode_stream(self, _stream: Any) -> None:
        pass


@pytest.fixture
def recognizer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeRecognizer:
    fake = FakeRecognizer()
    module = ModuleType("sherpa_onnx")
    module.OfflineRecognizer = fake  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sherpa_onnx", module)
    (tmp_path / "bpe.vocab").write_text("AaTtrvEelMNS- \t", encoding="utf-8")
    monkeypatch.setattr(models, "model_file", lambda _model, name: tmp_path / name)
    return fake


SOUND = np.zeros(16_000, dtype="float32")


def test_loaded_model_is_reused(recognizer: FakeRecognizer) -> None:
    transcriber = LocalTranscriber()
    transcriber.load()
    assert transcriber.transcribe(SOUND) == "Hello there."
    assert transcriber.transcribe(SOUND) == "Hello there."
    assert len(recognizer.loads) == 1


def test_personal_words_are_given_to_the_model(recognizer: FakeRecognizer) -> None:
    transcriber = LocalTranscriber()
    transcriber.transcribe(SOUND, ["Aarav", "Tele-MANAS"])
    assert recognizer.hotwords == ["Aarav/Tele-MANAS"]
    assert recognizer.loads[0]["decoding_method"] == "modified_beam_search"


def test_a_word_the_model_cannot_spell_does_not_switch_off_the_others(
    recognizer: FakeRecognizer,
) -> None:
    transcriber = LocalTranscriber()
    transcriber.transcribe(SOUND, ["Aarav", "\u65e5\u672c"])
    transcriber.transcribe(SOUND, ["\u65e5\u672c"])
    assert recognizer.hotwords == ["Aarav", None]


def test_only_one_large_model_is_kept_in_memory(recognizer: FakeRecognizer) -> None:
    transcriber = LocalTranscriber()
    transcriber.transcribe(SOUND)
    transcriber.transcribe(SOUND, ["Aarav"])
    assert len(transcriber._recognizers) == 1


def test_noise_without_words_is_not_a_message(recognizer: FakeRecognizer) -> None:
    recognizer.text = " ... "
    assert LocalTranscriber().transcribe(SOUND) == ""


def test_personal_words_are_cleaned_up() -> None:
    typed = "Aarav, aarav;  Tele-MANAS /\n Priya  Sharma ,, 42, <b>"
    assert personal_words(typed) == ["Aarav", "Tele-MANAS", "Priya Sharma", "b"]


def test_recordings_left_by_earlier_versions_are_deleted(tmp_path: Path) -> None:
    leftover = tmp_path / "therapai-voice-1700000000000.wav"
    unrelated = tmp_path / "holiday.wav"
    leftover.write_bytes(b"voice")
    unrelated.write_bytes(b"music")

    delete_leftover_recordings(tmp_path)

    assert not leftover.exists()
    assert unrelated.exists()
