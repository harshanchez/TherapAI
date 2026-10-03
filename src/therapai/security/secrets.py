"""Read owner-managed prototype secrets from a user-only file outside the repository."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_config_path

MAX_SECRETS_FILE_BYTES = 64 * 1024


def secrets_file_path() -> Path:
    override = os.getenv("THERAPAI_SECRETS_FILE")
    if override:
        return Path(override).expanduser().resolve()
    return user_config_path("TherapAI", appauthor=False, roaming=False) / "secrets.env"


def load_local_secrets() -> dict[str, str]:
    """Parse a small KEY=VALUE file without interpolation, logging, or environment mutation."""

    path = secrets_file_path()
    try:
        if not path.is_file():
            return {}
        if path.stat().st_size > MAX_SECRETS_FILE_BYTES:
            raise RuntimeError("TherapAI's secrets file is unexpectedly large.")
        content = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise RuntimeError("TherapAI could not read the user-only secrets file.") from exc

    secrets: dict[str, str] = {}
    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        name, separator, value = line.partition("=")
        normalized_name = name.strip()
        if not separator or not normalized_name.replace("_", "").isalnum():
            raise RuntimeError(f"Invalid secrets-file entry on line {line_number}.")
        normalized_value = value.strip()
        if normalized_value:
            secrets[normalized_name] = normalized_value
    return secrets
