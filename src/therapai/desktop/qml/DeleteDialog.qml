import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Dialog {
    id: dialog

    anchors.centerIn: parent
    width: 440
    padding: 28
    modal: true
    title: "Delete all your data?"
    onAccepted: therapaiController.delete_all_data()
    onOpened: keep.forceActiveFocus()

    background: Rectangle {
        radius: 22
        color: Theme.background
        border.color: Theme.glassEdge
        border.width: 1
    }
    header: null
    contentItem: ColumnLayout {
        spacing: 14
        AppText { heading: true; font.pixelSize: 20; text: dialog.title }
        AppText { text: "This removes your check-ins, conversations and expression estimates from this PC. It cannot be undone." }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Layout.topMargin: 8
            spacing: 12
            AppButton { id: keep; text: "Cancel"; onClicked: dialog.reject() }
            AppButton { kind: "danger"; text: "Delete everything"; onClicked: dialog.accept() }
        }
    }
}
