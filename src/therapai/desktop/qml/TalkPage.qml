import QtQuick

Item {
    id: page

    readonly property var voice: therapaiController.voice
    property real lookX: 0
    property real lookY: 0
    property alias showOutline: stage.showOutline
    signal guideRequested()
    signal moodRequested()

    CameraStage {
        id: stage
        anchors { left: parent.left; right: chat.left; top: parent.top; bottom: parent.bottom }
        anchors.rightMargin: 20
        anchors.bottomMargin: 30
        showExpression: page.voice.status === "" || page.width > 1250
        onGuideRequested: page.guideRequested()
    }

    GlassPanel {
        id: note
        objectName: "voiceNote"
        visible: page.voice.status !== ""
        overCamera: true
        casting: false
        radius: height / 2
        anchors { horizontalCenter: stage.horizontalCenter; bottom: talk.top; bottomMargin: 26 }
        width: Math.min(stage.width - 80, voiceText.implicitWidth + 40)
        height: voiceText.implicitHeight + 20
        AppText {
            id: voiceText
            objectName: "voiceStatus"
            anchors.centerIn: parent
            width: Math.min(implicitWidth, stage.width - 120)
            horizontalAlignment: Text.AlignHCenter
            lineHeight: 1
            text: page.voice.status
            onTextChanged: () => { if (text !== "" && page.visible) Accessible.announce(text) }
        }
    }

    // In front of the camera and lower than it, so it reads as the nearest thing on screen.
    TalkButton {
        id: talk
        objectName: "voiceButton"
        x: stage.x + (stage.width - width) / 2 - page.lookX * 5
        y: page.height - height - 2 - page.lookY * 3
        // Stopping the microphone must always be possible.
        enabled: voice.microphone_on || voice.in_session
                 || (!therapaiController.is_thinking && voice.state !== "understanding")
    }

    // Beside the button it changes.
    SegmentedChoice {
        objectName: "talkMode"
        anchors { right: stage.right; bottom: stage.bottom; margins: 18 }
        label: "How to talk"
        overCamera: true
        choices: ["Hold to talk", "Automatic"]
        current: page.voice.automatic ? 1 : 0
        onChosen: index => page.voice.set_automatic(index === 1)
    }

    // Beside the menu, above this page's own top edge.
    MoodPanel {
        id: moodPanel
        visible: therapaiController.mood.enabled
        anchors { left: chat.left; right: chat.right; top: parent.top; topMargin: -72 }
        onClicked: page.moodRequested()
    }

    ChatPanel {
        id: chat
        anchors { right: parent.right; top: moodPanel.visible ? moodPanel.bottom : parent.top; bottom: parent.bottom }
        anchors.topMargin: moodPanel.visible ? 14 : 0
        width: Math.max(330, Math.min(400, page.width * 0.27))
    }
}
