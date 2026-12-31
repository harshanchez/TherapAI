import QtQuick

// A sheet of frosted glass floating in front of the valley.
Item {
    id: panel

    property bool casting: true
    property real radius: 26
    // The blurred valley would look wrong on top of the camera picture.
    property bool overCamera: false

    BorderImage {
        visible: panel.casting
        anchors.fill: parent
        anchors.margins: -64
        anchors.topMargin: -46
        anchors.bottomMargin: -82
        source: "world/shadow.png"
        border { left: 118; right: 118; top: 118; bottom: 118 }
    }
    Loader {
        anchors.fill: parent
        sourceComponent: panel.overCamera || Theme.plainGraphics ? plain : frosted
    }
    Component {
        id: plain
        Rectangle {
            radius: panel.radius
            color: Theme.glassOverCamera
            border { width: 1; color: Theme.glassEdge }
        }
    }
    Component {
        id: frosted
        ShaderEffect {
            readonly property real dots: Screen.devicePixelRatio
            property size size: Qt.size(width, height)
            property size windowSize: Qt.size(Window.width * dots, Window.height * dots)
            property real radius: panel.radius
            property real tintAmount: 0.54
            property color tint: Theme.glass
            property Image frost: Image { source: "world/frost.webp"; visible: false }
            blending: true
            fragmentShader: "shaders/glass.frag.qsb"
        }
    }
}
