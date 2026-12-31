"""A small local model that finds texts with a similar meaning. It sends nothing anywhere."""

from __future__ import annotations

from collections.abc import Sequence
from threading import Lock
from typing import Any

from therapai.desktop import models
from therapai.desktop.tone import open_model

MODEL = ("Xenova/gte-small", "5927d1727bb12db490052a1b33265ad78058de08")
LONGEST_TOKENS = 256
# The model finds all everyday sentences rather alike. Subtracting what they share leaves what a
# text is about, which makes it possible to tell a real match from small talk.
EVERYDAY = (
    "I went to the shop today.", "It has been a long week.", "My friend called me yesterday.",
    "I am not sure what to do.", "Work was busy again.", "I had lunch and then went home.",
    "She said something nice to me.", "I feel a bit better now.", "We talked for a while.",
    "I need to think about it.", "The weather was good.", "Hello, how are you?",
    "I watched a film last night.", "They are planning something.", "I slept fine.",
    "It is about my family.", "I want to try something new.", "Nothing much happened.",
    "He was late again.", "I do not know why.",
)  # fmt: skip


class MeaningReader:
    def __init__(self) -> None:
        self._session: Any | None = None
        self._tokenizer: Any | None = None
        self._shared: Any | None = None
        self._loading = Lock()

    @property
    def ready(self) -> bool:
        return self._shared is not None

    def load(self) -> None:
        with self._loading:
            if self.ready:
                return
            from tokenizers import Tokenizer  # type: ignore[reportMissingImports]

            tokenizer = Tokenizer.from_file(str(models.model_file(MODEL, "tokenizer.json")))
            tokenizer.no_padding()
            tokenizer.enable_truncation(LONGEST_TOKENS)
            self._tokenizer = tokenizer
            self._session = open_model(models.model_file(MODEL, "onnx/model_quantized.onnx"))
            self._shared = self._plain(EVERYDAY).mean(axis=0)

    def _plain(self, texts: Sequence[str]) -> Any:
        import numpy as np

        assert self._session is not None and self._tokenizer is not None
        rows: list[Any] = []
        for text in texts:
            ids = np.array([self._tokenizer.encode(text).ids], dtype="int64")
            words = self._session.run(
                None,
                {
                    "input_ids": ids,
                    "attention_mask": np.ones_like(ids),
                    "token_type_ids": np.zeros_like(ids),
                },
            )[0][0]
            row = words.mean(axis=0)
            rows.append(row / np.linalg.norm(row))
        return np.array(rows, dtype="float32")

    def read(self, texts: Sequence[str]) -> Any:
        import numpy as np

        rows = self._plain(texts) - self._shared
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)
