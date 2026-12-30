pragma Singleton

import QtQuick

// One place for every colour and size, so the screens cannot drift apart.
QtObject {
    readonly property color background: "#142127"
    readonly property color field: "#101a1f"
    readonly property color raised: "#243339"
    readonly property color ownMessage: "#2c5049"
    readonly property color divider: "#30ffffff"
    // Panels let a little of the valley through but stay dark enough to read on.
    readonly property color glassTop: "#e81d2c33"
    readonly property color glassBottom: "#f2121c21"
    readonly property color glassEdge: "#38ffffff"
    // Outlines that identify a control need 3:1 contrast against the surface behind them.
    readonly property color controlStroke: "#7f9096"
    readonly property color ink: "#f1efe8"
    readonly property color muted: "#b4bdbd"
    readonly property color accent: "#f1cfa6"
    readonly property color accentHover: "#f8dfc0"
    readonly property color inkOnAccent: "#2a1f12"
    readonly property color inkOnPearl: "#17343a"
    readonly property color frame: "#d9d3c4"
    readonly property color frameLight: "#f7f1e2"
    readonly property color danger: "#f3aaa4"

    readonly property int caption: 13
    readonly property int body: 15
    readonly property int section: 18
    readonly property int title: 26
    readonly property int radius: 10

    property bool reduceMotion: false
}
