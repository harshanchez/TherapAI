import QtQuick
import QtQuick.Controls.Basic

// Every window that opens over the app: the same glass, dimmed surroundings and gentle entrance.
Dialog {
    id: sheet

    anchors.centerIn: parent
    padding: 30
    modal: true
    header: null

    background: Rectangle {
        radius: 28
        color: "#f7142127"
        border { width: 1; color: Theme.glassEdge }
    }
    Overlay.modal: Rectangle { color: "#99060c0f" }
    enter: Transition {
        enabled: !Theme.reduceMotion
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 220; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        enabled: !Theme.reduceMotion
        NumberAnimation { property: "opacity"; to: 0; duration: 120 }
    }
}
