import QtQuick
import QtQuick.Controls.Basic

GlassPanel {
    id: bar

    required property int currentPage
    signal pageChosen(int page)

    implicitWidth: row.implicitWidth + 12
    implicitHeight: 52
    radius: 26
    casting: false

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 4

        Text {
            anchors.verticalCenter: parent.verticalCenter
            leftPadding: 16
            rightPadding: 18
            text: "TherapAI"
            color: Theme.ink
            font.pixelSize: 17
            font.weight: Font.DemiBold
        }
        Repeater {
            model: ["Talk", "Check in", "History", "Settings"]

            Button {
                id: nav

                required property int index
                required property string modelData

                text: modelData
                checkable: true
                autoExclusive: true // Choosing the open page again must not clear its highlight.
                checked: bar.currentPage === index
                hoverEnabled: true
                implicitHeight: 40
                leftPadding: 16
                rightPadding: 16
                onClicked: bar.pageChosen(index)
                contentItem: Text {
                    text: nav.text
                    color: nav.checked ? Theme.inkOnAccent : Theme.ink
                    font.pixelSize: Theme.body
                    font.weight: nav.checked ? Font.DemiBold : Font.Normal
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 20
                    color: nav.checked ? Theme.accent : (nav.hovered ? Theme.raised : "transparent")
                    FocusRing { control: nav; radius: 23 }
                }
            }
        }
    }
}
