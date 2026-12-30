import QtQuick
import QtQuick.Controls.Basic

// A growing text box. Tab moves on to the next control instead of typing a tab.
ScrollView {
    id: area

    property alias text: input.text
    property alias placeholder: input.placeholderText
    property alias inputName: input.objectName
    property string label
    property Item nextInTabOrder: null
    property bool enterSubmits: false
    signal submitted()

    contentWidth: availableWidth

    TextArea {
        id: input

        Accessible.name: area.label
        wrapMode: TextArea.Wrap
        color: Theme.ink
        placeholderTextColor: Theme.muted
        selectionColor: Theme.accent
        selectedTextColor: Theme.inkOnAccent
        font.pixelSize: Theme.body
        leftPadding: 14
        rightPadding: 14
        topPadding: 11
        bottomPadding: 11
        background: null
        KeyNavigation.priority: KeyNavigation.BeforeItem
        KeyNavigation.tab: area.nextInTabOrder
        Keys.onPressed: event => {
            const enter = event.key === Qt.Key_Return || event.key === Qt.Key_Enter
            if (!area.enterSubmits || !enter || event.modifiers & Qt.ShiftModifier)
                return
            event.accepted = true
            area.submitted()
        }
    }

    background: Rectangle {
        radius: Theme.radius
        color: Theme.field
        border.color: input.activeFocus ? Theme.accent : Theme.controlStroke
        border.width: input.activeFocus ? 2 : 1
    }
}
