import QtQuick
import QtQuick.Controls.Basic as Basic

Basic.SpinBox {
    id: control
    implicitHeight: 36
    implicitWidth: 104
    editable: true
    contentItem: TextInput {
        text: control.displayText
        color: Theme.ink
        selectionColor: Theme.accent
        selectedTextColor: Theme.accentInk
        font.pixelSize: 13
        horizontalAlignment: Qt.AlignHCenter
        verticalAlignment: Qt.AlignVCenter
        readOnly: !control.editable
        validator: control.validator
        inputMethodHints: Qt.ImhDigitsOnly
    }
    up.indicator: Rectangle {
        x: control.width - width
        width: 28
        height: control.height
        color: control.up.pressed ? Theme.hover : "transparent"
        radius: 7
        Text { anchors.centerIn: parent; text: "+"; color: Theme.ink; font.pixelSize: 15 }
    }
    down.indicator: Rectangle {
        width: 28
        height: control.height
        color: control.down.pressed ? Theme.hover : "transparent"
        radius: 7
        Text { anchors.centerIn: parent; text: "−"; color: Theme.ink; font.pixelSize: 15 }
    }
    background: Rectangle {
        radius: 7
        color: Theme.inset
        border.color: control.activeFocus ? Theme.accent : Theme.line
    }
}
