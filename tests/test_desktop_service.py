from __future__ import annotations

from pathlib import Path

from pytest import MonkeyPatch

from therapai.desktop.main import create_desktop_service
from therapai.providers.chat import (
    CloudProviderNotConfigured,
    OllamaChatProvider,
    VercelChatGateway,
)


def test_auto_mode_reports_unconfigured_cloud_instead_of_silent_local_fallback(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setenv("THERAPAI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("THERAPAI_SECRETS_FILE", str(tmp_path / "missing-secrets.env"))
    monkeypatch.setenv("THERAPAI_DESKTOP_CHAT_MODE", "auto")
    monkeypatch.setattr(OllamaChatProvider, "discover", classmethod(lambda cls: None))
    monkeypatch.setattr(
        VercelChatGateway,
        "from_environment",
        classmethod(lambda cls: CloudProviderNotConfigured()),
    )

    service, label = create_desktop_service()
    assert label == "Gemini not configured"
    service.close()


def test_default_desktop_mode_does_not_attempt_vercel(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setenv("THERAPAI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("THERAPAI_SECRETS_FILE", str(tmp_path / "missing-secrets.env"))
    monkeypatch.delenv("THERAPAI_DESKTOP_CHAT_MODE", raising=False)
    monkeypatch.setattr(OllamaChatProvider, "discover", classmethod(lambda cls: None))

    def unexpected_cloud_call(cls: type[VercelChatGateway]) -> CloudProviderNotConfigured:
        raise AssertionError("The local desktop default must not contact Vercel.")

    monkeypatch.setattr(VercelChatGateway, "from_environment", classmethod(unexpected_cloud_call))

    service, label = create_desktop_service()

    assert label == "Gemini not configured"
    service.close()


def test_default_desktop_uses_secret_file_gemini_key_without_vercel(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    secrets_path = tmp_path / "secrets.env"
    secrets_path.write_text("GEMINI_API_KEY=secret-file-key\n", encoding="utf-8")
    monkeypatch.setenv("THERAPAI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("THERAPAI_SECRETS_FILE", str(secrets_path))
    monkeypatch.delenv("THERAPAI_DESKTOP_CHAT_MODE", raising=False)
    monkeypatch.setattr(OllamaChatProvider, "discover", classmethod(lambda cls: None))

    def unexpected_cloud_call(cls: type[VercelChatGateway]) -> CloudProviderNotConfigured:
        raise AssertionError("A saved Gemini key must not invoke the Vercel gateway.")

    monkeypatch.setattr(VercelChatGateway, "from_environment", classmethod(unexpected_cloud_call))
    service, label = create_desktop_service()

    assert label == "Gemini 3.8 Flash · cloud"
    service.close()
