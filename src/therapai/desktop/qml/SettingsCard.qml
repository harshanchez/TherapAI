import QtQuick
import QtQuick.Layouts

// One group of settings with its title.
Rectangle {
    id: card

    property alias title: heading.text
    default property alias rows: body.data

    Layout.fillWidth: true
    implicitHeight: body.implicitHeight + 44
    radius: 20
    color: Theme.card
    border { width: 1; color: Theme.divider }

    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 22 }
        spacing: 16
        AppText { id: heading; heading: true; font.pixelSize: Theme.section }
    }
}
