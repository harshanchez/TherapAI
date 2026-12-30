pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Shapes

// Four directions: low to good across, quiet to lively upwards. The dot is the current guess
// and the fading dots behind it are where it has just been.
Item {
    id: graph

    property bool detailed: false
    readonly property var mood: therapaiController.mood
    readonly property real reach: width / 2 * (detailed ? 0.76 : 0.84)
    readonly property real dot: detailed ? 20 : 16
    readonly property var sourceColors: ({ "Face": "#f1cfa6", "Voice": "#a9d6c3", "Words": "#b9c9ea" })

    function across(value) { return width / 2 + value * reach }
    function down(value) { return height / 2 - value * reach }

    height: width
    Accessible.ignored: true

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeWidth: 1
            strokeColor: Theme.glassEdge
            fillGradient: ConicalGradient {
                centerX: graph.width / 2; centerY: graph.height / 2
                GradientStop { position: 0; color: "#7fb39a72" }
                GradientStop { position: 0.125; color: "#99d9a45f" }
                GradientStop { position: 0.375; color: "#99b8655e" }
                GradientStop { position: 0.625; color: "#994f7ba6" }
                GradientStop { position: 0.875; color: "#995c9f7c" }
                GradientStop { position: 1; color: "#7fb39a72" }
            }
            PathAngleArc {
                centerX: graph.width / 2; centerY: graph.height / 2
                radiusX: graph.width / 2 - 1; radiusY: radiusX
                startAngle: 0; sweepAngle: 360
            }
        }
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: graph.width / 2; centerY: graph.height / 2
                centerRadius: graph.width / 2
                focalX: centerX; focalY: centerY
                GradientStop { position: 0; color: "#f0142127" }
                GradientStop { position: 1; color: "#30142127" }
            }
            PathAngleArc {
                centerX: graph.width / 2; centerY: graph.height / 2
                radiusX: graph.width / 2 - 1; radiusY: radiusX
                startAngle: 0; sweepAngle: 360
            }
        }
    }

    component Axis: Rectangle { color: "#42ffffff" }
    Axis { anchors.centerIn: parent; width: 1; height: graph.reach * (graph.detailed ? 1.7 : 1.36) }
    Axis { anchors.centerIn: parent; height: 1; width: graph.reach * (graph.detailed ? 1.6 : 1.2) }

    component Pole: Text {
        color: Theme.ink
        font.pixelSize: graph.detailed ? Theme.caption : 12
        font.weight: Font.DemiBold
        visible: !graph.detailed
    }
    Pole { text: "Lively"; anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 7 } }
    Pole { text: "Quiet"; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 7 } }
    Pole { text: "Low"; anchors { verticalCenter: parent.verticalCenter; left: parent.left; leftMargin: 8 } }
    Pole { text: "Good"; anchors { verticalCenter: parent.verticalCenter; right: parent.right; rightMargin: 7 } }

    Repeater {
        model: graph.detailed ? graph.mood.places : []
        Text {
            required property var modelData
            // Around the rim, in the right direction, so the dots have the middle to themselves.
            readonly property real out: graph.width / 2 * 0.83 / Math.hypot(modelData.x, modelData.y)
            x: graph.width / 2 + modelData.x * out - width / 2
            y: graph.height / 2 - modelData.y * out - height / 2
            text: modelData.word
            color: Theme.ink
            font.pixelSize: Theme.caption
        }
    }

    Repeater { // Always the same dots, so new readings move them instead of rebuilding them.
        model: 13
        Rectangle {
            required property int index
            readonly property int place: graph.mood.trail.length - 2 - index
            readonly property var at: place >= 0 ? graph.mood.trail[place] : null
            visible: at !== null
            width: graph.dot * (0.5 - index * 0.025); height: width; radius: width / 2
            x: graph.across(at ? at.x : 0) - width / 2
            y: graph.down(at ? at.y : 0) - height / 2
            color: Theme.ink
            opacity: 0.42 - index * 0.03
        }
    }

    Repeater {
        model: graph.detailed ? 3 : 0
        Rectangle {
            required property int index
            readonly property var source: graph.mood.sources[index]
            visible: source.known
            width: 14; height: 14; radius: 7
            x: graph.across(source.x) - 7
            y: graph.down(source.y) - 7
            color: "transparent"
            border { width: 3; color: graph.sourceColors[source.name] }
        }
    }

    Rectangle {
        id: marker
        visible: graph.mood.known
        width: graph.dot; height: width; radius: width / 2
        x: graph.across(graph.mood.pleasantness) - width / 2
        y: graph.down(graph.mood.energy) - height / 2
        color: Theme.frameLight
        border { width: 2; color: Theme.inkOnPearl }
        Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: 600; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: !Theme.reduceMotion; NumberAnimation { duration: 600; easing.type: Easing.OutCubic } }
    }
}
