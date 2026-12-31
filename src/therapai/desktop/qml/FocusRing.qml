import QtQuick

// A light ring with a dark edge, so it shows on dark panels and on the bright valley.
Rectangle {
    id: ring

    required property Item control
    property bool shown: control.visualFocus ?? control.activeFocus

    anchors.fill: parent
    anchors.margins: -3
    z: 1
    visible: shown
    color: "transparent"
    radius: (parent.radius ?? Theme.radius) + 3
    border.color: Theme.ink
    border.width: 2

    Rectangle {
        anchors.fill: parent
        anchors.margins: -1
        color: "transparent"
        radius: ring.radius + 1
        border.color: Theme.background
        border.width: 1
    }
}
