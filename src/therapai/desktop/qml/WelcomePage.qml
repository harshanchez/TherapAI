import QtQuick
import QtQuick.Layouts

// Shown once, before anything is sent, saved or switched on.
Item {
    GlassPanel {
        anchors.centerIn: parent
        width: Math.min(580, parent.width)
        height: welcome.implicitHeight + 80

        ColumnLayout {
            id: welcome
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 40 }
            spacing: 18

            AppText { heading: true; font.pixelSize: 34; text: "Welcome to TherapAI" }
            AppText { text: "A quiet place to talk things through with " + therapaiController.companion_name + ", an AI companion, and notice how you are doing. You can change the name in Settings." }
            AppText { text: "TherapAI is not a therapist and cannot help in an emergency. If you may be in danger, contact your local emergency number." }
            AppText { quiet: true; text: "Your history is encrypted on this PC. Messages you send are answered by Gemini, a Google service, unless you choose offline chat in Settings." }
            SettingSwitch {
                id: camera
                objectName: "welcomeCameraChoice"
                Layout.topMargin: 4
                text: "Use my camera"
                checked: therapaiController.camera_enabled
                detail: "Estimates how your expression looks. Pictures never leave this PC, but the estimate goes with your messages. You can turn it off at any time."
            }
            AppButton {
                objectName: "confirmAgeButton"
                Layout.topMargin: 8
                kind: "primary"
                text: "I am 18 or older, continue"
                onClicked: {
                    therapaiController.set_camera_enabled(camera.checked)
                    therapaiController.set_age_confirmed(true)
                }
            }
        }
    }
}
