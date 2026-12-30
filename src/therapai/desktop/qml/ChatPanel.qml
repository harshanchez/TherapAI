import QtQuick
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
        anchors.margins: 20
        spacing: 14

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            MessageList { anchors.fill: parent }
        }
        AppTextArea {
            id: input
            Layout.fillWidth: true
            Layout.minimumHeight: 48
            Layout.maximumHeight: 132
            inputName: "chatInput"
            label: "Message"
            placeholder: "Write a message"
            enterSubmits: true
            nextInTabOrder: sendButton
            onSubmitted: chat.send()
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 14
            StatusLine {}
            AppButton {
                id: sendButton
                kind: "primary"
                text: "Send"
                enabled: !therapaiController.is_thinking
                onClicked: chat.send()
            }
        }
    }
}
