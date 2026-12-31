import QtQuick
import QtQuick.Layouts

Text {
    property bool heading: false
    property bool quiet: false

    Layout.fillWidth: true
    Accessible.role: heading ? Accessible.Heading : Accessible.StaticText
    Accessible.name: text
    textFormat: Text.PlainText
    color: quiet ? Theme.muted : Theme.ink
    font.pixelSize: quiet ? Theme.caption : Theme.body
    font.weight: heading ? Font.DemiBold : Font.Normal
    lineHeight: heading ? 1.1 : 1.35
    wrapMode: Text.WordWrap
}
