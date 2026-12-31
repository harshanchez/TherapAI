pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic

// Two or more choices in one track. The highlight slides to the chosen one.
Item {
    id: segments

    required property string label
    required property var choices
    property int current: 0
    property var icons: []
    property real cellHeight: 36
    property bool filled: true
    property bool overCamera: false
    // Give every choice the same width and fill the space, instead of fitting the words.
    property bool stretch: false
    // The cell reports itself, because asking the Repeater before it is ready gives nothing.
    property Item marked: null
    property bool sliding: false // Slide for a choice, not when the page first opens.
    signal chosen(int index)

    // Tab reaches the group once and the arrow keys move inside it, like any radio group.
    function move(from, step) {
        const next = Math.max(0, Math.min(choices.length - 1, from + step))
        if (next === from)
            return
        chosen(next)
        cells.itemAt(next).forceActiveFocus(Qt.TabFocusReason)
    }

    implicitWidth: row.implicitWidth + 8
    implicitHeight: cellHeight + 8
    Accessible.role: Accessible.Grouping
    Accessible.name: label

    Rectangle {
        anchors.fill: parent
        visible: segments.filled
        radius: height / 2
        color: segments.overCamera ? Theme.glassOverCamera : Theme.well
        border { width: 1; color: Theme.glassEdge }
    }
    Rectangle {
        objectName: "highlight"
        readonly property Item cell: segments.marked
        visible: cell !== null && segments.current >= 0
        x: row.x + (cell ? cell.x : 0)
        y: row.y
        width: cell ? cell.width : 0
        height: segments.cellHeight
        radius: height / 2
        color: Theme.accent
        Behavior on x { enabled: segments.sliding && !Theme.reduceMotion; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: segments.sliding && !Theme.reduceMotion; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
    }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

        Repeater {
            id: cells
            model: segments.choices

            RadioButton {
                id: cell

                required property int index
                required property string modelData

                objectName: "choice-" + segments.label + "-" + modelData
                Accessible.name: segments.label + ": " + modelData
                width: segments.stretch ? (segments.width - 8) / segments.choices.length - row.spacing : implicitWidth
                height: segments.cellHeight
                leftPadding: segments.stretch ? 4 : 16
                rightPadding: segments.stretch ? 4 : 16
                topPadding: 0
                bottomPadding: 0
                hoverEnabled: true
                checked: segments.current === index
                activeFocusOnTab: checked || (segments.current < 0 && index === 0)
                onClicked: segments.chosen(index)
                readonly property bool isCurrent: segments.current === index
                onIsCurrentChanged: if (isCurrent) { segments.sliding = segments.marked !== null && segments.visible; segments.marked = cell }
                Component.onCompleted: if (isCurrent) segments.marked = cell
                Keys.onLeftPressed: segments.move(index, -1)
                Keys.onRightPressed: segments.move(index, 1)

                indicator: null
                contentItem: Item {
                    implicitWidth: parts.implicitWidth
                    Row {
                        id: parts
                        anchors.centerIn: parent
                        spacing: 8
                        Icon {
                            visible: segments.icons.length > cell.index
                            anchors.verticalCenter: parent.verticalCenter
                            name: segments.icons[cell.index] ?? "talk"
                            size: 18
                            color: words.color
                        }
                        Text {
                            id: words
                            anchors.verticalCenter: parent.verticalCenter
                            text: cell.modelData
                            color: cell.checked ? Theme.inkOnAccent : (cell.hovered || segments.stretch ? Theme.ink : Theme.muted)
                            font.pixelSize: Theme.body
                            font.weight: Font.Medium
                        }
                    }
                }
                background: Rectangle {
                    radius: height / 2
                    color: cell.hovered && !cell.checked ? Theme.card : "transparent"
                    FocusRing { control: cell }
                }
            }
        }
    }
}
