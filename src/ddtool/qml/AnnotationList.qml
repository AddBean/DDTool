import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

Basic.Popup {
    id: dialog
    required property var store
    readonly property var dataModel: store.state
    parent: Basic.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(480, parent.width - 24)
    height: Math.min(500, parent.height - 24)
    modal: true; focus: true; padding: 14
    background: FloatingPanel {}
    contentItem: ColumnLayout {
        RowLayout {
            Text { text: "UI 标注"; color: Theme.ink; font.bold: true; Layout.fillWidth: true }
            WorkButton { text: "关闭"; onClicked: dialog.close() }
        }
        Choice {
            Layout.fillWidth: true
            visible: count > 0
            model: dialog.dataModel.apps
            currentIndex: model.findIndex(a => a.key === dialog.dataModel.app)
            onActivated: i => dialog.store.choose(model[i].key)
        }
        ListView {
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; spacing: 6
            model: dialog.dataModel.rows
            Text { anchors.centerIn: parent; visible: !parent.count; text: "右键点击镜像即可标注"; color: Theme.muted }
            delegate: RowLayout {
                required property var modelData
                width: ListView.view.width
                ColumnLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.ink
                        text: modelData.label; textFormat: Text.PlainText
                    }
                    Text {
                        Layout.fillWidth: true; elide: Text.ElideMiddle; color: Theme.muted
                        text: modelData.page + " · " + modelData.target; textFormat: Text.PlainText
                        font.pixelSize: 11
                    }
                }
                WorkButton {
                    property bool armed: false
                    text: armed ? "确认删除" : "删除"; danger: true
                    onClicked: if (armed) dialog.store.remove(modelData.key); else armed = true
                }
            }
        }
        Text {
            text: "含本地截图路径和完整控件树，转发前请检查隐私"
            color: Theme.muted; font.pixelSize: 11; wrapMode: Text.Wrap; Layout.fillWidth: true
        }
        WorkButton {
            objectName: "markCopy"
            Layout.fillWidth: true; primary: true; text: "复制该应用全部标注"
            enabled: dialog.dataModel.rows.length > 0 && !dialog.dataModel.busy
            onClicked: { dialog.store.copy(); dialog.close() }
        }
    }
}
