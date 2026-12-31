pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts

// One saved check-in: when it was, the three answers, and the note if there is one.
Rectangle {
    id: card

    required property var modelData

    implicitHeight: body.implicitHeight + 34
    radius: 20
    color: Theme.card
    border { width: 1; color: Theme.divider }
    Accessible.role: Accessible.StaticText
    Accessible.name: modelData.when + ". " + modelData.answers.map(answer => answer.name + " " + answer.word.toLowerCase()).join(", ")
                     + (modelData.note === "" ? "" : ". " + modelData.note)

    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 17; leftMargin: 20; rightMargin: 20 }
        spacing: 12

        AppText { quiet: true; text: card.modelData.when }
        RowLayout {
            Layout.fillWidth: true
            spacing: 18
            Repeater {
                model: card.modelData.answers
                ColumnLayout {
                    id: answer
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    spacing: 4
                    AppText { quiet: true; text: answer.modelData.name }
                    AppText { font.weight: Font.Medium; text: answer.modelData.word }
                    Row { // The answer from one to five.
                        Layout.topMargin: 3
                        spacing: 4
                        Repeater {
                            model: 5
                            Rectangle {
                                required property int index
                                width: 16; height: 5; radius: 2.5
                                color: index < answer.modelData.value ? Theme.accent : "#33ffffff"
                            }
                        }
                    }
                }
            }
        }
        AppText { visible: text !== ""; text: card.modelData.note }
    }
}
