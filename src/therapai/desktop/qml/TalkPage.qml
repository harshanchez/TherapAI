import QtQuick
import QtQuick.Layouts

Item {
    id: page

    required property VoiceCapture voice
    property real lookX: 0
    property real lookY: 0
    property alias showOutline: stage.showOutline
    signal guideRequested()
    signal moodRequested()

    CameraStage {
        id: stage
        anchors { left: parent.left; right: chat.left; top: parent.top; bottom: parent.bottom }
        anchors.rightMargin: 24
        anchors.bottomMargin: 34
        showExpression: therapaiController.voice_is_idle
        onGuideRequested: page.guideRequested()
    }

    GlassPanel {
        objectName: "voiceNote"
        visible: !therapaiController.voice_is_idle
        anchors { horizontalCenter: stage.horizontalCenter; bottom: talk.top; bottomMargin: 30 }
        casting: false
        radius: 16
        width: Math.min(stage.width - 80, voiceText.implicitWidth + 36)
        height: voiceText.implicitHeight + 20
        AppText {
            id: voiceText
            anchors.centerIn: parent
            width: Math.min(implicitWidth, stage.width - 116)
            horizontalAlignment: Text.AlignHCenter
            text: therapaiController.voice_status
        }
    }

    // In front of the frame and lower than it, so it reads as the nearest thing on screen.
    TalkButton {
        id: talk
        objectName: "voiceButton"
        x: stage.x + (stage.width - width) / 2 - page.lookX * 5
        y: page.height - height - 6 - page.lookY * 3
        listening: page.voice.recording
        // Stopping the microphone must always be possible.
        enabled: listening || !therapaiController.is_thinking
        onClicked: page.voice.toggle()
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
        anchors.topMargin: moodPanel.visible ? 16 : 0
        width: Math.max(330, Math.min(400, page.width * 0.27))
    }
}
