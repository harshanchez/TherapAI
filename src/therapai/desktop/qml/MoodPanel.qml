import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// The small graph at the top of the Talk screen. Pressing it shows how the guess was made.
Button {
    id: panel

    readonly property var mood: therapaiController.mood

    objectName: "moodPanel"
    padding: 14
    rightPadding: 20
    hoverEnabled: true
    Accessible.name: "Mood graph. " + mood.phrase + ". " + mood.note + " Press for details."

    background: GlassPanel {
        id: sheet
        FocusRing { control: panel; radius: sheet.radius + 3 }
    }
    contentItem: RowLayout {
        spacing: 16
        MoodGraph {
            Layout.preferredWidth: 138
            Layout.preferredHeight: 138
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            AppText { objectName: "moodPhrase"; text: panel.mood.phrase; font.pixelSize: Theme.section; font.weight: Font.DemiBold }
            AppText { objectName: "moodNote"; quiet: true; text: panel.mood.note }
            AppText { quiet: true; color: panel.hovered ? Theme.accentHover : Theme.accent; text: "A guess. See why" }
        }
    }
}
