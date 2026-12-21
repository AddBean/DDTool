import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

ColumnLayout {
    id: schedules
    spacing: 16
    property int tick: 0
    Timer { interval: 30000; running: schedules.visible; repeat: true; onTriggered: schedules.tick++ }
    onVisibleChanged: tick++
    AutomationDialog { id: editor; standalone: true }
    RowLayout {
        ColumnLayout {
            spacing: 5
            Text { text: "自动任务  " + tasks.count; color: Theme.ink; font.pixelSize: 20; font.weight: Font.DemiBold }
            Text { text: "自动任务在豆荚工具运行期间触发，关闭窗口后可驻留托盘。"; color: Theme.muted; font.pixelSize: 12 }
        }
        Item { Layout.fillWidth: true }
        WorkButton { objectName: "addSchedule"; text: "添加自动化"; iconName: "plus"; primary: true; onClicked: editor.openFor(null) }
    }
    ListView {
        id: tasks
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 10
        Basic.ScrollBar.vertical: Basic.ScrollBar {}
        model: workbench.actionItems.filter(a => a.schedule || a.runOnStartup || a.events.length)
        delegate: Rectangle {
            id: task
            required property var modelData
            width: tasks.width - 10
            height: body.implicitHeight + 30
            color: Theme.surface
            border.color: Theme.line
            radius: 12
            RowLayout {
                id: body
                anchors.fill: parent
                anchors.margins: 15
                spacing: 14
                Rectangle {
                    width: 38; height: 38; radius: 12; color: Theme.accentWash
                    Icon { name: "clock"; anchors.centerIn: parent; size: 20; tint: Theme.accent }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Text { Layout.fillWidth: true; text: task.modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold }
                    Text { Layout.fillWidth: true; text: [task.modelData.runOnStartup ? "应用启动" : "", task.modelData.eventLabel, task.modelData.scheduleLabel].filter(Boolean).join(" · "); color: Theme.accent; font.pixelSize: 13; wrapMode: Text.Wrap }
                    Text {
                        Layout.fillWidth: true
                        visible: !!task.modelData.schedule
                        text: { const tick = schedules.tick; return task.modelData.schedule ? workbench.cronPreview(task.modelData.schedule).message : "" }
                        color: Theme.muted
                        wrapMode: Text.Wrap
                        font.pixelSize: 12
                    }
                    Text {
                        property var last: workbench.recent.find(a => a.key === task.modelData.key && a.auto)
                        visible: !!last
                        text: "上次自动触发  " + (last?.time || "")
                        color: Theme.muted
                        font.pixelSize: 12
                    }
                }
                WorkButton { text: "编辑"; onClicked: editor.openFor(task.modelData) }
            }
        }
        ColumnLayout {
            anchors.centerIn: parent
            visible: !tasks.count
            spacing: 12
            Rectangle {
                Layout.alignment: Qt.AlignHCenter
                width: 62; height: 62; radius: 20; color: Theme.accentWash
                Icon { name: "clock"; size: 30; tint: Theme.accent; anchors.centerIn: parent }
            }
            Text { Layout.alignment: Qt.AlignHCenter; text: "还没有自动任务"; color: Theme.ink; font.pixelSize: 18; font.weight: Font.DemiBold }
            Text { text: "选择已有指令或直接写代码，选择触发时机或运行频率。"; color: Theme.muted; font.pixelSize: 13 }
            WorkButton { Layout.alignment: Qt.AlignHCenter; text: "添加第一个任务"; iconName: "plus"; onClicked: editor.openFor(null) }
        }
    }
}
