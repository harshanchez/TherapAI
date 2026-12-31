"""Application entry point for the native TherapAI desktop client."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QCoreApplication, QEvent, QStandardPaths, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtMultimedia import QVideoSink
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuickControls2 import QQuickStyle

from therapai.application.memory import Memory
from therapai.application.service import TherapAIService
from therapai.desktop.camera import SharedCameraView
from therapai.desktop.controller import DesktopController
from therapai.desktop.meaning import MeaningReader
from therapai.desktop.voice import delete_leftover_recordings
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import (
    CloudProviderNotConfigured,
    VercelChatGateway,
    desktop_chat_provider_from_secrets,
    local_chat_provider,
)
from therapai.providers.notes import note_taker_from_secrets
from therapai.security.encryption import (
    TextCipher,
    development_key_from_environment,
    resolve_data_directory,
)


def create_desktop_service() -> tuple[TherapAIService, str]:
    cipher = development_key_from_environment() or TextCipher.from_keyring()
    repository = SQLiteRepository(resolve_data_directory() / "therapai.sqlite3", cipher)
    chat_mode = os.getenv("THERAPAI_DESKTOP_CHAT_MODE", "auto").casefold()
    provider, provider_label = (
        local_chat_provider()
        if chat_mode == "local"
        else desktop_chat_provider_from_secrets()
    )
    if chat_mode == "cloud":
        cloud_provider = VercelChatGateway.from_environment()
        if not isinstance(cloud_provider, CloudProviderNotConfigured):
            provider = cloud_provider
            provider_label = "TherapAI Cloud · Gemini"
    note_taker = None if chat_mode in {"local", "cloud"} else note_taker_from_secrets()
    memory = Memory(repository, MeaningReader(), note_taker)
    return TherapAIService(repository, provider, memory), provider_label


def use_app_font(application: QGuiApplication) -> None:
    """Use the bundled Figtree typeface everywhere, or keep the system font if it is missing."""

    fonts = Path(__file__).with_name("qml") / "fonts"
    loaded = [QFontDatabase.addApplicationFont(str(file)) for file in fonts.glob("*.ttf")]
    if any(number >= 0 for number in loaded):
        application.setFont(QFont("Figtree", 11))


def run() -> None:
    logging.basicConfig(
        level=getattr(
            logging,
            os.getenv("THERAPAI_LOG_LEVEL", "WARNING").upper(),
            logging.WARNING,
        ),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Basic supports the custom dark controls declared in QML; the Windows native style does not.
    QQuickStyle.setStyle("Basic")
    application = QGuiApplication(sys.argv)
    application.setApplicationName("TherapAI")
    application.setOrganizationName("TherapAI")
    use_app_font(application)
    # PySide accepts a Python string here at runtime; its current type stub
    # incorrectly declares only buffer-like values for the QML type name.
    qmlRegisterType(
        SharedCameraView, "TherapAI", 1, 0, cast(Any, "SharedCameraView")
    )

    temporary = QStandardPaths.StandardLocation.TempLocation
    delete_leftover_recordings(Path(QStandardPaths.writableLocation(temporary)))
    service, provider_label = create_desktop_service()
    controller = DesktopController(service, provider_label)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("therapaiController", controller)
    qml_path = Path(__file__).with_name("qml") / "Main.qml"
    engine.load(str(qml_path))
    if not engine.rootObjects():
        service.close()
        raise RuntimeError(f"Unable to load QML from {qml_path}")
    # Keep this reference. Without it Python releases the window at once, and with it the
    # camera view found below, so the camera would never open.
    window = engine.rootObjects()[0]

    def attach_camera_sink() -> None:
        camera_sink = window.findChild(QVideoSink, "cameraVideoSink")
        if camera_sink is None:
            controller.camera_bridge_failed()
            return
        controller.attach_video_sink(camera_sink)

    QTimer.singleShot(0, controller.resume_session)
    QTimer.singleShot(750, attach_camera_sink)
    try:
        exit_code = application.exec()
    finally:
        # Destroy declarative bindings while their context object is still alive.
        # Otherwise Qt reevaluates bindings against a null context during Python
        # interpreter teardown and emits dozens of misleading TypeErrors.
        for root_object in engine.rootObjects():
            root_object.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        application.processEvents()
        controller.close()
        service.close()
    raise SystemExit(exit_code)


if __name__ == "__main__":
    run()
