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
    property var region: []
    property string modifying: ""
    property bool hidden: false
    readonly property bool editing: inputPanel.visible || select.pressed
    readonly property var box: region.length ? region : node ? node.rect : [px, py, 0, 0]
    visible: active
    signal closed()
    onActiveChanged: if (!active) inputPanel.close()

    function openNote(x, y, draft) {
        px = x; py = y; level = 0
        modifying = draft ? draft.key : ""
        note.text = draft ? draft.note : ""
        inputPanel.open()
        note.forceActiveFocus()
    }
    function submit() {
        if (!note.text.trim()) return
        if (modifying) store.editDraft(modifying, note.text)
        else if (!store.save(note.text, level)) return
        inputPanel.close()
    }
    MouseArea {
        id: select
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        preventStealing: true
        cursorShape: Qt.CrossCursor
        property real sx
        property real sy
        function bounds(m) {
            const x = Math.max(0, Math.min(m.x / width, 1))
            const y = Math.max(0, Math.min(m.y / height, 1))
            const w = Math.abs(x - sx), h = Math.abs(y - sy)
            return w * width >= 4 && h * height >= 4 ? [Math.min(sx,x), Math.min(sy,y), w, h] : []
        }
        onPressed: m => {
            sx = m.x / width; sy = m.y / height
            editor.region = []
            editor.px = sx; editor.py = sy; editor.level = 0
            editor.store.begin(sx, sy)
        }
        onPositionChanged: m => { if (pressed) editor.region = bounds(m) }
        onReleased: m => {
            const r = bounds(m)
            editor.region = r
            if (r.length) editor.store.region(r[0],r[1],r[2],r[3])
            editor.openNote(r.length ? r[0]+r[2]/2 : sx, r.length ? r[1]+r[3]/2 : sy, null)
        }
        onCanceled: editor.store.cancel()
    }
    readonly property var drafts: active ? store.state.drafts : []
    readonly property var badges: drafts.length ? store.badgePositions(width, height) : []
    Repeater {
        model: editor.drafts
        delegate: Item {
            id: mark
            required property var modelData
            required property int index
            anchors.fill: parent
            readonly property var r: modelData.rect
            readonly property bool manual: !!modelData.manual
            readonly property var badge: editor.badges[index] || [0,0,40]
            readonly property real tx: modelData.x * width
            readonly property real ty: modelData.y * height
            Rectangle {
                visible: mark.r.length > 0
                x: (mark.r[0] || 0) * parent.width; y: (mark.r[1] || 0) * parent.height
                width: (mark.r[2] || 0) * parent.width; height: (mark.r[3] || 0) * parent.height
                color: mark.manual ? Qt.alpha(Theme.accent, .10) : "transparent"
                border.color: mark.manual ? "#cc2842" : Qt.alpha("#cc2842", .45)
                border.width: mark.manual ? 2 : 1; radius: 3
            }
            Rectangle {
                visible: !mark.manual
                x: mark.tx; y: mark.ty - 1; height: 2; color: "#cc2842"
                readonly property real dx: mark.badge[0] + mark.badge[2]/2 - x
                readonly property real dy: mark.badge[1] + 10 - mark.ty
                width: Math.sqrt(dx*dx + dy*dy); transformOrigin: Item.Left
                rotation: Math.atan2(dy,dx) * 180 / Math.PI
            }
            Rectangle {
                visible: !editor.hidden
                x: mark.tx; y: mark.ty - 1; height: 2; color: Theme.accent
                readonly property real dx: tag.x + tag.width/2 - x
                readonly property real dy: tag.y + tag.height/2 - mark.ty
                width: Math.sqrt(dx*dx + dy*dy); transformOrigin: Item.Left
                rotation: Math.atan2(dy,dx) * 180 / Math.PI
            }
            Rectangle {
                visible: !mark.manual
                x: mark.tx - 5; y: mark.ty - 5; width: 10; height: 10; radius: 5
                border.color: "white"; border.width: 2; color: "#cc2842"
            }
            Rectangle {
                id: tag
                visible: !editor.hidden
                readonly property var a: mark.modelData.anchor
                readonly property real cx: a.length ? a[0]*parent.width : mark.tx
                readonly property real above: Math.min(mark.ty - 32, mark.badge[1] - height/2 - 6)
                readonly property real below: Math.max(mark.ty + 32, mark.badge[1] + 26 + height/2)
                readonly property real cy: a.length ? a[1]*parent.height : above >= height/2 ? above : below
                x: Math.max(0, Math.min(parent.width-width, cx-width/2))
                y: Math.max(0, Math.min(parent.height-height, cy-height/2))
                width: Math.min(parent.width, 164, caption.implicitWidth+18); height: 26; radius: 7
                color: "#182639"; border.color: "white"
                Text {
                    id: caption; anchors.centerIn: parent; width: parent.width-14
                    text: mark.modelData.number + "  " + mark.modelData.note
                    color: "white"; font.pixelSize: 12; textFormat: Text.PlainText; elide: Text.ElideRight
                }
                MouseArea {
                    anchors.fill: parent; drag.target: tag; cursorShape: Qt.OpenHandCursor
                    drag.minimumX: 0; drag.maximumX: mark.width - tag.width
                    drag.minimumY: 0; drag.maximumY: mark.height - tag.height
                    onReleased: if (drag.active) editor.store.moveAnchor(mark.modelData.key,
                        (tag.x+tag.width/2)/mark.width, (tag.y+tag.height/2)/mark.height)
                    onDoubleClicked: {
                        editor.region = mark.r
                        editor.openNote(mark.modelData.x, mark.modelData.y, mark.modelData)
                    }
                }
            }
        }
    }
    Repeater {
        model: editor.drafts
        Rectangle {
            required property var modelData
            required property int index
            readonly property var pos: editor.badges[index] || [0,0,40]
            x: pos[0]; y: pos[1]; width: pos[2]; height: 20
            radius: 5; color: "#cc2842"; border.color: "white"
            Text {
                objectName: "fixedMark" + index
                anchors.centerIn: parent; color: "white"; font.pixelSize: 11; font.bold: true
                text: parent.modelData.number
            }
        }
    }
    Rectangle {
        visible: editor.editing && (!!editor.node || editor.region.length > 0)
        x: editor.box[0] * parent.width; y: editor.box[1] * parent.height
        width: editor.box[2] * parent.width; height: editor.box[3] * parent.height
        border.width: 2; border.color: Theme.accent
        color: Qt.alpha(Theme.accent, 0.15)
    }
    Rectangle {
        visible: editor.editing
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
                    text: editor.modifying ? "编辑标注" : editor.node ? editor.node.label : editor.store.state.hint
                    color: Theme.muted; font.pixelSize: 12; textFormat: Text.PlainText
                }
                WorkButton {
                    visible: !!editor.modifying; danger: true; text: "删除"; implicitHeight: 26
                    onClicked: { editor.store.deleteDraft(editor.modifying); inputPanel.close() }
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
                WorkButton { visible: inputPanel.width >= 240; text: "取消"; onClicked: inputPanel.close() }
                WorkButton { text: "保存"; primary: true; enabled: !!note.text.trim(); onClicked: editor.submit() }
            }
        }
    }
}
