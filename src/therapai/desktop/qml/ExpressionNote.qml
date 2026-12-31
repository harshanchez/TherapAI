pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts

// What the camera thinks an expression looks like, always worded as an estimate.
GlassPanel {
    id: note

    property bool correcting: false
    signal guideRequested()

    casting: false
    overCamera: true
    radius: 20
    implicitHeight: content.implicitHeight + 30

    ColumnLayout {
        id: content
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
        spacing: 4

        AppText {
            text: therapaiController.expression_phrase
            font.pixelSize: Theme.section
            font.weight: Font.DemiBold
        }
        AppText {
            quiet: true
            text: therapaiController.emotion_confidence > 0
                  ? "An estimate of your visible expression, not your feelings."
                  : therapaiController.emotion_status
        }
        AppText {
            visible: text !== ""
            quiet: true
            color: Theme.accent
            text: therapaiController.emotion_feedback_status
        }
        Flow {
            Layout.fillWidth: true
            spacing: 18
            AppButton {
                visible: therapaiController.emotion_can_correct && !note.correcting
                kind: "link"
                text: "Correct this"
                onClicked: note.correcting = true
            }
            AppButton {
                objectName: "noteGuideLink"
                kind: "link"
                text: "How this works"
                onClicked: note.guideRequested()
            }
        }
        ColumnLayout {
            visible: therapaiController.emotion_can_correct && note.correcting
            spacing: 8

            AppComboBox {
                id: picker
                Layout.fillWidth: true
                Accessible.name: "What your expression looked like"
                model: therapaiController.expression_correction_labels
                onVisibleChanged: {
                    if (visible) {
                        const match = find(therapaiController.emotion_label, Qt.MatchFixedString)
                        currentIndex = match >= 0 ? match : 5
                    }
                }
            }
            RowLayout {
                spacing: 16
                AppButton {
                    kind: "link"
                    text: "Save"
                    onClicked: { therapaiController.correct_expression(picker.currentText); note.correcting = false }
                }
                AppButton {
                    kind: "link"
                    text: "Ignore this reading"
                    onClicked: { therapaiController.dismiss_expression(); note.correcting = false }
                }
            }
        }
    }
}
