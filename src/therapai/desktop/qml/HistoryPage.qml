import QtQuick
import QtQuick.Layouts

Item {
    RowLayout {
        anchors.fill: parent
        spacing: 24

        GlassPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 28
                spacing: 16
                AppText { heading: true; font.pixelSize: Theme.title; text: "Your check-ins" }
                ReadingArea { textName: "checkInText"; label: "Your check-ins"; text: therapaiController.check_in_summary }
            }
        }
        GlassPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 28
                spacing: 16
                AppText { heading: true; font.pixelSize: Theme.title; text: "Expression estimates" }
                AppText { quiet: true; text: "How your expression looked to the camera. Not a measure of how you felt." }
                ReadingArea { textName: "expressionText"; label: "Expression estimates"; text: therapaiController.emotion_history_summary }
            }
        }
    }
}
