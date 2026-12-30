import QtQuick
import QtQuick.Layouts

Item {
    id: page

    GlassPanel {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(800, parent.width)
        height: Math.min(parent.height, form.implicitHeight + 64)

        ColumnLayout {
            id: form
            anchors.fill: parent
            anchors.margins: 32
            spacing: 20

            AppText { heading: true; font.pixelSize: Theme.title; text: "How are you right now?" }
            ChoiceRow { id: mood; Layout.fillWidth: true; label: "Mood"; choices: therapaiController.check_in_choices.mood }
            ChoiceRow { id: energy; Layout.fillWidth: true; label: "Energy"; choices: therapaiController.check_in_choices.energy }
            ChoiceRow { id: stress; Layout.fillWidth: true; label: "Stress"; choices: therapaiController.check_in_choices.stress }
            AppTextArea {
                id: note
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredHeight: 96
                Layout.minimumHeight: 60
                inputName: "checkInNote"
                label: "Note, optional"
                placeholder: "Add a note, if you like"
                nextInTabOrder: save
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 18
                StatusLine {}
                AppButton {
                    id: save
                    kind: "primary"
                    text: "Save check-in"
                    onClicked: {
                        if (!therapaiController.save_check_in(mood.value, energy.value, stress.value, note.text))
                            return
                        mood.value = energy.value = stress.value = 0
                        note.text = ""
                    }
                }
            }
        }
    }
}
