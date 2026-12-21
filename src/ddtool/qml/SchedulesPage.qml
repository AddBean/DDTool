import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

ColumnLayout {
    id: schedules
    signal edit(string key)
    signal manage()
    property int tick: 0
    Timer { interval: 30000; running: schedules.visible; repeat: true; onTriggered: schedules.tick++ }
    onVisibleChanged: tick++
    RowLayout {
        Text { Layout.fillWidth: true; text: "仅在豆荚工具运行期间执行定时任务"; color: Theme.muted; font.pixelSize: 13 }
        WorkButton { text: "选择操作"; iconName: "plus"; onClicked: schedules.manage() }
    }
    ListView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 10
        model: workbench.actionItems.filter(a => a.schedule || a.runOnStartup)
        delegate: Rectangle {
            required property var modelData
            width: ListView.view.width
            height: body.implicitHeight + 28
            color: Theme.panel
            radius: 10
            RowLayout {
                id: body
                anchors.fill: parent
                anchors.margins: 14
                ColumnLayout {
                    Text { Layout.fillWidth: true; text: modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.ink; font.pixelSize: 15 }
                    Text { Layout.fillWidth: true; text: (modelData.runOnStartup ? "启动时运行   " : "") + modelData.scheduleLabel; color: Theme.accent; wrapMode: Text.Wrap }
                    Text { Layout.fillWidth: true; visible: !!modelData.schedule; text: { const tick = schedules.tick; return modelData.schedule ? workbench.cronPreview(modelData.schedule).message : "" } color: Theme.muted; wrapMode: Text.Wrap; font.pixelSize: 12 }
                    Text { property var last: workbench.recent.find(a => a.key === modelData.key); visible: !!last; text: "上次触发  " + (last?.time || ""); color: Theme.muted; font.pixelSize: 12 }
                }
                WorkButton { text: "编辑"; onClicked: schedules.edit(modelData.key) }
            }
        }
        Text { anchors.centerIn: parent; visible: !parent.count; text: "暂无自动任务。选择一项操作，在编辑窗口中设置自动运行。"; color: Theme.muted }
    }
}
