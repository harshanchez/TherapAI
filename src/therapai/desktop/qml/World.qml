import QtQuick

// The valley. Near layers shift further than far ones as the pointer moves, which gives depth.
Item {
    id: world

    property real lookX: 0
    property real lookY: 0

    Repeater {
        model: [
            { name: "sky", shift: 3 },
            { name: "far", shift: 7 },
            { name: "middle", shift: 13 },
            { name: "near", shift: 22 },
            { name: "front", shift: 34 }
        ]

        Image {
            required property var modelData

            Accessible.ignored: true
            x: -36 - world.lookX * modelData.shift
            y: -24 - world.lookY * modelData.shift * 0.5
            width: world.width + 72
            height: world.height + 48
            source: "world/" + modelData.name + ".webp"
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
        }
    }
}
