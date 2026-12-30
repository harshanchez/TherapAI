import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Text that scrolls with the mouse or the keyboard.
ScrollView {
    id: area

    required property string textName
    required property string label
    required property string text

    Layout.fillWidth: true
    Layout.fillHeight: true
    contentWidth: availableWidth

    Flickable {
        id: flick

        activeFocusOnTab: true
        Accessible.role: Accessible.StaticText
        Accessible.name: area.label + ": " + area.text
        contentHeight: body.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        Keys.onPressed: event => KeyScroll.handle(flick, event)

        Text {
            id: body
            objectName: area.textName
            width: flick.width
            text: area.text
            textFormat: Text.PlainText
            color: Theme.ink
            wrapMode: Text.WordWrap
            lineHeight: 1.7
            font.pixelSize: Theme.body
        }
    }
    background: Item {
        FocusRing { control: flick; shown: flick.activeFocus; anchors.margins: -8 }
    }
}
