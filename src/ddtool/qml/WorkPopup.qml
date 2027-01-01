import QtQuick
import QtQuick.Controls.Basic as Basic

Basic.Popup {
    modal: true
    focus: true
    padding: width < 360 ? 10 : 16
    background: FloatingPanel { radius: 15 }
    Basic.Overlay.modal: Rectangle { color: Theme.scrim }
}
