pragma Singleton
import QtQuick

QtObject {
    property bool dark: true
    property string accentName: "mint"
    property bool compact: false
    readonly property color canvas: dark ? "#1c1c1e" : "#ffffff"
    readonly property color panel: dark ? "#232326" : "#f6f6f8"
    readonly property color inset: dark ? "#18181b" : "#ffffff"
    readonly property color hover: dark ? "#323235" : "#e9e9ed"
    readonly property color line: dark ? "#39393d" : "#dedee3"
    readonly property color ink: dark ? "#f4f4f6" : "#1c1c1e"
    readonly property color muted: dark ? "#acacb4" : "#606068"
    readonly property color accent: accentName === "blue" ? (dark ? "#9ec9ff" : "#194f9b")
                                    : accentName === "amber" ? (dark ? "#ffd291" : "#7c4b0d")
                                    : (dark ? "#65d99b" : "#107548")
    readonly property color accentInk: dark ? "#101b17" : "#ffffff"
    readonly property color accentWash: Qt.tint(panel, Qt.rgba(accent.r, accent.g, accent.b, 0.14))
    readonly property color error: dark ? "#ffb0a9" : "#a42e27"
    readonly property int rowHeight: compact ? 32 : 40
    readonly property string mono: Qt.platform.os === "osx" ? "Menlo" : "Consolas"
}
