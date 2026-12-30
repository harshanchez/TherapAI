"""What the real Main.qml does when someone uses it, including when things go wrong."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QPointF, QSettings, Qt
from PySide6.QtMultimedia import QMediaRecorder
from PySide6.QtQuick import QQuickItem
from test_interface import (
    CHECK_IN,
    DEFAULT_SIZE,
    HISTORY,
    MINIMUM_SIZE,
    SETTINGS,
    TALK,
    Interface,
    interface,
)

__all__ = ["interface"]


def button(interface: Interface, text: str) -> QQuickItem:
    return next(
        item for item in interface.controls() if item.property("text") == text
    )


def activate(interface: Interface, item: QQuickItem) -> None:
    item.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    interface.press(Qt.Key.Key_Space)


def recorder(interface: Interface) -> QMediaRecorder:
    session = interface.window.findChild(QObject, "audioSession")
    assert session is not None
    found = session.property("recorder")
    assert isinstance(found, QMediaRecorder)
    return found


def begin_fake_recording(interface: Interface, path: Path) -> None:
    """Put the page in its recording state without opening a microphone."""
    path.write_bytes(b"voice")
    interface.voice.setProperty("pendingPath", str(path))
    interface.voice.setProperty("recording", True)
    interface.settle()


def test_choosing_the_open_page_again_keeps_it_highlighted(interface: Interface) -> None:
    interface.show(CHECK_IN)
    current = button(interface, "Check in")
    activate(interface, current)
    assert interface.window.property("currentPage") == CHECK_IN
    assert current.property("checked") is True


def test_message_is_kept_when_it_cannot_be_sent(
    interface: Interface, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(interface.controller, "_eligible", lambda: False)
    interface.show(TALK)
    box = interface.named("chatInput")
    box.setProperty("text", "Something I took time to write")
    activate(interface, button(interface, "Send"))
    assert box.property("text") == "Something I took time to write"


def test_message_comes_back_when_the_chat_service_fails(
    interface: Interface, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(*_args: object) -> None:
        raise RuntimeError("Gemini is temporarily unavailable (HTTP 503).")

    monkeypatch.setattr(interface.controller._service, "send_message_stream", unavailable)
    interface.show(TALK)
    box = interface.named("chatInput")
    box.setProperty("text", "Something I took time to write")
    activate(interface, button(interface, "Send"))
    interface.settle(300)
    assert box.property("text") == "Something I took time to write"


def test_recorder_failure_ends_the_recording_and_deletes_the_file(
    interface: Interface, tmp_path: Path
) -> None:
    recording = tmp_path / "voice.wav"
    begin_fake_recording(interface, recording)
    recorder(interface).errorOccurred.emit(
        QMediaRecorder.Error.ResourceError, "The microphone was unplugged."
    )
    interface.settle(300)
    assert interface.voice.property("recording") is False
    assert not recording.exists()


def test_recording_can_be_stopped_while_a_reply_is_on_its_way(
    interface: Interface, tmp_path: Path
) -> None:
    begin_fake_recording(interface, tmp_path / "voice.wav")
    interface.controller._is_thinking = True
    interface.controller.state_changed.emit()
    interface.settle()
    assert interface.named("voiceButton").isEnabled()


def test_recording_is_deleted_when_it_may_not_be_sent(
    interface: Interface, tmp_path: Path
) -> None:
    recording = tmp_path / "voice.wav"
    recording.write_bytes(b"voice")
    interface.controller.set_age_confirmed(False)
    interface.controller.finish_voice_recording(str(recording))
    assert not recording.exists()


def test_closing_the_window_deletes_an_unfinished_recording(
    interface: Interface, tmp_path: Path
) -> None:
    recording = tmp_path / "voice.wav"
    begin_fake_recording(interface, recording)
    interface.window.close()
    interface.settle(300)
    assert not recording.exists()


def test_voice_message_is_not_lost_when_a_reply_is_on_its_way(interface: Interface) -> None:
    interface.show(TALK)
    interface.controller._is_thinking = True
    interface.controller._apply_voice_transcript("I said this out loud")
    interface.settle()
    assert interface.named("chatInput").property("text") == "I said this out loud"


def test_reply_that_arrives_after_deletion_is_not_kept(
    interface: Interface, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller = interface.controller
    release = threading.Event()
    model = controller._service._chat_model
    original = model.reply

    def slow(*args: object, **kwargs: object) -> object:
        release.wait(5)
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(model, "reply", slow)
    controller.send_message("Please forget this")
    interface.settle()
    controller.delete_all_data()
    release.set()
    interface.settle(400)
    assert controller._history == []
    assert controller.is_thinking is False
    assert controller._status.startswith("All local check-ins")
    assert controller._service.export_data()["conversations"] == []
    assert interface.named("chatInput").property("text") == ""


def test_newest_message_is_scrolled_fully_into_view(interface: Interface) -> None:
    controller = interface.controller
    controller._history = [("assistant", f"Message {n}") for n in range(40)]
    controller._refresh_messages()
    interface.show(TALK)
    interface.settle(200)
    controller._history.append(("assistant", "A longer reply that needs several lines. " * 12))
    controller._refresh_messages()
    interface.settle(300)
    assert interface.named("messagesView").property("atYEnd") is True


def test_reading_earlier_messages_is_not_interrupted(interface: Interface) -> None:
    controller = interface.controller
    controller._history = [("assistant", f"Message {n}") for n in range(40)]
    controller._refresh_messages()
    interface.show(TALK)
    interface.settle(200)
    messages = interface.named("messagesView")
    messages.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    interface.press(Qt.Key.Key_Home)
    controller._history[-1] = ("assistant", "This reply grew while reading. " * 12)
    controller._refresh_messages()
    interface.settle(300)
    assert messages.property("contentY") == messages.property("originY")


def test_conversation_can_be_scrolled_from_the_keyboard(interface: Interface) -> None:
    interface.controller._history = [("assistant", f"Message {n}") for n in range(40)]
    interface.controller._refresh_messages()
    interface.show(TALK)
    messages = interface.named("messagesView")
    interface.settle(200)
    assert messages in interface.controls()
    messages.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    end = messages.property("contentY")
    interface.press(Qt.Key.Key_PageUp)
    assert messages.property("contentY") < end


@pytest.mark.parametrize("name", ["checkInText", "expressionText"])
def test_long_history_wraps_inside_its_card(interface: Interface, name: str) -> None:
    interface.show(HISTORY, MINIMUM_SIZE)
    text = interface.named(name)
    text.setProperty("text", "a long line of recorded history " * 30)
    interface.settle()
    card = text.parentItem().parentItem()
    assert text.width() <= card.width()
    assert text.property("lineCount") > 1


def test_whole_status_message_can_be_read(interface: Interface) -> None:
    controller = interface.controller
    controller._status = (
        "Chat connection failed: All configured chat providers are unavailable. Last error: "
        "Gemini is temporarily unavailable (HTTP 503). Wait a minute and try again, or choose "
        "local mode in Chat model and privacy to keep talking without the internet."
    )
    controller.state_changed.emit()
    interface.show(TALK, MINIMUM_SIZE)
    assert interface.named("statusText").property("truncated") is False


def test_delete_dialog_says_what_its_button_does(interface: Interface) -> None:
    interface.show(SETTINGS)
    activate(interface, interface.named("deleteDataButton"))
    interface.settle(300)
    labels = [item.property("text") for item in interface.controls()]
    assert "Delete everything" in labels
    assert "OK" not in labels


def choose(interface: Interface, name: str) -> None:
    activate(
        interface,
        next(item for item in interface.items() if item.objectName() == f"choice-{name}"),
    )


def test_check_in_is_saved_with_the_words_that_were_chosen(interface: Interface) -> None:
    interface.show(CHECK_IN)
    choose(interface, "Mood-Good")
    choose(interface, "Energy-Low")
    choose(interface, "Stress-Calm")
    activate(interface, button(interface, "Save check-in"))
    saved = interface.controller._service.list_check_ins()
    assert [(item.mood, item.energy, item.stress) for item in saved] == [(4, 2, 1)]
    interface.show(HISTORY)
    shown = interface.named("checkInText").property("text")
    assert "Mood good" in shown and "Energy low" in shown and "Stress calm" in shown


def test_unfinished_check_in_is_not_saved_as_a_guess(interface: Interface) -> None:
    interface.show(CHECK_IN)
    choose(interface, "Mood-Good")
    interface.named("checkInNote").setProperty("text", "Keep this note")
    activate(interface, button(interface, "Save check-in"))
    assert interface.controller._service.list_check_ins() == []
    assert interface.named("checkInNote").property("text") == "Keep this note"
    assert "energy" in interface.named("statusText").property("text")


def test_saved_check_in_leaves_a_blank_form(interface: Interface) -> None:
    interface.show(CHECK_IN)
    for name in ("Mood-Good", "Energy-Low", "Stress-Calm"):
        choose(interface, name)
    interface.named("checkInNote").setProperty("text", "A note")
    activate(interface, button(interface, "Save check-in"))
    assert interface.named("checkInNote").property("text") == ""
    chosen = [
        item
        for item in interface.items()
        if item.objectName().startswith("choice-") and item.property("checked")
    ]
    assert chosen == []


def test_arrow_keys_move_between_choices(interface: Interface) -> None:
    interface.show(CHECK_IN)
    choose(interface, "Mood-Okay")
    interface.press(Qt.Key.Key_Right)
    assert interface.named("choice-Mood-Good").property("checked") is True
    assert interface.named("choice-Mood-Good").hasActiveFocus()


def test_first_screen_asks_for_age_before_anything_else(interface: Interface) -> None:
    controller = interface.controller
    controller.set_age_confirmed(False)
    controller._session_initialization_started = True
    interface.settle()
    assert not interface.named("chatInput").isVisible()
    activate(interface, interface.named("confirmAgeButton"))
    interface.settle()
    assert controller._age_confirmed is True
    assert interface.named("chatInput").isVisible()


@pytest.mark.parametrize("wanted", [True, False])
def test_first_screen_camera_choice_is_respected(interface: Interface, wanted: bool) -> None:
    controller = interface.controller
    controller.set_age_confirmed(False)
    controller._session_initialization_started = True
    interface.settle()
    choice = interface.named("welcomeCameraChoice")
    assert choice.property("checked") is True
    if not wanted:
        activate(interface, choice)
    activate(interface, interface.named("confirmAgeButton"))
    assert controller._camera_enabled is wanted


def test_camera_can_be_turned_off_from_the_conversation(interface: Interface) -> None:
    interface.show(TALK)
    activate(interface, button(interface, "Turn camera off"))
    assert interface.controller._camera_enabled is False
    assert not interface.named("cameraPreview").isVisible()
    assert not interface.named("cameraEdge").isVisible()
    assert button(interface, "Turn camera on")


def test_enter_sends_and_shift_enter_starts_a_new_line(
    interface: Interface, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        interface.controller._service, "send_message_stream", lambda *a: sent.append(a)
    )
    interface.show(TALK)
    box = interface.named("chatInput")
    box.setProperty("text", "First line")
    box.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    interface.press(Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert "\n" in box.property("text")
    assert sent == []
    interface.press(Qt.Key.Key_Return)
    assert len(sent) == 1


def test_each_page_starts_without_an_old_message(interface: Interface) -> None:
    interface.controller._status = "Answered by Gemini Helium. Saved on this PC."
    interface.controller.state_changed.emit()
    interface.show(TALK)
    activate(interface, button(interface, "Check in"))
    assert interface.named("statusText").property("text") == ""


@pytest.mark.parametrize("size", [MINIMUM_SIZE, DEFAULT_SIZE])
def test_camera_fills_most_of_the_screen_with_chat_on_the_right(
    interface: Interface, size: tuple[int, int]
) -> None:
    interface.show(TALK, size)
    camera, chat = interface.named("cameraPreview"), interface.named("messagesView")
    assert camera.width() * camera.height() > 0.45 * size[0] * size[1]
    assert camera.width() > 2 * chat.width()
    assert chat.mapToScene(QPointF(0, 0)).x() > camera.mapToScene(QPointF(camera.width(), 0)).x()


def test_talk_button_is_the_largest_button(interface: Interface) -> None:
    interface.show(TALK)
    talk = interface.named("voiceButton")
    assert talk.width() >= 140
    assert talk.height() >= 3 * button(interface, "Send").height()


def test_recording_note_does_not_cover_the_expression_note(interface: Interface) -> None:
    controller = interface.controller
    controller._camera_live = True
    controller._voice_status = "Recording locally"
    controller.state_changed.emit()
    interface.show(TALK, MINIMUM_SIZE)
    assert interface.named("voiceNote").isVisible()
    assert not interface.named("expressionNote").isVisible()


def test_camera_stays_on_when_other_pages_open(interface: Interface) -> None:
    controller = interface.controller
    controller._qt_camera_enabled = True
    for page in (CHECK_IN, HISTORY, SETTINGS, TALK):
        interface.show(page)
        assert controller._camera_enabled is True
        assert controller._qt_camera_enabled is True
    assert interface.named("cameraPreview").isVisible()


def test_camera_picture_has_only_a_slim_edge(interface: Interface) -> None:
    interface.show(TALK)
    stage, picture = interface.named("cameraStage"), interface.named("cameraPreview")
    assert 0 <= stage.width() - picture.width() <= 8
    assert 0 <= stage.height() - picture.height() <= 8


def test_camera_view_stays_still_when_the_pointer_moves(interface: Interface) -> None:
    interface.show(TALK)
    stage, talk = interface.named("cameraStage"), interface.named("voiceButton")

    def corners() -> list[tuple[float, float]]:
        width, height = stage.width(), stage.height()
        points = [QPointF(x, y) for x in (0, width) for y in (0, height)]
        return [stage.mapToScene(point).toTuple() for point in points]

    still, talk_before = corners(), talk.x()
    interface.window.setProperty("lookX", 1.0)
    interface.window.setProperty("lookY", 1.0)
    interface.settle(700)

    assert talk.x() != talk_before, "the pointer did not move the scene at all"
    assert corners() == still


@pytest.mark.parametrize(("page", "link"), [(TALK, "noteGuideLink"), (SETTINGS, "settingsGuideLink")])
def test_person_can_read_how_expressions_are_estimated(
    interface: Interface, page: int, link: str
) -> None:
    controller = interface.controller
    controller._camera_live = True
    controller.state_changed.emit()
    interface.show(page, MINIMUM_SIZE)
    opener = interface.named(link)
    activate(interface, opener)
    interface.settle(300)

    guide = interface.named("expressionGuide")
    assert guide.isVisible()
    words = " ".join(
        str(item.property("text")) for item in interface.items() if item.isVisible()
    )
    assert "cannot tell how you feel" in words
    assert "never leave this PC" in words
    assert guide.mapToScene(QPointF(0, 0)).y() >= 0
    assert guide.mapToScene(QPointF(0, guide.height())).y() <= MINIMUM_SIZE[1]

    interface.press(Qt.Key.Key_Escape)
    interface.settle(300)
    assert not guide.isVisible()
    assert opener.hasActiveFocus()


def test_mood_graph_follows_the_face_and_explains_itself(interface: Interface) -> None:
    interface.show(TALK, MINIMUM_SIZE)
    mood = interface.controller._mood
    assert interface.named("moodPhrase").property("text") == "No guess yet"
    mood.face({"happiness": 0.9, "neutral": 0.1})
    interface.settle()
    assert interface.named("moodPhrase").property("text") == "You seem cheerful"

    panel, chat = interface.named("moodPanel"), interface.named("chatInput")
    assert panel.mapToScene(QPointF(0, 0)).y() >= 0
    assert panel.mapToScene(QPointF(0, panel.height())).y() < chat.mapToScene(QPointF(0, 0)).y()

    activate(interface, panel)
    interface.settle(300)
    shown = interface.named("moodDetails")
    assert shown.isVisible()
    assert shown.mapToScene(QPointF(0, 0)).y() >= 0
    assert shown.mapToScene(QPointF(0, shown.height())).y() <= MINIMUM_SIZE[1]
    words = " ".join(str(i.property("text")) for i in interface.items() if i.isVisible())
    assert "cannot tell how you feel" in words
    assert "Face, 100% of the guess" in words


def test_mood_graph_can_be_switched_off(interface: Interface, saved_settings: QSettings) -> None:
    interface.show(SETTINGS)
    activate(interface, interface.named("moodToggle"))
    interface.show(TALK)
    assert not interface.named("moodPanel").isVisible()
    saved_settings.sync()
    assert saved_settings.value("mood/enabled", True, type=bool) is False


def test_turning_the_camera_off_takes_the_face_out_of_the_guess(interface: Interface) -> None:
    interface.controller._mood.face({"happiness": 1.0})
    interface.controller.set_camera_enabled(False)
    assert interface.controller._mood.known is False


def test_voice_is_read_for_tone_and_the_file_is_still_deleted(
    interface: Interface, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from therapai.desktop import controller as module

    recording = tmp_path / "therapai-voice-1.wav"
    recording.write_bytes(b"voice")
    heard: list[object] = []
    monkeypatch.setattr(interface.controller._transcriber, "transcribe", lambda _path: "I'm fine")
    monkeypatch.setattr(module, "read_samples", lambda path: f"samples of {Path(path).name}")
    monkeypatch.setattr(interface.controller._mood, "heard", heard.append)
    interface.controller.finish_voice_recording(str(recording))
    interface.settle(400)
    assert heard == ["samples of therapai-voice-1.wav"]
    assert not recording.exists()
