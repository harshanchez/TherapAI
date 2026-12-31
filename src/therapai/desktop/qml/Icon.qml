import QtQuick

// One set of line icons. They live in a small font, so they are as sharp as the text beside them.
// scripts/build_icons.py draws them.
Text {
    required property string name
    property real size: 20

    readonly property var letters: ({
        "talk": "a", "check": "b", "history": "c", "settings": "d", "mic": "e",
        "send": "f", "stop": "g", "wave": "h", "dots": "i", "chevron": "j"
    })

    width: size
    height: size
    Accessible.ignored: true
    text: letters[name]
    color: Theme.ink
    font.family: "TherapAI Icons"
    font.pixelSize: size
}
