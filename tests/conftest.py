from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet

os.environ.setdefault("THERAPAI_TEST_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
os.environ.setdefault("THERAPAI_DATA_DIR", str(Path(tempfile.gettempdir()) / "therapai-test-api"))
os.environ.setdefault("THERAPAI_CHAT_MODE", "fake")

# Interface tests render Main.qml in memory: no window, no graphics card, real Windows fonts.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["WINDIR"]) / "Fonts"))


@pytest.fixture(autouse=True)
def saved_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Keep tests away from the real saved preferences."""
    from PySide6.QtCore import QSettings

    from therapai.desktop import controller

    path = str(tmp_path / "preferences.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    monkeypatch.setattr(
        controller, "open_settings", lambda: QSettings(path, QSettings.Format.IniFormat)
    )
    return settings


@pytest.fixture(autouse=True)
def no_models_or_sound(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never download a model, open the microphone, or play a sound during a test."""
    from PySide6.QtMultimedia import QAudioDevice

    from therapai.desktop import controller, listening, models, speaking

    def missing(_model: object, _name: str) -> Path:
        raise OSError("Models are not used in tests.")

    monkeypatch.setattr(models, "model_file", missing)
    monkeypatch.setattr(listening, "microphone", QAudioDevice)
    monkeypatch.setattr(speaking, "speakers", QAudioDevice)
    monkeypatch.setattr(controller, "gemini_voice_from_secrets", lambda: None)


@pytest.fixture(scope="session", autouse=True)
def qt_application() -> Iterator[None]:
    """Create one GUI application for the run; a plain QCoreApplication cannot load QML."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuickControls2 import QQuickStyle

    from therapai.desktop.main import use_app_font

    QQuickStyle.setStyle("Basic")
    application = QGuiApplication.instance() or QGuiApplication([])
    if isinstance(application, QGuiApplication):
        use_app_font(application)
    yield
