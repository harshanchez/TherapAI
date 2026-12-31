import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: page

    property bool reduceMotion: false
    property bool showOutline: false
    signal reduceMotionChosen(bool on)
    signal showOutlineChosen(bool on)
    signal deleteRequested()
    signal guideRequested()
    signal memoryRequested()

    GlassPanel {
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; bottom: parent.bottom }
        width: Math.min(840, parent.width)

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 28
            anchors.leftMargin: 24
            anchors.rightMargin: 16
            anchors.bottomMargin: 18
            spacing: 16

            AppText { heading: true; Layout.leftMargin: 8; font.pixelSize: Theme.title; text: "Settings" }

            ScrollView {
                id: scroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth

                ColumnLayout {
                    x: 4 // Room for the focus ring, which the scrolling area would cut off.
                    width: scroll.availableWidth - 18
                    spacing: 14

                    CompanionSettings {}

                    VoiceSettings {}

                    SettingsCard {
                        title: "Chat"
                        AppText { text: therapaiController.provider_label }
                        AppText {
                            quiet: true
                            text: "Gemini receives your messages, recent history, fitting memories and one estimate of your visible expression each time you send. It never receives camera pictures or voice recordings. If you add a Groq key, Groq receives the same when Gemini cannot answer. Offline chat sends nothing."
                        }
                        RowLayout {
                            spacing: 12
                            AppButton { text: "Use Gemini"; onClicked: therapaiController.reload_chat_secrets() }
                            AppButton { text: "Use offline chat"; onClicked: therapaiController.use_local_mode() }
                            AppButton {
                                text: therapaiController.connection_test_running ? "Testing…" : "Test connection"
                                enabled: !therapaiController.connection_test_running
                                onClicked: therapaiController.test_chat_connection()
                            }
                        }
                        AppText { quiet: true; text: "Your keys are read from this file. Press Use Gemini after changing it." }
                        TextEdit {
                            Layout.fillWidth: true
                            Accessible.name: "Key file location"
                            text: therapaiController.secrets_file_location
                            color: Theme.ink
                            selectionColor: Theme.accent
                            selectedTextColor: Theme.inkOnAccent
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextEdit.WrapAnywhere
                            font.pixelSize: Theme.caption
                        }
                    }

                    SettingsCard {
                        title: "Memory"
                        SettingSwitch {
                            objectName: "memoryToggle"
                            text: "Remember our chats"
                            detail: "Every few messages, and when you start a new chat, Gemini turns what you said into short notes. When you send a message, this PC looks for notes and past words that fit, and sends a few of them along. Nothing said in offline chat is used."
                            checked: therapaiController.memory.enabled
                            onToggled: therapaiController.set_memory_enabled(checked)
                        }
                        AppButton {
                            objectName: "seeMemory"
                            text: "See what it remembers"
                            onClicked: page.memoryRequested()
                        }
                    }

                    SettingsCard {
                        title: "Camera"
                        SettingSwitch {
                            text: "Use the camera"
                            detail: "Pictures are read on this PC and never saved or sent."
                            checked: therapaiController.camera_enabled
                            onToggled: therapaiController.set_camera_enabled(checked)
                        }
                        AppButton {
                            objectName: "settingsGuideLink"
                            kind: "link"
                            text: "How your expression is read"
                            onClicked: page.guideRequested()
                        }
                        SettingSwitch {
                            text: "Show the face outline"
                            detail: "Draws the points used for the expression estimate over the picture."
                            checked: page.showOutline
                            onToggled: page.showOutlineChosen(checked)
                        }
                        SettingSwitch {
                            text: "Learn from my corrections"
                            detail: "After three corrections of the same expression, future estimates adjust to you. This stays on this PC.\n" + therapaiController.personal_calibration_summary
                            checked: therapaiController.personal_calibration_enabled
                            onToggled: therapaiController.set_personal_calibration_enabled(checked)
                        }
                    }

                    SettingsCard {
                        title: "Mood graph"
                        SettingSwitch {
                            objectName: "moodToggle"
                            text: "Guess my mood"
                            detail: "Combines your expression, tone of voice and words on this PC. Nothing from the graph is saved or sent."
                            checked: therapaiController.mood.enabled
                            onToggled: therapaiController.set_mood_enabled(checked)
                        }
                    }

                    SettingsCard {
                        title: "Movement"
                        SettingSwitch {
                            objectName: "reduceMotionToggle"
                            text: "Reduce motion"
                            detail: "Keeps the valley and the talk button still."
                            checked: page.reduceMotion
                            onToggled: page.reduceMotionChosen(checked)
                        }
                    }

                    SettingsCard {
                        title: "Your data"
                        AppText { quiet: true; text: "Check-ins, conversations, memories and expression estimates are encrypted on this PC." }
                        AppButton {
                            objectName: "deleteDataButton"
                            kind: "danger"
                            text: "Delete all my data"
                            onClicked: page.deleteRequested()
                        }
                    }
                }
            }
            StatusLine { visible: text !== ""; Layout.leftMargin: 8 }
        }
    }
}
