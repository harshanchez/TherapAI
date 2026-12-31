import QtQuick

GlassPanel {
    id: bar

    required property int currentPage
    signal pageChosen(int page)

    implicitWidth: row.implicitWidth + 12
    implicitHeight: 54
    radius: 27
    casting: false

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 12

        Row {
            anchors.verticalCenter: parent.verticalCenter
            leftPadding: 12
            spacing: 9
            Image {
                anchors.verticalCenter: parent.verticalCenter
                width: 22; height: 22
                source: "world/pearl.webp"
                sourceSize.width: 66
                Accessible.ignored: true
            }
            Text {
                text: "TherapAI"
                color: Theme.ink
                font.pixelSize: 18
                font.weight: Font.DemiBold
            }
        }
        SegmentedChoice {
            label: "Page"
            filled: false
            cellHeight: 42
            choices: ["Talk", "Check in", "History", "Settings"]
            icons: ["talk", "check", "history", "settings"]
            current: bar.currentPage
            onChosen: index => bar.pageChosen(index)
        }
    }
}
