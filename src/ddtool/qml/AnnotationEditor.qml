import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

Item {
    id: editor
    anchors.fill: parent
    required property var store
    required property Item host
    required property bool active
    property real px
    property real py
    property int level: 0
    readonly property var node: store.state.nodes[level]
    readonly property var box: node ? node.rect : [px, py, 0, 0]
    visible: inputPanel.visible
    signal closed()
    onActiveChanged: if (!active) inputPanel.close()

    function pick(x, y) {
        px = x; py = y; level = 0
        store.begin(x, y)
        note.clear()
        inputPanel.open()
        note.forceActiveFocus()
    }
    function submit() {
        if (!note.text.trim()) return
        store.save(note.text, level)
        inputPanel.close()
    }
    Rectangle {
        visible: !!editor.node
        x: editor.box[0] * parent.width; y: editor.box[1] * parent.height
        width: editor.box[2] * parent.width; height: editor.box[3] * parent.height
        border.width: 2; border.color: Theme.accent
        color: Qt.alpha(Theme.accent, 0.15)
    }
    Rectangle {
        width: 12; height: 12; radius: 6; border.width: 2; border.color: "white"; color: Theme.accent
        x: editor.px * parent.width - 6; y: editor.py * parent.height - 6
    }
    Basic.Popup {
        id: inputPanel
        parent: editor.host
        modal: true; dim: false; focus: true
        closePolicy: Basic.Popup.CloseOnEscape
        padding: 10
        width: Math.min(parent.width, 360)
        x: Math.max(0, Math.min(parent.width - width, (editor.parent ? editor.parent.x : 0) + editor.px * editor.width - width / 2))
        property real pointY: (editor.parent ? editor.parent.y : 0) + editor.py * editor.height
        y: Math.max(0, Math.min(parent.height - height, pointY + height + 14 < parent.height ? pointY + 14 : pointY - height - 14))
        onClosed: { editor.store.cancel(); editor.closed() }
        background: FloatingPanel {}
        contentItem: ColumnLayout {
            spacing: 6
            RowLayout {
                Text {
                    Layout.fillWidth: true; elide: Text.ElideMiddle
                    text: editor.node ? editor.node.label : editor.store.state.hint
                    color: Theme.muted; font.pixelSize: 12; textFormat: Text.PlainText
                }
                WorkButton {
                    visible: editor.store.state.nodes.length > 1
                    text: editor.level + 1 < editor.store.state.nodes.length ? "选父级" : "回到原控件"
                    implicitHeight: 26
                    onClicked: { editor.level = (editor.level + 1) % editor.store.state.nodes.length; note.forceActiveFocus() }
                }
            }
            RowLayout {
                Field {
                    id: note
                    objectName: "annotationNote"
                    Layout.fillWidth: true; Layout.minimumWidth: 40
                    placeholderText: "修改意见，回车保存"
                    onAccepted: editor.submit()
                }
                WorkButton { text: "取消"; onClicked: inputPanel.close() }
                WorkButton { text: "保存"; primary: true; enabled: !!note.text.trim(); onClicked: editor.submit() }
            }
        }
    }
}
