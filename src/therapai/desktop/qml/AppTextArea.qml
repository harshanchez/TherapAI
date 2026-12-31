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
    property bool framed: true
    readonly property alias inputFocused: input.activeFocus
    signal submitted()

    function focusInput() { input.forceActiveFocus(); input.cursorPosition = input.length }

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
        leftPadding: 18
        rightPadding: 14
        topPadding: 14
        bottomPadding: 13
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
        visible: area.framed
        radius: Theme.radius
        color: Theme.well
        border.color: input.activeFocus ? Theme.accent : Theme.controlStroke
        border.width: input.activeFocus ? 2 : 1
    }
}
