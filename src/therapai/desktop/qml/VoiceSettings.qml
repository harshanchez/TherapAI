import QtQuick
import QtQuick.Layouts

SettingsCard {
    id: card

    readonly property var voice: therapaiController.voice

    title: "Voice"

    AppText { text: "How to talk" }
    SegmentedChoice {
        objectName: "talkModeSetting"
        label: "How to talk, setting"
        choices: ["Hold to talk", "Automatic"]
        current: card.voice.automatic ? 1 : 0
        onChosen: index => card.voice.set_automatic(index === 1)
    }
    AppText {
        quiet: true
        text: card.voice.automatic
              ? "Press the button once, then just talk. Your words are sent when you pause, and it listens again after each reply. It stops when you press End, leave the Talk page, or stay quiet for two minutes."
              : "Hold the button while you talk and let go to send. A quick press keeps listening until you press again."
    }

    AppText { Layout.topMargin: 6; text: "TherapAI's voice" }
    SegmentedChoice {
        objectName: "voiceChoice"
        Layout.fillWidth: true
        label: "Voice"
        stretch: true
        choices: card.voice.voices
        current: card.voice.voice
        onChosen: index => card.voice.set_voice(index)
    }
    AppText { quiet: true; text: "Choose one to hear it. These are computer voices, made on this PC." }

    AppText { Layout.topMargin: 6; text: "Names and words you use" }
    AppTextArea {
        id: words
        Layout.fillWidth: true
        Layout.preferredHeight: 76
        inputName: "personalWords"
        label: "Names and words you use"
        placeholder: "Aarav, Tanvi, Bengaluru"
        nextInTabOrder: save
        Component.onCompleted: text = card.voice.words
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 16
        AppText { quiet: true; text: "Helps it spell people, places and medicines correctly when you say them. Saved on this PC only, without encryption." }
        AppButton {
            id: save
            objectName: "saveWords"
            text: card.voice.words === words.text ? "Saved" : "Save words"
            enabled: card.voice.words !== words.text
            onClicked: { card.voice.set_words(words.text); words.text = card.voice.words }
        }
    }
    Connections {
        target: card.voice
        function onForgotten() { words.text = "" }
    }
}
