"""On-device speech-to-text. Audio is read from memory and never written to disk or sent."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from therapai.desktop import models

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
# NVIDIA Parakeet TDT 0.6B v2, CC-BY-4.0, converted for sherpa-onnx.
SPEECH_MODEL = (
    "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8",
    "c71fb9dd741f3f98f5149db796c59affd29341f3",
)
# High enough to recognise names, low enough not to hear them where they were not said.
PERSONAL_WORD_STRENGTH = 2.5
MOST_PERSONAL_WORDS = 60


def delete_leftover_recordings(directory: Path) -> None:
    """Remove recordings left by earlier versions, which kept them in files for a moment."""

    for recording in directory.glob("therapai-voice-*.wav"):
        try:
            recording.unlink(missing_ok=True)
        except OSError:
            logger.warning("A leftover voice recording is in use and could not be deleted.")


def personal_words(text: str) -> list[str]:
    """Split what the person typed into separate names and words, without repeats."""

    found: dict[str, str] = {}
    for part in re.split(r"[,;/\n]+", text):
        word = " ".join(re.sub(r"[^\w' .-]", "", part).split())
        if any(letter.isalpha() for letter in word):
            found.setdefault(word.casefold(), word[:40])
    return list(found.values())[:MOST_PERSONAL_WORDS]


class LocalTranscriber:
    """Loads the speech model when it is first needed. Use it from one worker only."""

    def __init__(self) -> None:
        self._recognizers: dict[bool, Any] = {}
        self._letters: set[str] = set()

    def load(self, *, with_words: bool = False) -> Any:
        if with_words not in self._recognizers:
            import sherpa_onnx  # type: ignore[reportMissingImports]

            options: dict[str, Any] = {}
            if with_words:
                vocabulary = models.model_file(SPEECH_MODEL, "bpe.vocab")
                self._letters = set(vocabulary.read_text(encoding="utf-8"))
                options = {
                    "decoding_method": "modified_beam_search",
                    "modeling_unit": "bpe",
                    "bpe_vocab": str(vocabulary),
                    "hotwords_score": PERSONAL_WORD_STRENGTH,
                }
            files = {
                part: str(models.model_file(SPEECH_MODEL, name))
                for part, name in (
                    ("encoder", "encoder.int8.onnx"),
                    ("decoder", "decoder.int8.onnx"),
                    ("joiner", "joiner.int8.onnx"),
                    ("tokens", "tokens.txt"),
                )
            }
            self._recognizers.clear()  # The model is large, so keep only the kind in use.
            self._recognizers[with_words] = sherpa_onnx.OfflineRecognizer.from_transducer(
                **files, **options, num_threads=4, model_type="nemo_transducer"
            )
        return self._recognizers[with_words]

    def unload(self) -> None:
        self._recognizers.clear()

    def transcribe(self, samples: Any, words: list[str] | None = None) -> str:
        """Return what was said, or an empty string when there were no words."""

        recognizer = self.load(with_words=bool(words))
        # One word in letters the model does not know would switch off the whole list.
        words = [word for word in words or [] if set(word) <= self._letters]
        stream = (
            recognizer.create_stream(hotwords="/".join(words))
            if words
            else recognizer.create_stream()
        )
        stream.accept_waveform(SAMPLE_RATE, samples)
        recognizer.decode_stream(stream)
        text = str(stream.result.text).strip()
        return text if any(letter.isalnum() for letter in text) else ""
