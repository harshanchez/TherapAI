"""Runs the real start-up code, without a window, a camera, or the person's own data."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QSettings

from therapai.application.service import TherapAIService
from therapai.desktop import main
from therapai.desktop.controller import DesktopController
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import DeterministicWellbeingResponder
from therapai.security.encryption import TextCipher


class ShortApplication:
    """Stands in for the application object: the tests already have one."""

    def __init__(self, _arguments: list[str]) -> None:
        pass

    def setApplicationName(self, _name: str) -> None: ...

    def setOrganizationName(self, _name: str) -> None: ...

    def setFont(self, _font: object) -> None: ...

    def processEvents(self) -> None:
        QCoreApplication.processEvents()

    def exec(self) -> int:
        deadline = time.perf_counter() + 1.5
        while time.perf_counter() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.005)
        return 0


def test_starting_the_app_opens_the_camera(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, saved_settings: QSettings
) -> None:
    saved_settings.setValue("profile/age_confirmed", True)
    saved_settings.sync()
    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()),
        DeterministicWellbeingResponder(),
    )
    started: list[bool] = []
    monkeypatch.setattr(main, "QGuiApplication", ShortApplication)
    monkeypatch.setattr(main, "create_desktop_service", lambda: (service, "Offline"))
    monkeypatch.setattr(main, "delete_leftover_recordings", lambda _directory: None)
    monkeypatch.setattr(
        DesktopController, "_start_preferred_camera", lambda _self: started.append(True)
    )

    with pytest.raises(SystemExit):
        main.run()

    assert started == [True]
