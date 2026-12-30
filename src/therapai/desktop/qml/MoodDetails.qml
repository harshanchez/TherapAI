pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// The full graph, and what the face, the voice and the words each added to the guess.
Dialog {
    id: details

    readonly property var mood: therapaiController.mood

    anchors.centerIn: parent
    width: 860
    padding: 28
    modal: true
    title: "How you seem right now"
    onOpened: done.forceActiveFocus()

    background: Rectangle {
        radius: 22
        color: Theme.background
        border { width: 1; color: Theme.glassEdge }
    }
    header: null
    contentItem: RowLayout {
        objectName: "moodDetails"
        spacing: 30

        ColumnLayout {
            Layout.alignment: Qt.AlignTop
            spacing: 6
            AppText { Layout.preferredWidth: 380; horizontalAlignment: Text.AlignHCenter; quiet: true; text: "Lively" }
            MoodGraph { detailed: true; Layout.preferredWidth: 380; Layout.preferredHeight: 380 }
            AppText { Layout.preferredWidth: 380; horizontalAlignment: Text.AlignHCenter; quiet: true; text: "Quiet" }
            AppText { Layout.preferredWidth: 380; horizontalAlignment: Text.AlignHCenter; quiet: true; text: "Left is low, right is good." }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 14

            AppText { heading: true; font.pixelSize: 20; text: details.mood.phrase }
            AppText { quiet: true; text: details.mood.note }

            Repeater {
                model: 3
                RowLayout {
                    id: row
                    required property int index
                    readonly property var source: details.mood.sources[index]
                    Layout.fillWidth: true
                    spacing: 12
                    Rectangle {
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: 5
                        implicitWidth: 14; implicitHeight: 14; radius: 7
                        color: "transparent"
                        border { width: 3; color: ["#f1cfa6", "#a9d6c3", "#b9c9ea"][row.index] }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        AppText {
                            font.weight: Font.DemiBold
                            text: row.source.name + (row.source.known ? ", " + Math.round(row.source.share * 100) + "% of the guess" : "")
                        }
                        AppText { quiet: true; text: row.source.reads }
                        AppText { visible: text !== ""; quiet: true; text: row.source.detail }
                    }
                }
            }

            AppText {
                quiet: true
                text: "This is a guess from what can be seen and heard. It cannot tell how you feel. It is worked out on this PC, kept only while the app is open, and never sent. " + details.mood.moments + " moments so far."
            }
            AppButton {
                id: done
                Layout.alignment: Qt.AlignRight
                text: "Close"
                onClicked: details.close()
            }
        }
    }
}
