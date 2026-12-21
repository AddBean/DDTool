import QtQuick

// Layered translucent edges also work with the software renderer.
Item {
    id: panel
    property int radius: 12
    property color color: Theme.panel
    property color outline: Theme.dark ? "#49515e" : "#cdd5df"
    readonly property int spread: 14

    Repeater {
        model: panel.spread
        Rectangle {
            required property int index
            readonly property int outset: panel.spread - index
            x: -outset
            y: 3 - outset
            width: panel.width + 2 * outset
            height: panel.height + 2 * outset
            radius: panel.radius + outset
            color: Theme.dark ? "#02050b" : "#14233d"
            opacity: (index + 1) * (Theme.dark ? 0.006 : 0.0026)
            antialiasing: true
        }
    }
    Rectangle {
        anchors.fill: parent
        radius: panel.radius
        color: panel.color
        border.color: panel.outline
        antialiasing: true
    }
}
