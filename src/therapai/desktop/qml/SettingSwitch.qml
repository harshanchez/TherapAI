import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// A labelled on/off choice. The whole row is the switch, so it is easy to hit.
Switch {
    id: control

    property string detail

    Layout.fillWidth: true
    Accessible.name: text
    Accessible.description: detail
    padding: 0
    font.pixelSize: Theme.body

    indicator: Rectangle {
        x: control.width - width
        y: 2
        width: 46
        height: 27
        radius: 13.5
        color: control.checked ? Theme.accent : Theme.field
        border.width: 1
        border.color: control.checked ? Theme.accent : Theme.controlStroke

        Rectangle {
            x: control.checked ? parent.width - width - 4 : 4
            Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            anchors.verticalCenter: parent.verticalCenter
            width: 19
            height: 19
            radius: 9.5
            color: control.checked ? Theme.inkOnAccent : Theme.muted
        }
        FocusRing { control: control }
    }
    contentItem: Column {
        rightPadding: 62
        spacing: 3

        Text {
            width: control.width - 62
            text: control.text
            color: Theme.ink
            font: control.font
            wrapMode: Text.WordWrap
        }
        Text {
            visible: text !== ""
            width: control.width - 62
            text: control.detail
            color: Theme.muted
            font.pixelSize: Theme.caption
            lineHeight: 1.3
            wrapMode: Text.WordWrap
        }
    }
}
