import QtQuick
import QtQuick.Controls.Basic as Basic

Basic.Dialog {
    id: dialog
    property string symbol: "wrench"
    property bool danger: false
    anchors.centerIn: Basic.Overlay.overlay
    modal: true
    focus: true
    padding: width < 360 ? 12 : 20
    background: FloatingPanel { radius: 15 }
    Basic.Overlay.modal: Rectangle { color: Theme.scrim }
    header: Item {
        visible: dialog.title.length > 0
        implicitHeight: visible ? heading.implicitHeight + dialog.padding : 0
        DialogHeading {
            id: heading
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom
                      leftMargin: dialog.padding; rightMargin: dialog.padding }
            label: dialog.title
            symbol: dialog.symbol
            danger: dialog.danger
            compact: dialog.width < 360
        }
    }
}
