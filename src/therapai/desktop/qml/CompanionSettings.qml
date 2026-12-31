import QtQuick
import QtQuick.Layouts

SettingsCard {
    id: card

    property string problem: ""
    // Deleting all data brings the first name back.
    readonly property string known: therapaiController.companion_name
    onKnownChanged: name.text = known

    function save() {
        problem = therapaiController.set_companion_name(name.text)
        if (problem === "")
            name.text = therapaiController.companion_name
    }

    title: "Your companion"

    AppText { text: "Name" }
    RowLayout {
        Layout.fillWidth: true
        spacing: 16
        AppTextArea {
            id: name
            Layout.fillWidth: true
            Layout.maximumWidth: 340
            Layout.preferredHeight: 50
            inputName: "companionNameInput"
            label: "Your companion's name"
            placeholder: "Clara"
            enterSubmits: true
            nextInTabOrder: save
            onSubmitted: card.save()
            onTextChanged: card.problem = ""
            Component.onCompleted: text = card.known
        }
        AppButton {
            id: save
            objectName: "saveCompanionName"
            text: enabled ? "Save name" : "Saved"
            enabled: name.text !== therapaiController.companion_name
            onClicked: card.save()
        }
    }
    AppText {
        objectName: "companionNameNote"
        quiet: card.problem === ""
        text: card.problem !== "" ? card.problem
              : "Call it what you like. Leave it empty to go back to Clara. Gemini is told this name so it can answer to it."
        Accessible.role: Accessible.StaticText
        Accessible.name: text
        onTextChanged: if (card.problem !== "") Accessible.announce(text)
    }
}
