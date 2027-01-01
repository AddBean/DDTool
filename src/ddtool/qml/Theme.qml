pragma Singleton
import QtQuick

QtObject {
    property bool dark: true
    property string accentName: "mint"
    property bool compact: false
    readonly property color surface: dark ? "#22262d" : "#ffffff"
    readonly property color rail: dark ? "#16191e" : "#edf0f4"
    readonly property color canvas: dark ? "#191c21" : "#f7f8fa"
    readonly property color panel: dark ? "#22262d" : "#ffffff"
    readonly property color scrim: dark ? "#9906090e" : "#54202b3c"
    readonly property color inset: dark ? "#191c21" : "#f6f7f9"
    readonly property color hover: dark ? "#30363f" : "#e9edf2"
    readonly property color line: dark ? "#343a43" : "#e0e4ea"
    readonly property color ink: dark ? "#f0f3f8" : "#202735"
    readonly property color muted: dark ? "#a5afbf" : "#606c7e"
    readonly property color accent: accentName === "blue" ? (dark ? "#9ec9ff" : "#194f9b")
                                    : accentName === "amber" ? (dark ? "#ffd291" : "#7c4b0d")
                                    : (dark ? "#68dab1" : "#087958")
    readonly property color accentInk: dark ? "#101b17" : "#ffffff"
    readonly property color accentWash: Qt.tint(panel, Qt.rgba(accent.r, accent.g, accent.b, 0.14))
    readonly property color error: dark ? "#ffb0a9" : "#a42e27"
    readonly property int rowHeight: compact ? 32 : 40
    readonly property string mono: Qt.platform.os === "osx" ? "Menlo" : "Consolas"
}
