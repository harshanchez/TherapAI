import QtQuick
import QtQuick.Layouts

// One memory note that can be corrected, or one past chat. Both can be deleted.
Rectangle {
    id: row

    required property var modelData
    required property bool chat
    property bool editing: false
    signal corrected(string text)
    signal deleted()

    Layout.fillWidth: true
    implicitHeight: body.implicitHeight + 30
    radius: 18
    color: Theme.card
    border { width: 1; color: Theme.divider }

    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 15; leftMargin: 18; rightMargin: 18 }
        spacing: 6

        AppText {
            quiet: true
            text: row.chat ? row.modelData.when + ", " + row.modelData.count
                           : row.modelData.kind + ", " + row.modelData.when + (row.modelData.corrected ? ", corrected by you" : "")
        }
        AppText { visible: !row.editing; text: row.chat ? row.modelData.opening : row.modelData.text }
        AppTextArea {
            id: words
            visible: row.editing
            Layout.fillWidth: true
            Layout.preferredHeight: 84
            inputName: "noteText"
            label: "Note"
            nextInTabOrder: save
        }
        RowLayout {
            spacing: 18
            AppButton {
                visible: !row.chat && !row.editing
                kind: "link"
                text: "Correct"
                Accessible.name: "Correct: " + (row.modelData.text ?? "")
                onClicked: { words.text = row.modelData.text; row.editing = true; words.focusInput() }
            }
            AppButton {
                id: save
                visible: row.editing
                kind: "link"
                text: "Save"
                enabled: words.text.trim() !== ""
                onClicked: row.corrected(words.text)
            }
            AppButton { visible: row.editing; kind: "link"; text: "Cancel"; onClicked: row.editing = false }
            ConfirmButton {
                visible: !row.editing
                kind: "link"
                text: "Delete"
                question: row.chat ? "Delete this chat and its notes?" : "Delete this note?"
                about: row.chat ? row.modelData.opening : row.modelData.text
                onConfirmed: row.deleted()
            }
        }
    }
}
