"""Where the local speech and mood models come from. Every one is pinned to an exact version."""

from __future__ import annotations

from pathlib import Path

Model = tuple[str, str]


def model_file(model: Model, name: str) -> Path:
    """Return one file of a pinned model, downloading it the first time."""

    from huggingface_hub import hf_hub_download  # type: ignore[reportMissingImports]

    repository, revision = model
    try:
        return Path(hf_hub_download(repository, name, revision=revision, local_files_only=True))
    except Exception:
        return Path(hf_hub_download(repository, name, revision=revision))
