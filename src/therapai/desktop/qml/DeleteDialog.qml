import QtQuick
import QtQuick.Layouts

AppSheet {
    id: dialog

    width: 440
    title: "Delete all your data?"
    onAccepted: therapaiController.delete_all_data()
    onOpened: keep.forceActiveFocus()

    contentItem: ColumnLayout {
        spacing: 14
        AppText { heading: true; font.pixelSize: 22; text: dialog.title }
        AppText { text: "This removes your check-ins, conversations, memories and expression estimates from this PC. It cannot be undone." }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Layout.topMargin: 8
            spacing: 12
            AppButton { id: keep; text: "Cancel"; onClicked: dialog.reject() }
            AppButton { kind: "danger"; text: "Delete everything"; onClicked: dialog.accept() }
        }
    }
}
