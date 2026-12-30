import QtQuick

// The one place each screen says what just happened.
AppText {
    id: line

    objectName: "statusText"
    quiet: true
    text: therapaiController.status
    onTextChanged: () => {
        if (line.visible && !therapaiController.is_thinking)
            line.Accessible.announce(line.text)
    }
}
