from __future__ import annotations

from pathlib import Path

from pytest import MonkeyPatch

from therapai.security.secrets import load_local_secrets, secrets_file_path


def test_local_secrets_are_loaded_without_mutating_environment(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    path = tmp_path / "secrets.env"
    path.write_text(
        "# local owner secrets\nGEMINI_API_KEY=private-test-key\nGROQ_API_KEY=fallback-key\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("THERAPAI_SECRETS_FILE", str(path))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    values = load_local_secrets()

    assert secrets_file_path() == path.resolve()
    assert values == {
        "GEMINI_API_KEY": "private-test-key",
        "GROQ_API_KEY": "fallback-key",
    }
    assert "GEMINI_API_KEY" not in __import__("os").environ


def test_missing_local_secrets_file_is_an_empty_configuration(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setenv("THERAPAI_SECRETS_FILE", str(tmp_path / "missing.env"))

    assert load_local_secrets() == {}


def test_invalid_secrets_line_is_rejected(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    path = tmp_path / "secrets.env"
    path.write_text("not a valid entry\n", encoding="utf-8")
    monkeypatch.setenv("THERAPAI_SECRETS_FILE", str(path))

    try:
        load_local_secrets()
    except RuntimeError as exc:
        assert "line 1" in str(exc)
    else:
        raise AssertionError("Malformed secrets must not be silently accepted.")
