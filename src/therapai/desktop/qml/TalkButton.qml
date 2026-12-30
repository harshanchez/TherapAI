import QtQuick
import QtQuick.Controls.Basic

// A pearl lit by the valley's sun. Ripples spread from it while it listens.
Button {
    id: talk

    property bool listening: false

    implicitWidth: 156
    implicitHeight: 156
    padding: 0
    hoverEnabled: true
    text: listening ? "Send" : "Talk"
    Accessible.name: listening ? "Stop and send voice message" : "Talk with your voice"

    contentItem: Item {
        Column {
            anchors.centerIn: parent
            anchors.verticalCenterOffset: pearl.y
            spacing: 4
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: talk.listening ? "\uE724" : "\uE720"
                font.family: "Segoe MDL2 Assets"
                font.pixelSize: 34
                color: Theme.inkOnPearl
                Accessible.ignored: true
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: talk.text
                font.pixelSize: 20
                font.weight: Font.DemiBold
                color: Theme.inkOnPearl
            }
        }
    }

    background: Item {
        Image {
            Accessible.ignored: true
            anchors.fill: parent
            anchors.margins: -38
            anchors.topMargin: talk.hovered ? -6 : -14
            anchors.bottomMargin: talk.hovered ? -72 : -60
            source: "world/shadow.png"
        }

        Repeater {
            model: 3

            Rectangle {
                id: ripple

                required property int index
                readonly property bool spreading: talk.listening && talk.visible && !Theme.reduceMotion

                anchors.centerIn: parent
                width: parent.width
                height: width
                radius: width / 2
                color: "transparent"
                border.width: 2
                border.color: Theme.frameLight
                // Without motion, still rings show that the microphone is on.
                visible: talk.listening
                opacity: 0.75 - index * 0.22
                scale: 1.1 + index * 0.12

                SequentialAnimation {
                    running: ripple.spreading
                    loops: Animation.Infinite
                    PauseAnimation { duration: ripple.index * 700 }
                    ParallelAnimation {
                        ScaleAnimator { target: ripple; from: 1; to: 1.55; duration: 2100; easing.type: Easing.OutCubic }
                        OpacityAnimator { target: ripple; from: 0.8; to: 0; duration: 2100; easing.type: Easing.OutCubic }
                    }
                    PauseAnimation { duration: (2 - ripple.index) * 700 }
                }
            }
        }

        Image {
            id: pearl
            Accessible.ignored: true
            width: parent.width
            height: parent.height
            y: talk.down ? 3 : (talk.hovered ? -4 : 0)
            scale: talk.down ? 0.97 : 1
            opacity: talk.enabled ? 1 : 0.7
            source: "world/pearl.webp"
            sourceSize.width: 480
            smooth: true
            mipmap: true
            Behavior on y {
                enabled: !Theme.reduceMotion
                NumberAnimation { duration: 180; easing.type: Easing.OutCubic }
            }
            Behavior on scale {
                enabled: !Theme.reduceMotion
                NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
            }
        }
        FocusRing { control: talk; anchors.margins: -6; radius: width / 2; border.width: 3 }
    }
}
