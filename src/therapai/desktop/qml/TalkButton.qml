import QtQuick
import QtQuick.Controls.Basic

// The living orb. It swells with your voice while it listens, and with its own while it speaks.
Button {
    id: talk

    readonly property var voice: therapaiController.voice
    readonly property string phase: voice.state
    readonly property bool active: phase !== "idle"
    readonly property bool working: phase === "understanding" || phase === "waiting" || phase === "preparing"
    // Still when nothing is happening, and always still for people who prefer that.
    readonly property bool moving: active && visible && !Theme.reduceMotion

    function face() {
        if (phase === "speaking")
            return voice.automatic ? ["Interrupt", "wave"] : ["Speaking", "wave"]
        if (phase === "preparing")
            return ["One moment", "dots"]
        if (working)
            return ["Thinking", "dots"]
        if (voice.microphone_on)
            return voice.automatic ? ["End", "stop"] : ["Send", "send"]
        return voice.automatic ? ["Start", "mic"] : ["Talk", "mic"]
    }

    implicitWidth: 168
    implicitHeight: 168
    padding: 0
    hoverEnabled: true
    text: face()[0]
    Accessible.name: voice.microphone_on ? (voice.automatic ? "End the conversation" : "Send voice message")
                     : phase === "speaking" ? "Interrupt and talk"
                     : voice.automatic ? "Start a hands-free conversation" : "Hold to talk"
    // A screen reader's press has no length, so it starts and the next one sends.
    Accessible.onPressAction: { voice.press(); voice.release() }

    onPressed: voice.press()
    onReleased: voice.release()
    onCanceled: voice.release()
    // A held key repeats, which must not count as letting go.
    Keys.onPressed: event => event.accepted = event.isAutoRepeat
    Keys.onReleased: event => event.accepted = event.isAutoRepeat

    contentItem: Item {
        Column {
            anchors.centerIn: parent
            anchors.verticalCenterOffset: orb.y
            spacing: 5
            Icon {
                anchors.horizontalCenter: parent.horizontalCenter
                name: talk.face()[1]
                size: 34
                color: Theme.inkOnPearl
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: talk.text
                font.pixelSize: talk.text.length > 8 ? 16 : 19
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

        // Without motion, or without a graphics card, a still ring shows that the microphone is on.
        Rectangle {
            objectName: "listeningRing"
            anchors.centerIn: parent
            anchors.verticalCenterOffset: orb.y
            visible: talk.voice.microphone_on && (Theme.reduceMotion || Theme.plainGraphics)
            width: parent.width + 18
            height: width
            radius: width / 2
            color: "transparent"
            border { width: 3; color: Theme.frameLight }
        }

        Item {
            id: orb

            property real level: 0
            property real energy: talk.active ? 1 : (talk.hovered ? 0.45 : 0)
            // Cool while it listens, warm while it speaks.
            property real warmth: talk.phase === "speaking" ? 1 : (talk.voice.microphone_on ? 0.05 : 0.55)
            property real time: 3.2

            width: parent.width
            height: parent.height
            y: talk.down ? 2 : (talk.hovered ? -3 : 0)
            scale: talk.down ? 0.965 : 1
            opacity: talk.enabled ? 1 : 0.75

            Behavior on y { enabled: !Theme.reduceMotion; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
            Behavior on scale { enabled: !Theme.reduceMotion; NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            Behavior on energy { enabled: !Theme.reduceMotion; NumberAnimation { duration: 450; easing.type: Easing.OutCubic } }
            Behavior on warmth { enabled: !Theme.reduceMotion; NumberAnimation { duration: 700; easing.type: Easing.InOutQuad } }

            FrameAnimation {
                objectName: "orbMotion"
                running: talk.moving || (orb.level > 0.01 && !Theme.reduceMotion)
                onTriggered: {
                    const step = Math.min(frameTime, 0.05)
                    const wanted = talk.moving ? talk.voice.level : 0
                    orb.level += (wanted - orb.level) * Math.min(1, step * (wanted > orb.level ? 16 : 6))
                    orb.time += step * (talk.working ? 1.5 : 0.8 + 1.4 * orb.level)
                }
            }

            Image {
                visible: Theme.plainGraphics
                anchors.fill: parent
                source: "world/pearl.webp"
                sourceSize.width: 480
                smooth: true
                mipmap: true
                Accessible.ignored: true
            }
            Loader {
                active: !Theme.plainGraphics
                anchors.centerIn: parent
                width: parent.width / 0.60
                height: width
                sourceComponent: ShaderEffect {
                    property real time: orb.time
                    property real level: orb.level
                    property real warmth: orb.warmth
                    property real energy: orb.energy
                    property real pixels: width * Screen.devicePixelRatio
                    fragmentShader: "shaders/orb.frag.qsb"
                }
            }
        }
        FocusRing { control: talk; anchors.margins: -8; radius: width / 2; border.width: 3 }
    }
}
