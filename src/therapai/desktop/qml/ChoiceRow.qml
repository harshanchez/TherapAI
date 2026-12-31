import QtQuick
import QtQuick.Layouts

// One question with five worded answers. value is 1 to 5, or 0 until something is chosen.
ColumnLayout {
    id: row

    required property string label
    required property var choices
    property int value: 0

    spacing: 10

    AppText { text: row.label; font.weight: Font.Medium }
    SegmentedChoice {
        Layout.fillWidth: true
        label: row.label
        choices: row.choices
        stretch: true
        cellHeight: 44
        current: row.value - 1
        onChosen: index => row.value = index + 1
    }
}
