"""Qt list model for the visible conversation."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import (
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
)

_NO_PARENT = QModelIndex()


class MessageListModel(QAbstractListModel):
    """Reports row-level changes so QML keeps the message bubbles that did not change."""

    ROLE = Qt.ItemDataRole.UserRole + 1
    CONTENT = Qt.ItemDataRole.UserRole + 2

    def __init__(self) -> None:
        super().__init__()
        self._messages: list[tuple[str, str]] = []

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = _NO_PARENT) -> int:
        return 0 if parent.isValid() else len(self._messages)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._messages):
            return None
        message_role, content = self._messages[index.row()]
        if role == self.ROLE:
            return message_role
        if role == self.CONTENT:
            return content
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        return {
            self.ROLE: QByteArray(b"messageRole"),
            self.CONTENT: QByteArray(b"messageContent"),
        }

    def sync(self, messages: Sequence[tuple[str, str]]) -> None:
        """Move to ``messages`` using the smallest set of row changes at the end of the chat."""

        target = list(messages)
        shared = min(len(self._messages), len(target))
        for row in range(shared):
            if self._messages[row] == target[row]:
                continue
            if self._messages[row][0] != target[row][0]:
                shared = row
                break
            self._messages[row] = target[row]
            changed = self.index(row)
            self.dataChanged.emit(changed, changed, [self.CONTENT])
        if len(self._messages) > shared:
            self.beginRemoveRows(_NO_PARENT, shared, len(self._messages) - 1)
            del self._messages[shared:]
            self.endRemoveRows()
        if len(target) > shared:
            self.beginInsertRows(_NO_PARENT, shared, len(target) - 1)
            self._messages.extend(target[shared:])
            self.endInsertRows()
