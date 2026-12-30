import QtQuick

// A dark sheet floating in front of the valley.
Item {
    id: panel

    property bool casting: true
    property real radius: 22

    BorderImage {
        visible: panel.casting
        anchors.fill: parent
        anchors.margins: -64
        anchors.topMargin: -46
        anchors.bottomMargin: -82
        source: "world/shadow.png"
        border { left: 118; right: 118; top: 118; bottom: 118 }
    }
    Rectangle {
        anchors.fill: parent
        radius: panel.radius
        border.width: 1
        border.color: Theme.glassEdge
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.glassTop }
            GradientStop { position: 1; color: Theme.glassBottom }
        }
    }
}
