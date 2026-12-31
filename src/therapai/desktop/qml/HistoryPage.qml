pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    RowLayout {
        anchors.fill: parent
        spacing: 20

        GlassPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            ColumnLayout {
                anchors { fill: parent; margins: 28; rightMargin: 16; bottomMargin: 16 }
                spacing: 18
                AppText { heading: true; font.pixelSize: Theme.title; text: "Your check-ins" }
                AppText {
                    objectName: "noCheckIns"
                    visible: list.count === 0
                    Layout.fillHeight: true
                    color: Theme.muted
                    text: "No check-ins yet. Your first one stays on this PC."
                }
                ListView {
                    id: list
                    objectName: "checkInList"
                    visible: count > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    activeFocusOnTab: true
                    Accessible.role: Accessible.List
                    Accessible.name: "Your check-ins"
                    clip: true
                    spacing: 12
                    boundsBehavior: Flickable.StopAtBounds
                    model: therapaiController.check_ins
                    Keys.onPressed: event => KeyScroll.handle(list, event)
                    ScrollBar.vertical: ScrollBar {}
                    delegate: CheckInCard { width: ListView.view.width - 14 }
                    Rectangle {
                        parent: list.parent
                        x: list.x - 6; y: list.y - 6
                        width: list.width + 12; height: list.height + 12
                        visible: list.activeFocus
                        color: "transparent"
                        radius: 24
                        border { width: 2; color: Theme.ink }
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 28
                spacing: 18
                AppText { heading: true; font.pixelSize: Theme.title; text: "Expression estimates" }
                AppText { quiet: true; text: "How your expression looked to the camera. Not a measure of how you felt." }
                ReadingArea { textName: "expressionText"; label: "Expression estimates"; text: therapaiController.emotion_history_summary }
            }
        }
    }
}
