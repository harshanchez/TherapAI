pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Shapes

// Four directions: low to good across, quiet to lively upwards. The dot is the current guess
// and the fading dots behind it are where it has just been.
Item {
    id: graph

    property bool detailed: false
    readonly property var mood: therapaiController.mood
    readonly property real reach: width / 2 * (detailed ? 0.76 : 0.62)
    readonly property real dot: detailed ? 18 : 14
    readonly property var sourceColors: ({ "Face": "#f1cfa6", "Voice": "#a9d6c3", "Words": "#b9c9ea" })

    function across(value) { return width / 2 + value * reach }
    function down(value) { return height / 2 - value * reach }

    height: width
    Accessible.ignored: true

    Shape {
        anchors.fill: parent
        // The curve renderer loses shapes when pages change, so smooth the ordinary one instead.
        preferredRendererType: Shape.GeometryRenderer
        layer.enabled: !Theme.plainGraphics
        layer.samples: 8
        layer.smooth: true

        component Disc: ShapePath {
            id: disc
            property real across: graph.width / 2 - 1
            strokeWidth: -1
            PathAngleArc {
                centerX: graph.width / 2; centerY: graph.height / 2
                radiusX: disc.across; radiusY: disc.across
                startAngle: 0; sweepAngle: 360
            }
        }
        Disc { // One colour for each direction, brightest at the rim.
            fillGradient: ConicalGradient {
                centerX: graph.width / 2; centerY: graph.height / 2
                GradientStop { position: 0; color: "#c8b083" }
                GradientStop { position: 0.125; color: "#f3b36c" }
                GradientStop { position: 0.375; color: "#d8706a" }
                GradientStop { position: 0.625; color: "#5b86bd" }
                GradientStop { position: 0.875; color: "#63b396" }
                GradientStop { position: 1; color: "#c8b083" }
            }
        }
        Disc {
            across: graph.width / 2 - (graph.detailed ? 4 : 3)
            fillGradient: RadialGradient {
                centerX: graph.width / 2; centerY: graph.height / 2
                centerRadius: graph.width / 2
                focalX: centerX; focalY: centerY
                GradientStop { position: 0; color: "#ff111d22" }
                GradientStop { position: 0.55; color: "#f5111d22" }
                GradientStop { position: 1; color: "#a8111d22" }
            }
        }
        Disc {
            across: graph.reach / 2
            strokeWidth: 1
            strokeColor: "#1cffffff"
            fillColor: "transparent"
        }
    }

    Image { // The glow around the current guess.
        Accessible.ignored: true
        visible: marker.visible
        width: graph.dot * 5
        height: width
        x: marker.x + (marker.width - width) / 2
        y: marker.y + (marker.height - height) / 2
        source: "world/glow.png"
    }

    component Axis: Rectangle { color: "#26ffffff" }
    Axis { anchors.centerIn: parent; width: 1; height: graph.reach * 1.7 }
    Axis { anchors.centerIn: parent; height: 1; width: graph.reach * (graph.detailed ? 1.6 : 1.4) }

    component Pole: Text {
        color: Theme.ink
        font.pixelSize: graph.detailed ? Theme.caption : 12
        font.weight: Font.Medium
        visible: !graph.detailed
    }
    Pole { text: "Lively"; anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 9 } }
    Pole { text: "Quiet"; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 9 } }
    Pole { text: "Low"; anchors { verticalCenter: parent.verticalCenter; left: parent.left; leftMargin: 11 } }
    Pole { text: "Good"; anchors { verticalCenter: parent.verticalCenter; right: parent.right; rightMargin: 10 } }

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
        Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: 600; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: !Theme.reduceMotion; NumberAnimation { duration: 600; easing.type: Easing.OutCubic } }
    }
}
