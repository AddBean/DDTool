import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 12
    property string testKey: ""
    property string testMessage: ""
    function configure(item) {
        workbench.endTest()
        dialog.key = item.key
        dialog.label = item.name
        chord.reset(item.hotkey)
        dialog.open()
    }
    onVisibleChanged: if (!visible && testKey) workbench.endTest()
    Connections {
        target: workbench
        function onTested(message) {
            page.testMessage = message
            if (!message.includes("不匹配")) page.testKey = ""
        }
    }
    RowLayout {
        Field { id: search; Layout.fillWidth: true; placeholderText: "查找工具或快捷键" }
        Toggle { id: bound; text: "仅显示已绑定" }
    }
    Text { Layout.fillWidth: true; visible: !!text; text: page.testMessage; color: Theme.accent; wrapMode: Text.Wrap }
    ListView {
        id: rows
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 2
        Basic.ScrollBar.vertical: Basic.ScrollBar {}
        model: [{key:":launcher",name:"唤出快速搜索", hotkey:workbench.launcherKey}].concat(workbench.actionItems).filter(item =>
            (!bound.checked || item.hotkey) && (item.name + workbench.hotkeyLabel(item.hotkey)).toLowerCase().includes(search.text.toLowerCase()))
        delegate: Rectangle {
            id: row
            required property var modelData
            readonly property bool registered: workbench.registered.includes(modelData.key)
            width: rows.width - 12
            height: 54
            radius: 8
            color: hover.hovered || modelData.key === ":launcher" ? Theme.panel : "transparent"
            HoverHandler { id: hover }
            RowLayout {
                anchors.fill: parent
                anchors.margins: 9
                Text { Layout.fillWidth: true; text: row.modelData.name; elide: Text.ElideRight; color: Theme.ink; textFormat: Text.PlainText; font.pixelSize: 14 }
                Text { text: row.registered ? "已注册" : row.modelData.hotkey ? "注册失败" : ""; color: row.registered ? Theme.accent : Theme.error; font.pixelSize: 12 }
                WorkButton {
                    objectName: "bind:" + row.modelData.key
                    Layout.preferredWidth: 180
                    text: workbench.hotkeyLabel(row.modelData.hotkey) || "设置快捷键"
                    onClicked: page.configure(row.modelData)
                }
                WorkButton {
                    text: page.testKey === row.modelData.key ? "取消" : "测试"
                    enabled: row.registered
                    quiet: true
                    onClicked: {
                        if (page.testKey === row.modelData.key) { workbench.endTest(); return }
                        page.testKey = row.modelData.key
                        page.testMessage = "请在 10 秒内按下 " + workbench.hotkeyLabel(row.modelData.hotkey) + "，测试期间不执行操作。"
                        workbench.beginTest(page.testKey)
                    }
                }
            }
        }
        Text { anchors.centerIn: parent; visible: !rows.count; text: "没有匹配的快捷键"; color: Theme.muted }
    }
    Basic.Dialog {
        id: dialog
        property string key
        property string label
        anchors.centerIn: Basic.Overlay.overlay
        width: 502
        padding: 20
        modal: true
        focus: true
        onClosed: chord.stop()
        background: Rectangle { color: Theme.panel; border.color: Theme.line; radius: 14 }
        Basic.Overlay.modal: Rectangle { color: "#80000000" }
        contentItem: ColumnLayout {
            spacing: 16
            Text { Layout.fillWidth: true; text: dialog.label; textFormat: Text.PlainText; elide: Text.ElideRight; font.pixelSize: 18; color: Theme.ink }
            ChordInput { id: chord; prefix: "manager"; ownerKey: dialog.key; Layout.fillWidth: true }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WorkButton { text: "取消"; onClicked: dialog.close() }
                WorkButton {
                    objectName: "saveBinding"
                    text: "保存"
                    primary: true
                    enabled: !chord.recording
                    onClicked: {
                        chord.issue = workbench.bindKey(dialog.key, chord.value)
                        if (!chord.issue) {
                            page.testMessage = chord.value ? "已保存，点击「测试」检查后台触发。" : "已清除快捷键"
                            dialog.close()
                        }
                    }
                }
            }
        }
    }
}
