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
    spacing: 20
    boundsBehavior: Flickable.StopAtBounds
    model: therapaiController.conversation_model
    Keys.onPressed: event => { KeyScroll.handle(list, event); followNewest = atYEnd }
    // Decide when it runs, not when it is asked for: a scroll may have happened in between.
    function follow() { if (followNewest) positionViewAtEnd() }
    onCountChanged: { followNewest = true; Qt.callLater(follow) }
    onHeightChanged: Qt.callLater(follow)
    onMovementEnded: followNewest = atYEnd
    onContentHeightChanged: Qt.callLater(follow)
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
        height: body.implicitHeight + (own ? 18 : 0)
        Accessible.role: Accessible.StaticText
        Accessible.name: (own ? "You: " : therapaiController.companion_name + ": ") + messageContent

        Rectangle {
            visible: message.own
            anchors.right: parent.right
            anchors.rightMargin: 10
            width: body.contentWidth + 30
            height: parent.height
            radius: 20
            bottomRightRadius: 6
            gradient: Gradient {
                GradientStop { position: 0; color: Qt.lighter(Theme.ownMessage, 1.16) }
                GradientStop { position: 1; color: Theme.ownMessage }
            }
        }
        Text {
            id: body
            x: message.own ? parent.width - contentWidth - 25 : 2
            y: message.own ? 11 : 0
            width: message.own ? parent.width * 0.78 : parent.width - 16
            text: message.messageContent
            textFormat: Text.PlainText
            color: Theme.ink
            wrapMode: Text.Wrap
            font.pixelSize: Theme.body
            lineHeight: 1.4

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
        font.pixelSize: Theme.section
        text: "Talk or type whenever you're ready."
    }

    Rectangle {
        parent: list.parent
        anchors.fill: list
        anchors.margins: -6
        visible: list.activeFocus
        color: "transparent"
        radius: 16
        border.color: Theme.ink
        border.width: 2
    }
}
