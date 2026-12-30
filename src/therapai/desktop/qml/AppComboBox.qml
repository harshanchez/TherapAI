import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: combo

    implicitHeight: 38
    font.pixelSize: Theme.caption
    contentItem: Text {
        leftPadding: 12
        rightPadding: 26
        text: combo.displayText
        color: Theme.ink
        font: combo.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: Theme.radius
        color: Theme.field
        border.color: combo.activeFocus ? Theme.accent : Theme.controlStroke
        border.width: combo.activeFocus ? 2 : 1
    }
}
