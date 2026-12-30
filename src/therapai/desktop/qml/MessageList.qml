pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic

ListView {
    id: list

    property bool awaitingReply: false
    // Stay at the newest message unless the person scrolled up to read.
    property bool followNewest: true

    objectName: "messagesView"
    activeFocusOnTab: true
    Accessible.role: Accessible.List
    Accessible.name: "Conversation"
    clip: true
    spacing: 18
    boundsBehavior: Flickable.StopAtBounds
    model: therapaiController.conversation_model
    Keys.onPressed: event => { KeyScroll.handle(list, event); followNewest = atYEnd }
    onCountChanged: { followNewest = true; Qt.callLater(positionViewAtEnd) }
    onHeightChanged: if (followNewest) Qt.callLater(positionViewAtEnd)
    onMovementEnded: followNewest = atYEnd
    onContentHeightChanged: if (followNewest) Qt.callLater(positionViewAtEnd)
    ScrollBar.vertical: ScrollBar {
        policy: ScrollBar.AsNeeded
        onPressedChanged: if (!pressed) list.followNewest = list.atYEnd
    }

    Connections {
        target: therapaiController
        function onState_changed() {
            const finished = list.awaitingReply && !therapaiController.is_thinking
            list.awaitingReply = therapaiController.is_thinking
            const last = finished ? list.itemAtIndex(list.count - 1) : null
            if (last && !last.own)
                last.Accessible.announce(last.Accessible.name)
        }
    }

    delegate: Item {
        id: message

        required property int index
        required property string messageRole
        required property string messageContent
        readonly property bool own: messageRole === "user"
        readonly property bool waiting: !own && therapaiController.is_thinking
                                        && index === list.count - 1 && messageContent.startsWith("Thinking")

        width: ListView.view.width
        height: body.implicitHeight + (own ? 22 : 0)
        Accessible.role: Accessible.StaticText
        Accessible.name: (own ? "You: " : "TherapAI: ") + messageContent

        Rectangle {
            visible: message.own
            anchors.right: parent.right
            anchors.rightMargin: 12
            width: body.contentWidth + 28
            height: parent.height
            radius: 16
            color: Theme.ownMessage
        }
        Text {
            id: body
            x: message.own ? parent.width - contentWidth - 26 : 0
            y: message.own ? 11 : 0
            width: message.own ? parent.width * 0.78 : parent.width - 16
            text: message.messageContent
            textFormat: Text.PlainText
            color: Theme.ink
            wrapMode: Text.Wrap
            font.pixelSize: Theme.body
            lineHeight: 1.35

            SequentialAnimation {
                running: message.waiting && list.visible && !Theme.reduceMotion
                loops: Animation.Infinite
                // The row is reused for the reply, so restore full opacity.
                onStopped: body.opacity = 1
                NumberAnimation { target: body; property: "opacity"; to: 0.35; duration: 700 }
                NumberAnimation { target: body; property: "opacity"; to: 1; duration: 700 }
            }
        }
    }

    AppText {
        anchors.centerIn: parent
        width: parent.width - 40
        visible: list.count === 0
        horizontalAlignment: Text.AlignHCenter
        color: Theme.muted
        text: "What feels most important right now?"
    }

    Rectangle {
        parent: list.parent
        anchors.fill: list
        anchors.margins: -6
        visible: list.activeFocus
        color: "transparent"
        radius: 12
        border.color: Theme.ink
        border.width: 2
    }
}
