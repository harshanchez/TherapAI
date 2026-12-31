import QtQuick
import QtQuick.Controls.Basic

Button {
    id: button

    // "primary" for the one main action, "quiet" for the rest, "link" inside text, "danger" to delete.
    property string kind: "quiet"
    readonly property bool plain: kind === "link"

    hoverEnabled: true
    leftPadding: plain ? 0 : 20
    rightPadding: plain ? 0 : 20
    topPadding: plain ? 5 : 11
    bottomPadding: plain ? 5 : 11
    font.pixelSize: plain ? Theme.caption : Theme.body
    font.weight: kind === "primary" ? Font.DemiBold : Font.Medium
    scale: down && !plain ? 0.97 : 1
    Behavior on scale {
        enabled: !Theme.reduceMotion
        NumberAnimation { duration: 110; easing.type: Easing.OutCubic }
    }

    contentItem: Text {
        text: button.text
        font: button.font
        color: !button.enabled ? Theme.muted
               : button.kind === "primary" ? Theme.inkOnAccent
               : button.kind === "danger" ? Theme.danger
               : button.plain ? (button.hovered ? Theme.accentHover : Theme.accent)
               : Theme.ink
        horizontalAlignment: button.plain ? Text.AlignLeft : Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
        radius: button.plain ? 6 : height / 2
        color: button.plain ? "transparent"
               : !button.enabled ? Theme.raised
               : button.kind === "primary" ? (button.hovered ? Theme.accentHover : Theme.accent)
               : (button.hovered || button.down ? Theme.cardHover : Theme.card)
        border.width: button.plain || button.kind === "primary" ? 0 : 1
        border.color: button.kind === "danger" ? Theme.danger : Theme.controlStroke
        Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 130 } }

        FocusRing { control: button }
    }
}
