import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore

ApplicationWindow {
    id: root

    property int currentPage: 0
    // Follows Windows "Animation effects" until the person chooses for themselves.
    property alias reduceMotion: preferences.reduceMotion
    // Where the pointer is, from -1 to 1 each way. Everything with depth leans towards it.
    property real lookX: reduceMotion || !pointer.hovered ? 0 : pointer.point.position.x / width * 2 - 1
    property real lookY: reduceMotion || !pointer.hovered ? 0 : pointer.point.position.y / height * 2 - 1

    width: 1440
    height: 900
    minimumWidth: 1120
    minimumHeight: 720
    visible: true
    title: "TherapAI"
    color: Theme.background

    Behavior on lookX { enabled: !root.reduceMotion; SmoothedAnimation { velocity: -1; duration: 420 } }
    Behavior on lookY { enabled: !root.reduceMotion; SmoothedAnimation { velocity: -1; duration: 420 } }

    onCurrentPageChanged: {
        therapaiController.clear_status()
        therapaiController.voice.leave()
    }
    onClosing: therapaiController.voice.leave()
    onVisibilityChanged: if (visibility === Window.Minimized) therapaiController.voice.leave()
    onActiveFocusItemChanged: KeyScroll.reveal(activeFocusItem)

    Settings {
        id: preferences
        category: "interface"
        property bool reduceMotion: therapaiController.system_reduces_motion
        property bool showOutline: false
    }
    Binding { target: Theme; property: "reduceMotion"; value: root.reduceMotion }

    DeleteDialog { id: deleteDialog }
    ExpressionGuide { id: expressionGuide }
    MoodDetails { id: moodDetails }
    MemorySheet { id: memorySheet }

    Item {
        id: everything
        anchors.fill: parent

        Binding { target: Theme; property: "plainGraphics"; value: everything.GraphicsInfo.api === GraphicsInfo.Software }
        HoverHandler { id: pointer }

        World {
            anchors.fill: parent
            lookX: root.lookX
            lookY: root.lookY
        }

        NavBar {
            id: nav
            anchors { left: parent.left; top: parent.top; leftMargin: 24; topMargin: 18 }
            visible: therapaiController.age_confirmed
            currentPage: root.currentPage
            onPageChosen: page => root.currentPage = page
        }

        StackLayout {
            anchors { fill: parent; margins: 24; topMargin: 90 }
            visible: therapaiController.age_confirmed
            currentIndex: root.currentPage

            TalkPage {
                lookX: root.lookX
                lookY: root.lookY
                showOutline: preferences.showOutline
                onGuideRequested: expressionGuide.open()
                onMoodRequested: moodDetails.open()
            }
            CheckInPage {}
            HistoryPage {}
            SettingsPage {
                reduceMotion: root.reduceMotion
                showOutline: preferences.showOutline
                onReduceMotionChosen: on => root.reduceMotion = on
                onShowOutlineChosen: on => preferences.showOutline = on
                onDeleteRequested: deleteDialog.open()
                onMemoryRequested: memorySheet.open()
                onGuideRequested: expressionGuide.open()
            }
        }

        Loader {
            anchors.fill: parent
            active: !therapaiController.age_confirmed
            sourceComponent: WelcomePage {}
        }
    }
}
