import QtQuick
import QtQuick.Layouts

RowLayout {
    id: heading
    property string label
    property string symbol: "wrench"
    property bool danger: false
    property bool compact: false
    spacing: compact ? 8 : 12
    Rectangle {
        Layout.preferredWidth: heading.compact ? 28 : 36
        Layout.preferredHeight: heading.compact ? 28 : 36
        radius: heading.compact ? 8 : 10
        color: heading.danger ? Qt.tint(Theme.panel, Qt.alpha(Theme.error, .12)) : Theme.accentWash
        Icon {
            anchors.centerIn: parent
            name: heading.symbol
            size: heading.compact ? 16 : 19
            tint: heading.danger ? Theme.error : Theme.accent
        }
    }
    Text {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        text: heading.label
        textFormat: Text.PlainText
        font.pixelSize: heading.compact ? 15 : 17
        font.weight: Font.DemiBold
        color: Theme.ink
        elide: Text.ElideMiddle
        maximumLineCount: 1
    }
}
