"""Local models that read tone from a voice recording and feeling words from a message.

Neither one sends anything anywhere. Voice samples stay in memory while they are read and are
never written to disk here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

SAMPLE_RATE = 16_000
SHORTEST_SPEECH_SECONDS = 0.8
# Longer recordings cost memory quickly, and the latest words matter most.
LONGEST_SPEECH_SECONDS = 8

VOICE_MODEL = (
    "onnx-community/wav2vec2-base-superb-er-ONNX",
    "e2191e9e8b692c19c7d96e2a1d789ab1df5b7259",
)
WORDS_MODEL = (
    "SamLowe/roberta-base-go_emotions-onnx",
    "90ee0c1c4796d370e68968687b8ba51fc11224f4",
)
VOICE_LABELS = ("neutral", "happy", "angry", "sad")
WORDS_LABELS = (
    "admiration", "amusement", "anger", "annoyance", "approval", "caring", "confusion",
    "curiosity", "desire", "disappointment", "disapproval", "disgust", "embarrassment",
    "excitement", "fear", "gratitude", "grief", "joy", "love", "nervousness", "optimism",
    "pride", "realization", "relief", "remorse", "sadness", "surprise", "neutral",
)  # fmt: skip


def model_file(model: tuple[str, str], name: str) -> Path:
    """Return a pinned model file, downloading it the first time."""

    from huggingface_hub import hf_hub_download  # type: ignore[reportMissingImports]

    repository, revision = model
    try:
        return Path(hf_hub_download(repository, name, revision=revision, local_files_only=True))
    except Exception:
        return Path(hf_hub_download(repository, name, revision=revision))


def _open_model(path: Path) -> Any:
    import onnxruntime as ort  # type: ignore[reportMissingImports]

    ort.set_default_logger_severity(3)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    # Hand memory back after each reading instead of keeping the largest amount ever used.
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def read_samples(audio_path: str) -> Any:
    from faster_whisper.audio import decode_audio  # type: ignore[reportMissingImports]

    return decode_audio(audio_path, sampling_rate=SAMPLE_RATE)


def voice_features(samples: Any) -> dict[str, float]:
    """Measure loudness, pitch, how much the pitch moves, and pauses. Empty without speech."""

    import numpy as np

    size, step = int(0.04 * SAMPLE_RATE), int(0.02 * SAMPLE_RATE)
    samples = np.asarray(samples, dtype="float32")
    if len(samples) < size:
        return {}
    frames = np.lib.stride_tricks.sliding_window_view(samples, size)[::step]
    loudness = 20 * np.log10(np.sqrt(np.mean(frames**2, axis=1)) + 1e-7)
    speaking = loudness > max(float(np.percentile(loudness, 95)) - 25, -60)
    if speaking.sum() * step < SHORTEST_SPEECH_SECONDS * SAMPLE_RATE:
        return {}
    first, last = np.flatnonzero(speaking)[[0, -1]]

    spoken = frames[speaking]
    spoken = (spoken - spoken.mean(axis=1, keepdims=True)) * np.hanning(size)
    spectrum = np.fft.rfft(spoken, 2 * size, axis=1)
    match = np.fft.irfft(np.abs(spectrum) ** 2, axis=1)[:, :size]
    window = np.fft.irfft(np.abs(np.fft.rfft(np.hanning(size), 2 * size)) ** 2)[:size]
    match = match / (match[:, :1] + 1e-9) / (window / window[0] + 1e-3)
    shortest, longest = SAMPLE_RATE // 400, SAMPLE_RATE // 70
    lags = match[:, shortest:longest]
    best = lags.max(axis=1, keepdims=True)
    voiced: Any = best[:, 0] > 0.5
    # A pitch also repeats at two and three times its length, so take the first strong peak.
    peaks: Any = np.zeros(lags.shape, dtype=bool)
    peaks[:, 1:-1] = (lags[:, 1:-1] >= lags[:, :-2]) & (lags[:, 1:-1] >= lags[:, 2:])
    peaks &= lags >= 0.9 * best
    voiced &= peaks.any(axis=1)
    pitch = SAMPLE_RATE / (peaks.argmax(axis=1)[voiced] + shortest)
    middle = float(np.median(pitch)) if len(pitch) else 0.0
    semitones = 12 * np.log2(pitch / middle) if middle else np.zeros(1)
    # The middle half ignores the odd octave mistake.
    low, high = np.percentile(semitones, [25, 75])
    return {
        "loudness_db": float(np.median(loudness[speaking])),
        "pitch_hz": middle,
        "pitch_spread": float(high - low),
        "pause_share": float(1 - speaking[first : last + 1].mean()),
    }


class VoiceToneReader:
    def __init__(self) -> None:
        self._session: Any | None = None

    def load(self) -> Any:
        if self._session is None:
            self._session = _open_model(model_file(VOICE_MODEL, "onnx/model_q4.onnx"))
        return self._session

    def read(self, samples: Any) -> dict[str, float]:
        import numpy as np

        latest = np.asarray(samples, dtype="float32")[-LONGEST_SPEECH_SECONDS * SAMPLE_RATE :]
        session = self.load()
        output = session.run(None, {session.get_inputs()[0].name: latest[np.newaxis]})[0][0]
        shares = np.exp(output - output.max())
        shares = shares / shares.sum()
        return {label: float(shares[index]) for index, label in enumerate(VOICE_LABELS)}


class WordsReader:
    LONGEST = 256

    def __init__(self) -> None:
        self._session: Any | None = None
        self._tokenizer: Any | None = None

    def load(self) -> Any:
        if self._session is None or self._tokenizer is None:
            from tokenizers import Tokenizer  # type: ignore[reportMissingImports]

            self._tokenizer = Tokenizer.from_file(
                str(model_file(WORDS_MODEL, "onnx/tokenizer.json"))
            )
            self._tokenizer.enable_truncation(self.LONGEST)
            self._session = _open_model(model_file(WORDS_MODEL, "onnx/model_quantized.onnx"))
        return self._session

    def read(self, text: str) -> dict[str, float]:
        import numpy as np

        session = self.load()
        assert self._tokenizer is not None
        tokens = self._tokenizer.encode(text)
        output = session.run(
            None,
            {
                "input_ids": np.array([tokens.ids], dtype="int64"),
                "attention_mask": np.array([tokens.attention_mask], dtype="int64"),
            },
        )[0][0]
        shares = 1 / (1 + np.exp(-output))
        return {label: float(shares[index]) for index, label in enumerate(WORDS_LABELS)}
