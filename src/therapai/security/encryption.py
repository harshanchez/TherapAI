"""Authenticated encryption with an OS-backed key when available."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import keyring
from cryptography.fernet import Fernet

_SERVICE_NAME = "TherapAI"
_KEY_NAME = "local-history-encryption-key"


class TextCipher:
    """Encrypts free text before it reaches the local database."""

    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    @classmethod
    def from_keyring(cls) -> TextCipher:
        stored = keyring.get_password(_SERVICE_NAME, _KEY_NAME)
        if stored is None:
            generated = Fernet.generate_key().decode("ascii")
            keyring.set_password(_SERVICE_NAME, _KEY_NAME, generated)
            stored = generated
        return cls(stored.encode("ascii"))

    @classmethod
    def for_testing(cls) -> TextCipher:
        return cls(Fernet.generate_key())

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, value: str) -> str:
        return self._fernet.decrypt(value.encode("ascii")).decode("utf-8")


def development_key_from_environment() -> TextCipher | None:
    """Read an explicit test key only; production keys must use the credential store."""

    encoded = os.getenv("THERAPAI_TEST_ENCRYPTION_KEY")
    if encoded is None:
        return None
    try:
        base64.urlsafe_b64decode(encoded.encode("ascii"))
    except ValueError as exc:
        msg = "THERAPAI_TEST_ENCRYPTION_KEY is not a valid Fernet key."
        raise ValueError(msg) from exc
    return TextCipher(encoded.encode("ascii"))


def resolve_data_directory() -> Path:
    """Choose a testable, user-scoped data directory without writing into the repository."""

    configured = os.getenv("THERAPAI_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    from platformdirs import user_data_dir

    return Path(user_data_dir("TherapAI", "TherapAI"))
