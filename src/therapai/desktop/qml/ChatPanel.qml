import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

GlassPanel {
    id: chat

    function send() {
        if (therapaiController.is_thinking)
            return
        // Clear first: an instant failure hands the text back before send_message returns.
        const text = input.text
        input.text = ""
        if (!therapaiController.send_message(text))
            input.text = text
    }

    Connections {
        target: therapaiController
        function onMessage_returned(text) {
            input.text = input.text === "" ? text : input.text + " " + text
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 18
        anchors.bottomMargin: 14
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 2
            spacing: 8
            AppText {
                objectName: "companionName"
                heading: true
                Layout.fillWidth: false
                Layout.alignment: Qt.AlignBaseline
                Layout.maximumWidth: chat.width * 0.45
                font.pixelSize: Theme.section
                wrapMode: Text.NoWrap
                elide: Text.ElideRight
                text: therapaiController.companion_name
            }
            AppText { Layout.alignment: Qt.AlignBaseline; quiet: true; text: "AI companion" }
            AppButton {
                Layout.alignment: Qt.AlignBaseline
                kind: "link"
                text: "New chat"
                Accessible.name: "Start a new chat"
                visible: messages.count > 0
                enabled: !therapaiController.is_thinking
                onClicked: therapaiController.new_chat()
            }
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            MessageList { id: messages; anchors.fill: parent }
        }
        // The box and its button share one rounded field.
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(52, Math.min(136, input.implicitHeight + 4))
            radius: 26
            color: Theme.well
            border.color: input.inputFocused ? Theme.accent : Theme.controlStroke
            border.width: input.inputFocused ? 2 : 1

            AppTextArea {
                id: input
                anchors { fill: parent; margins: 2; rightMargin: 52 }
                framed: false
                inputName: "chatInput"
                label: "Message"
                placeholder: "Write a message"
                enterSubmits: true
                nextInTabOrder: sendButton
                onSubmitted: chat.send()
            }
            Button {
                id: sendButton
                anchors { right: parent.right; bottom: parent.bottom; margins: 6 }
                width: 40
                height: 40
                padding: 0
                hoverEnabled: true
                text: "Send"
                enabled: !therapaiController.is_thinking
                onClicked: chat.send()
                contentItem: Item {
                    Icon {
                        anchors.centerIn: parent
                        name: "send"
                        color: sendButton.enabled ? Theme.inkOnAccent : Theme.muted
                    }
                }
                background: Rectangle {
                    radius: height / 2
                    color: !sendButton.enabled ? Theme.raised : sendButton.hovered ? Theme.accentHover : Theme.accent
                    FocusRing { control: sendButton }
                }
            }
        }
        StatusLine { Layout.leftMargin: 8; font.pixelSize: 12; visible: text !== "" }
    }
}
