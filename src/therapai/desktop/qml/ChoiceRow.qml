import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// One question with five worded answers. value is 1 to 5, or 0 until something is chosen.
ColumnLayout {
    id: row

    required property string label
    required property var choices
    property int value: 0

    spacing: 8

    function move(from, step) {
        const next = Math.max(0, Math.min(choices.length - 1, from + step))
        value = next + 1
        answers.itemAt(next).forceActiveFocus(Qt.TabFocusReason)
    }

    AppText { text: row.label; font.weight: Font.Medium }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Repeater {
            id: answers
            model: row.choices

            RadioButton {
                id: answer

                required property int index
                required property string modelData

                objectName: "choice-" + row.label + "-" + modelData
                Accessible.name: row.label + ": " + modelData
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                implicitHeight: 44
                hoverEnabled: true
                text: modelData
                font.pixelSize: Theme.body
                checked: row.value === index + 1
                // Like any radio group: Tab reaches the group once, arrow keys move inside it.
                activeFocusOnTab: row.value === index + 1 || (row.value === 0 && index === 0)
                onClicked: row.value = index + 1
                Keys.onLeftPressed: row.move(index, -1)
                Keys.onRightPressed: row.move(index, 1)

                indicator: Item {}
                contentItem: Text {
                    text: answer.text
                    font.pixelSize: Theme.body
                    font.weight: answer.checked ? Font.DemiBold : Font.Normal
                    color: answer.checked ? Theme.inkOnAccent : Theme.ink
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                background: Rectangle {
                    radius: Theme.radius
                    color: answer.checked ? Theme.accent : (answer.hovered ? Theme.raised : "transparent")
                    border.width: 1
                    border.color: answer.checked ? Theme.accent : Theme.controlStroke
                    FocusRing { control: answer }
                }
            }
        }
    }
}
