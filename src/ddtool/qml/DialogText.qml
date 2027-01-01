import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

Basic.ScrollView {
    id: pane
    property alias text: area.text
    property bool code: false
    property int limit: 230
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.preferredHeight: Math.min(limit, area.implicitHeight)
    clip: true
    contentWidth: availableWidth
    Basic.ScrollBar.horizontal.policy: Basic.ScrollBar.AlwaysOff
    background: Rectangle { color: Theme.inset; radius: 9 }
    Basic.TextArea {
        id: area
        readOnly: true
        selectByMouse: true
        padding: 13
        rightPadding: 18
        color: Theme.ink
        textFormat: TextEdit.PlainText
        wrapMode: TextEdit.Wrap
        font.family: pane.code ? Theme.mono : Qt.application.font.family
        font.pixelSize: 13
        selectionColor: Theme.accent
        selectedTextColor: Theme.accentInk
        background: null
    }
    function reset() {
        area.deselect()
        area.cursorPosition = 0
        contentItem.contentY = 0
    }
}
