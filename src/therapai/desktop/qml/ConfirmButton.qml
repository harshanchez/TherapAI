import QtQuick

// Deletes on the second press. The first one asks, and moving on takes the question back.
AppButton {
    id: button

    required property string question
    property string about
    property bool asking: false
    property string usualText
    signal confirmed()

    kind: "danger"
    Component.onCompleted: { usualText = text; text = Qt.binding(() => asking ? question : usualText) }
    Accessible.name: about === "" ? text : text + ": " + about
    onClicked: {
        if (asking)
            confirmed()
        else
            asking = true
    }
    onActiveFocusChanged: if (!activeFocus) asking = false
    onVisibleChanged: asking = false
}
