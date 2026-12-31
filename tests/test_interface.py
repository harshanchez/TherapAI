"""Accessibility and layout checks against the real Main.qml, rendered offscreen."""

from __future__ import annotations

import gc
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QPointF,
    QRectF,
    QSettings,
    Qt,
    QUrl,
)
from PySide6.QtGui import QAccessible, QColor, QFontInfo, QKeyEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, qmlRegisterType
from PySide6.QtQuick import QQuickItem, QQuickWindow

from therapai.application.service import TherapAIService
from therapai.desktop import main, system
from therapai.desktop.camera import SharedCameraView
from therapai.desktop.controller import DesktopController
from therapai.desktop.conversation import VoiceConversation
from therapai.desktop.listening import Listener
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import DeterministicWellbeingResponder
from therapai.security.encryption import TextCipher

TALK, CHECK_IN, HISTORY, SETTINGS = PAGES = range(4)
MINIMUM_SIZE = (1120, 720)
DEFAULT_SIZE = (1440, 900)
PAGE_MARGIN = 24


@dataclass
class Interface:
    window: QQuickWindow
    controller: DesktopController
    engine: QQmlApplicationEngine

    def settle(self, milliseconds: int = 60) -> None:
        deadline = time.perf_counter() + milliseconds / 1000
        while time.perf_counter() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.002)

    def show(self, page: int, size: tuple[int, int] = DEFAULT_SIZE) -> None:
        self.window.setWidth(size[0])
        self.window.setHeight(size[1])
        self.window.setProperty("currentPage", page)
        self.settle()

    def items(self) -> list[QQuickItem]:
        found: list[QQuickItem] = []
        pending = [self.window.contentItem()]
        while pending:
            item = pending.pop()
            found.append(item)
            pending.extend(item.childItems())
        return found

    def controls(self) -> list[QQuickItem]:
        """Everything on the current page that a keyboard user can reach with Tab."""
        return [
            item
            for item in self.items()
            if item.isVisible() and item.isEnabled() and item.activeFocusOnTab()
        ]

    def named(self, name: str) -> QQuickItem:
        # Repeated items are not Qt children of the window, so look through what is drawn.
        found = [item for item in self.items() if item.objectName() == name]
        assert found, f"no interface element is called {name}"
        return next((item for item in found if item.isVisible()), found[0])

    @property
    def voice(self) -> VoiceConversation:
        return self.controller._voice

    def talk(self) -> None:
        """Press the talk button once, which keeps the stand-in microphone open."""
        self.voice.press()
        self.voice.release()
        self.settle()

    def theme(self, name: str) -> Any:
        probe = QQmlComponent(self.engine)
        folder = QUrl.fromLocalFile(str(Path(main.__file__).with_name("qml") / "Probe.qml"))
        source = f"import QtQuick\nQtObject {{ readonly property var value: Theme.{name} }}"
        probe.setData(source.encode(), folder)
        created = probe.create()
        assert created is not None, probe.errorString()
        return created.property("value")

    def theme_color(self, name: str) -> QColor:
        return QColor(self.theme(name))

    def press(
        self,
        key: Qt.Key,
        modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QCoreApplication.sendEvent(
                self.window, QKeyEvent(kind, key, modifiers)
            )
        self.settle()

    def endless_animations(self) -> int:
        return sum(
            1
            for item in self.items()
            for child in item.children()
            if child.property("running")
            and (
                (child.inherits("QQuickAbstractAnimation") and child.property("loops") == -1)
                or child.inherits("QQuickFrameAnimation")
            )
        )


def describe(item: QQuickItem) -> str:
    text = item.property("text") or item.objectName() or ""
    return f"{item.metaObject().className().split('_QML')[0]} {text!r}"


def start_without_microphone(listener: Listener, detector: Any = None) -> None:
    listener.stop()
    listener._detector = detector
    listener._on = True
    listener.opened.emit()


@pytest.fixture
def interface(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Interface]:
    # Never touch real devices, the user's saved preferences, or the speech model.
    monkeypatch.setattr(system, "reduces_motion", lambda: False)
    QCoreApplication.setOrganizationName("TherapAI-tests")
    QCoreApplication.setApplicationName("TherapAI-tests")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "settings")
    )
    service = TherapAIService(
        SQLiteRepository(tmp_path / "history.sqlite3", TextCipher.for_testing()),
        DeterministicWellbeingResponder(),
    )
    controller = DesktopController(service)
    monkeypatch.setattr(controller, "_start_preferred_camera", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(controller, "_start_shared_camera", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(Listener, "start", start_without_microphone)
    controller._age_confirmed = True
    controller._history = [("assistant", "What is on your mind?"), ("user", "A long day.")]
    controller._refresh_messages()

    QAccessible.setActive(True)
    qmlRegisterType(SharedCameraView, "TherapAI", 1, 0, cast(Any, "SharedCameraView"))
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("therapaiController", controller)
    engine.load(str(Path(main.__file__).with_name("qml") / "Main.qml"))
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)
    ready = Interface(window, controller, engine)
    ready.settle()
    yield ready
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()
    controller.close()
    service.close()
    # Clear this window away here. Left alone, Python may do it on a background voice thread
    # during a later test, and Qt crashes when a window is destroyed from the wrong thread.
    del window, ready, engine, controller
    gc.collect()


def inside_scroll_area(item: QQuickItem) -> bool:
    parent = item.parentItem()
    while parent is not None:
        if parent.inherits("QQuickFlickable"):
            return True
        parent = parent.parentItem()
    return False


@pytest.mark.parametrize("size", [MINIMUM_SIZE, DEFAULT_SIZE])
@pytest.mark.parametrize("page", PAGES)
def test_every_control_can_be_reached_in_the_window(
    interface: Interface, page: int, size: tuple[int, int]
) -> None:
    interface.show(page, size)
    unreachable = []
    for control in interface.controls():
        corner = control.mapToScene(QPointF(control.width(), control.height()))
        too_wide = corner.x() > size[0] - PAGE_MARGIN
        too_low = corner.y() > size[1] and not inside_scroll_area(control)
        if too_wide or too_low:
            unreachable.append(f"{describe(control)} ends at {corner.x():.0f},{corner.y():.0f}")
    assert not unreachable


@pytest.mark.parametrize("page", PAGES)
def test_every_control_has_a_screen_reader_name(interface: Interface, page: int) -> None:
    interface.show(page)
    unnamed = []
    for control in interface.controls():
        accessible = QAccessible.queryAccessibleInterface(control)
        if accessible is None or not accessible.text(QAccessible.Text.Name).strip():
            unnamed.append(describe(control))
    assert not unnamed


@pytest.mark.parametrize("page", PAGES)
def test_keyboard_focus_is_visible_on_every_control(interface: Interface, page: int) -> None:
    interface.window.setProperty("reduceMotion", True)
    interface.show(page)
    interface.window.contentItem().forceActiveFocus()
    interface.settle(300)
    unmarked = []
    for control in interface.controls():
        control.forceActiveFocus(Qt.FocusReason.TabFocusReason)
        interface.settle(200)  # Focus may scroll the page, so measure where the control ends up.
        after = interface.window.grabWindow()
        corner = control.mapToScene(QPointF(0, 0))
        area = QRectF(corner, control.size()).adjusted(-4, -4, 4, 4).toRect()
        control.setFocus(False)
        interface.settle(200)
        before = interface.window.grabWindow()
        if after.copy(area) == before.copy(area):
            unmarked.append(describe(control))
    assert not unmarked


def test_voice_button_works_from_the_keyboard(interface: Interface) -> None:
    button = interface.named("voiceButton")

    button.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    interface.press(Qt.Key.Key_Space)

    assert interface.voice.property("microphone_on") is True
    assert "Press again to send" in interface.named("voiceStatus").property("text")

    interface.press(Qt.Key.Key_Space)
    interface.settle(300)

    assert interface.voice.property("microphone_on") is False


@pytest.mark.parametrize("page", PAGES)
def test_no_text_is_smaller_than_12_pixels(interface: Interface, page: int) -> None:
    interface.show(page)
    small = {
        f"{item.property('text')!r} at {QFontInfo(item.property('font')).pixelSize()}px"
        for item in interface.items()
        if item.inherits("QQuickText") and QFontInfo(item.property("font")).pixelSize() < 12
    }
    assert not small


@pytest.mark.parametrize("page", PAGES)
def test_nothing_moves_while_nothing_is_happening(interface: Interface, page: int) -> None:
    interface.show(page)
    interface.settle(400)
    assert interface.endless_animations() == 0


def test_reduced_motion_stops_every_endless_animation(interface: Interface) -> None:
    controller = interface.controller
    interface.show(TALK)
    controller._pending_message = "Hello"
    controller._is_thinking = True
    controller._refresh_messages()
    controller.state_changed.emit()
    interface.talk()
    assert interface.endless_animations() > 0

    interface.window.setProperty("reduceMotion", True)
    interface.settle()

    assert interface.endless_animations() == 0
    assert interface.named("listeningRing").isVisible(), "nothing shows that the microphone is on"


def luminance(color: QColor) -> float:
    channels = [
        value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
        for value in (color.redF(), color.greenF(), color.blueF())
    ]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


@pytest.mark.parametrize("surface", ["background", "field", "raised"])
def test_control_outlines_meet_the_3_to_1_contrast_minimum(
    interface: Interface, surface: str
) -> None:
    outline = luminance(interface.theme_color("controlStroke"))
    behind = luminance(interface.theme_color(surface))
    assert (outline + 0.05) / (behind + 0.05) >= 3


@pytest.mark.parametrize("name", ["deleteDataButton", "personalWords"])
def test_tabbing_to_a_control_scrolls_it_into_view(interface: Interface, name: str) -> None:
    interface.show(SETTINGS, MINIMUM_SIZE)
    control = interface.named(name)
    away = "deleteDataButton" if name == "personalWords" else "personalWords"

    interface.named(away).forceActiveFocus(Qt.FocusReason.TabFocusReason)
    interface.settle()
    control.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    interface.settle()

    assert control.mapToScene(QPointF(0, 0)).y() >= 80
    assert control.mapToScene(QPointF(0, control.height())).y() <= MINIMUM_SIZE[1]


def test_motion_switch_changes_the_saved_preference(interface: Interface) -> None:
    interface.show(SETTINGS)
    assert interface.window.property("reduceMotion") is False

    interface.named("reduceMotionToggle").forceActiveFocus(Qt.FocusReason.TabFocusReason)
    interface.press(Qt.Key.Key_Space)

    assert interface.window.property("reduceMotion") is True
