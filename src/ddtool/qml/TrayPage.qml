import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

ColumnLayout {
    id: root
    readonly property var pins: workbench.trayPins
    readonly property var options: workbench.trayOptions
    spacing: 14

    function move(from, to) {
        let copy = pins.slice()
        copy.splice(to, 0, copy.splice(from, 1)[0])
        workbench.setTrayPins(copy)
        Qt.callLater(() => list.positionViewAtIndex(to, ListView.Contain))
    }

    RowLayout {
        Section {
            Layout.fillWidth: true
            title: "托盘常用操作"
            description: "拖动左侧手柄或点击箭头排序。更改立即生效，仅保存在本机。"
        }
        WorkButton { text: "恢复默认"; iconName: "refresh"; onClicked: workbench.resetTrayPins() }
    }
    RowLayout {
        Choice {
            id: picker
            Layout.fillWidth: true
            model: root.options.filter(item => !root.pins.includes(item.key))
            onModelChanged: currentIndex = model.length ? 0 : -1
            displayText: count ? currentText : "已全部固定"
        }
        WorkButton {
            objectName: "trayAdd"
            text: "固定到托盘"
            iconName: "pin"
            primary: true
            enabled: picker.currentIndex >= 0 && picker.count > 0
            onClicked: {
                workbench.setTrayPins(root.pins.concat([picker.currentValue]))
                Qt.callLater(() => list.positionViewAtEnd())
            }
        }
    }
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 6
        model: root.pins
        Basic.ScrollBar.vertical: Basic.ScrollBar {}
        Text {
            anchors.centerIn: parent
            visible: !list.count
            text: "从上方选择工具，固定到托盘菜单第一层"
            color: Theme.muted
        }
        delegate: Rectangle {
            id: row
            required property int index
            required property string modelData
            width: list.width - 12
            height: 54
            radius: 8
            color: grip.drag.active ? Theme.accentWash : Theme.panel
            border.color: grip.drag.active ? Theme.accent : Theme.line
            z: grip.drag.active ? 2 : 0
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                MouseArea {
                    id: grip
                    objectName: "trayGrip:" + row.modelData
                    implicitWidth: 30
                    implicitHeight: 44
                    cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                    drag.target: row
                    drag.axis: Drag.YAxis
                    drag.minimumY: 0
                    drag.maximumY: list.contentHeight - row.height
                    preventStealing: true
                    onCanceled: row.y = row.index * (row.height + list.spacing)
                    onReleased: {
                        const step = row.height + list.spacing
                        const dest = Math.max(0, Math.min(list.count - 1, Math.round(row.y / step)))
                        row.y = row.index * step
                        if (dest !== row.index) root.move(row.index, dest)
                    }
                    Icon { anchors.centerIn: parent; name: "grip-vertical"; tint: Theme.muted }
                }
                Text { text: row.index + 1; color: Theme.muted; Layout.preferredWidth: 24 }
                Text {
                    Layout.fillWidth: true
                    text: root.options.find(item => item.key === row.modelData)?.label || ""
                    textFormat: Text.PlainText
                    color: Theme.ink
                    elide: Text.ElideMiddle
                }
                WorkButton { objectName: "trayUp:" + row.modelData; text: "↑"; Accessible.name: "上移"; enabled: row.index > 0; onClicked: root.move(row.index, row.index - 1) }
                WorkButton { text: "↓"; Accessible.name: "下移"; enabled: row.index < list.count - 1; onClicked: root.move(row.index, row.index + 1) }
                WorkButton { text: "取消固定"; quiet: true; onClicked: workbench.setTrayPins(root.pins.filter(key => key !== row.modelData)) }
            }
        }
    }
}
