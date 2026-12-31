pragma Singleton

import QtQuick

// One place for every colour and size, so the screens cannot drift apart.
QtObject {
    readonly property color background: "#0f191e"
    readonly property color field: "#0d1519"
    readonly property color raised: "#22333a"
    readonly property color ownMessage: "#24564f"
    readonly property color divider: "#1fffffff"
    // Cards and fields inside a panel: a shade above or below the glass they sit on.
    readonly property color card: "#12ffffff"
    readonly property color cardHover: "#20ffffff"
    readonly property color well: "#66081013"
    // The tint laid over the blurred valley. Panels on top of the camera are plain and darker.
    readonly property color glass: "#101b20"
    readonly property color glassOverCamera: "#d9101a1f"
    readonly property color glassEdge: "#30ffffff"
    // Outlines that identify a control need 3:1 contrast against the surface behind them.
    readonly property color controlStroke: "#7f9096"
    readonly property color ink: "#f4f1ea"
    readonly property color muted: "#b3c0c1"
    readonly property color accent: "#ffcb9a"
    readonly property color accentHover: "#ffdfbf"
    readonly property color inkOnAccent: "#2b1b0d"
    readonly property color inkOnPearl: "#12343a"
    readonly property color aqua: "#86d9ca"
    readonly property color frameLight: "#f7f1e2"
    readonly property color danger: "#f7ada5"

    readonly property int caption: 13
    readonly property int body: 15
    readonly property int section: 18
    readonly property int title: 28
    readonly property int radius: 14

    // Without a graphics card there are no shaders, so plain shapes are drawn instead.
    // Main.qml sets this, because only something inside a window knows how it is drawn.
    property bool plainGraphics: false

    property bool reduceMotion: false
}
