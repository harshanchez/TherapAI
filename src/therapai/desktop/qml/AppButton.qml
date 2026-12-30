import QtQuick
import QtQuick.Controls.Basic

Button {
    id: button

    // "primary" for the one main action, "quiet" for the rest, "link" inside text, "danger" to delete.
    property string kind: "quiet"
    readonly property bool plain: kind === "link"

    hoverEnabled: true
    leftPadding: plain ? 0 : 16
    rightPadding: plain ? 0 : 16
    topPadding: plain ? 5 : 10
    bottomPadding: plain ? 5 : 10
    font.pixelSize: plain ? Theme.caption : Theme.body
    font.weight: kind === "primary" ? Font.DemiBold : Font.Medium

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
        radius: Theme.radius
        color: button.plain ? "transparent"
               : !button.enabled ? Theme.raised
               : button.kind === "primary" ? (button.hovered ? Theme.accentHover : Theme.accent)
               : (button.hovered || button.down ? Theme.raised : "transparent")
        border.width: button.plain || button.kind === "primary" ? 0 : 1
        border.color: button.kind === "danger" ? Theme.danger : Theme.controlStroke

        FocusRing { control: button }
    }
}
