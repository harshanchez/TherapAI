pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Explains in plain words how an expression estimate is made, and what it cannot know.
Dialog {
    id: guide

    component Step: ColumnLayout {
        property alias title: title.text
        property alias detail: detail.text
        Layout.fillWidth: true
        spacing: 2
        AppText { id: title; font.weight: Font.DemiBold }
        AppText { id: detail; quiet: true }
    }

    anchors.centerIn: parent
    width: 560
    padding: 28
    modal: true
    title: "How your expression is read"
    onOpened: done.forceActiveFocus()

    background: Rectangle {
        radius: 22
        color: Theme.background
        border.color: Theme.glassEdge
        border.width: 1
    }
    header: null
    contentItem: ColumnLayout {
        objectName: "expressionGuide"
        spacing: 13

        AppText { heading: true; font.pixelSize: 20; text: guide.title }
        AppText {
            visible: therapaiController.camera_live && therapaiController.emotion_confidence > 0
            color: Theme.accent
            text: "Right now: " + therapaiController.expression_phrase.toLowerCase()
                  + ", " + Math.round(therapaiController.emotion_confidence * 100) + "% score"
        }
        Step {
            title: "It finds your face"
            detail: "The app locates points around your eyes, brows and mouth, then straightens the picture. If it is too dark, blurred or turned away, it gives no reading."
        }
        Step {
            title: "It compares what it sees"
            detail: "A model on this PC learned from many face photos that people had labelled. It scores how closely your face matches eight expressions: neutral, happy, sad, angry, fearful, surprised, disgusted and contemptuous."
        }
        Step {
            title: "It waits for agreement"
            detail: "It looks at several pictures over a few seconds and shows an expression only when most of them agree."
        }
        Step {
            title: "It can be wrong"
            detail: "It cannot tell how you feel. People smile when they are upset, and faces differ. The score shows how well the picture matched, not how likely it is to be true. You can correct any reading."
        }
        Step {
            title: "What is shared"
            detail: "Pictures never leave this PC and are not saved. When you send a message, the latest steady estimate goes with it so the reply can take it into account. Estimates are kept encrypted on this PC until you delete your data."
        }
        AppButton {
            id: done
            Layout.alignment: Qt.AlignRight
            Layout.topMargin: 4
            text: "Close"
            onClicked: guide.close()
        }
    }
}
