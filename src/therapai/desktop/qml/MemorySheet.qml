pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Everything TherapAI remembers: notes it took, and the past chats it can look things up in.
AppSheet {
    id: sheet

    readonly property var memory: therapaiController.memory
    property bool showChats: false
    readonly property var rows: showChats ? memory.chats : memory.notes

    // A change rebuilds the list, so go back to the same place and keep the keyboard in the window.
    function change(action) {
        const place = scroll.contentItem.contentY
        action()
        done.forceActiveFocus()
        Qt.callLater(() => {
            const area = scroll.contentItem
            area.contentY = Math.max(0, Math.min(place, area.contentHeight - area.height))
        })
    }

    width: 720
    height: Math.min(680, parent ? parent.height - 60 : 680)
    title: "What TherapAI remembers"
    onAboutToShow: { showChats = false; memory.refresh() }
    onOpened: done.forceActiveFocus()

    contentItem: ColumnLayout {
        objectName: "memorySheet"
        spacing: 14

        AppText { heading: true; font.pixelSize: 22; text: sheet.title }
        SegmentedChoice {
            label: "Show"
            choices: ["Notes", "Past chats"]
            current: sheet.showChats ? 1 : 0
            onChosen: index => sheet.showChats = index === 1
        }
        AppText {
            quiet: true
            text: sheet.showChats
                  ? "Words from these chats can come up again when they fit what you say. Deleting a chat also deletes the notes taken from it."
                  : "Short notes from your chats. They can be wrong, so correct or delete any of them. TherapAI does not change a note you corrected."
        }

        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth

            ColumnLayout {
                x: 4 // Room for the focus ring, which the scrolling area would cut off.
                width: scroll.availableWidth - 18
                spacing: 10

                AppText {
                    objectName: "nothingRemembered"
                    visible: sheet.rows.length === 0
                    color: Theme.muted
                    text: sheet.showChats ? "No past chats." : "No notes yet. They appear after a few messages with Gemini."
                }
                Repeater {
                    model: sheet.rows
                    MemoryRow {
                        chat: sheet.showChats
                        onCorrected: text => sheet.change(() => sheet.memory.correct_note(modelData.id, text))
                        onDeleted: sheet.change(() => chat ? sheet.memory.delete_chat(modelData.id)
                                                           : sheet.memory.delete_note(modelData.id))
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            ConfirmButton {
                objectName: "deleteNotes"
                visible: !sheet.showChats && sheet.memory.notes.length > 0
                text: "Delete all notes"
                question: "Delete every note?"
                onConfirmed: sheet.change(() => sheet.memory.delete_notes())
            }
            Item { Layout.fillWidth: true }
            AppButton { id: done; text: "Close"; onClicked: sheet.close() }
        }
    }
}
