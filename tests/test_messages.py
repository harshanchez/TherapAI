from __future__ import annotations

from therapai.desktop.messages import MessageListModel


def watched_model(messages: list[tuple[str, str]]) -> tuple[MessageListModel, list[tuple[str, int, int]]]:
    model = MessageListModel()
    model.sync(messages)
    events: list[tuple[str, int, int]] = []
    model.rowsInserted.connect(lambda _parent, first, last: events.append(("insert", first, last)))
    model.rowsRemoved.connect(lambda _parent, first, last: events.append(("remove", first, last)))
    model.dataChanged.connect(
        lambda top, bottom, _roles: events.append(("change", top.row(), bottom.row()))
    )
    model.modelReset.connect(lambda: events.append(("reset", -1, -1)))
    return model, events


def contents(model: MessageListModel) -> list[str]:
    return [
        model.data(model.index(row), MessageListModel.CONTENT) for row in range(model.rowCount())
    ]


def test_new_messages_are_inserted_without_touching_earlier_rows() -> None:
    model, events = watched_model([("user", "one"), ("assistant", "two")])

    model.sync([("user", "one"), ("assistant", "two"), ("user", "three"), ("assistant", "…")])

    assert events == [("insert", 2, 3)]
    assert contents(model) == ["one", "two", "three", "…"]


def test_placeholder_is_updated_in_place_when_the_reply_arrives() -> None:
    model, events = watched_model([("user", "one"), ("assistant", "Thinking…")])

    model.sync([("user", "one"), ("assistant", "A reply")])

    assert events == [("change", 1, 1)]
    assert contents(model) == ["one", "A reply"]


def test_unchanged_messages_emit_nothing() -> None:
    model, events = watched_model([("user", "one")])

    model.sync([("user", "one")])

    assert events == []


def test_removed_messages_are_dropped_from_the_end() -> None:
    model, events = watched_model([("user", "one"), ("user", "two"), ("assistant", "three")])

    model.sync([("user", "one")])

    assert events == [("remove", 1, 2)]
    assert contents(model) == ["one"]


def test_qml_role_names_match_the_delegate_properties() -> None:
    names = {bytes(name.data()).decode() for name in MessageListModel().roleNames().values()}

    assert names == {"messageRole", "messageContent"}
