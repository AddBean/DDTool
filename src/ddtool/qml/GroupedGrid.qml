import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

ListView {
    id: grid
    property var rows: []
    property var folded: ({})
    property string emptyLabel
    signal activate(var item)
    signal showMenu(var item, var tile)
    signal preview(var item)
    readonly property int columns: Math.max(1, Math.floor((width + 2) / (Theme.compact ? 176 : 198)))
    readonly property int unit: Math.floor((width - 4) / columns)
    readonly property int cardHeight: Theme.compact ? 58 : 70
    property string captureMessage: ""
    property bool captureFailed: false
    Timer { id: clearCapture; interval: 3500; onTriggered: grid.captureMessage = "" }
    Connections {
        target: workbench
        function onScreenshotStatus(message, failed) {
            grid.captureMessage = message
            grid.captureFailed = failed
            clearCapture.stop()
            if (!workbench.busy) clearCapture.restart()
        }
        function onBusyChanged() {
            if (!workbench.busy && grid.captureMessage) clearCapture.restart()
        }
    }
    function description(item) {
        if (item.command === "ddtool:keep-awake") return workbench.powerActive ? workbench.powerStatus : "设置保持唤醒时长"
        if (item.command === "ddtool:phone-screenshot") return grid.captureMessage || "截屏并复制到剪贴板"
        if (item.command === "ddtool:lock-now") return "确认后锁定电脑"
        if (item.scheduleLabel) return item.scheduleLabel
        if (item.eventLabel) return item.eventLabel
        if (item.runOnStartup) return "应用启动时运行"
        if (item.direct) return "点击直接打开"
        return item.builtin ? "确认后执行" : item.shell + " · 需确认"
    }
    function reveal(key) {
        const containsKey = group => group.tools.some(item => item.key === key)
        const index = model.findIndex(line => line.some(containsKey))
        if (index < 0) return
        const state = Object.assign({}, folded)
        delete state[model[index].find(containsKey).id]
        folded = state
        positionViewAtIndex(index, ListView.Contain)
    }
    model: {
        const groups = new Map()
        for (const item of rows) {
            if (item.groupRow) continue
            const name = item.preset ? item.group : item.menuPath || "未分组"
            const id = item.parentKey
            if (!groups.has(id)) groups.set(id, {id:id, name:name, tools:[]})
            groups.get(id).tools.push(item)
        }
        // Keep adjacent small groups on one line without splitting a group between lines.
        const lines = []
        let used = columns
        for (const group of groups.values()) {
            if (used + group.tools.length > columns) {
                lines.push([])
                used = 0
            }
            lines[lines.length - 1].push(group)
            used += group.tools.length
        }
        return lines
    }
    spacing: 16
    clip: true
    Basic.ScrollBar.vertical: Basic.ScrollBar {}
    Text { anchors.centerIn: parent; visible: !grid.count; text: grid.emptyLabel; color: Theme.muted }
    delegate: Row {
        id: line
        required property var modelData
        spacing: 18
        Repeater {
            model: line.modelData
            delegate: ToolSection {}
        }
    }
    component ToolSection: Column {
        id: section
        required property var modelData
        width: Math.min(modelData.tools.length, grid.columns) * grid.unit - 18
        spacing: 8
        Basic.Button {
            width: parent.width
            height: 28
            padding: 0
            text: section.modelData.name
            objectName: "toolGroup:" + section.modelData.id
            background: null
            onClicked: {
                const state = Object.assign({}, grid.folded)
                state[section.modelData.id] = !state[section.modelData.id]
                grid.folded = state
            }
            contentItem: RowLayout {
                spacing: 7
                Icon { name: grid.folded[section.modelData.id] ? "chevron-right" : "chevron-down"; size: 14; tint: Theme.muted }
                Text { text: section.modelData.name; textFormat: Text.PlainText; Layout.maximumWidth: section.width - 70; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: 12; font.weight: Font.DemiBold; font.letterSpacing: 0.3 }
                GroupCount { text: section.modelData.tools.length }
                Rectangle { Layout.fillWidth: true; Layout.leftMargin: 8; implicitHeight: 1; color: Theme.line }
            }
        }
        Grid {
            columns: Math.min(section.modelData.tools.length, grid.columns)
            spacing: 10
            visible: !grid.folded[section.modelData.id]
            Repeater {
                model: section.modelData.tools
                Basic.ItemDelegate {
                    id: tile
                    required property var modelData
                    readonly property bool feedback: modelData.command === "ddtool:phone-screenshot" && grid.captureMessage !== ""
                    readonly property bool favorite: workbench.favorites.includes(modelData.key)
                    readonly property string hotkey: workbench.hotkeyLabel(modelData.hotkey)
                    width: Math.floor((section.width + 10) / Math.min(section.modelData.tools.length, grid.columns)) - 10
                    height: grid.cardHeight
                    padding: 0
                    hoverEnabled: true
                    objectName: "toolTile:" + modelData.key
                    Accessible.name: modelData.name
                    onClicked: grid.activate(modelData)
                    Keys.onReturnPressed: grid.activate(modelData)
                    Keys.onSpacePressed: grid.preview(modelData)
                    TapHandler { acceptedButtons: Qt.RightButton; onTapped: grid.showMenu(tile.modelData, tile) }
                    Basic.ToolTip.visible: hovered && (label.truncated || detail.truncated)
                    Basic.ToolTip.delay: 500
                    Basic.ToolTip.text: modelData.name
                    background: Rectangle {
                        radius: 14
                        color: tile.down ? Theme.accentWash : tile.hovered ? Theme.hover : Theme.surface
                        Behavior on color { ColorAnimation { duration: 110 } }
                        border.color: tile.visualFocus ? Theme.accent : tile.hovered ? Qt.tint(Theme.line, Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.45)) : Theme.line
                        Behavior on border.color { ColorAnimation { duration: 130 } }
                    }
                    contentItem: Item {
                        LetterMark {
                            id: badge
                            x: 12
                            anchors.verticalCenter: parent.verticalCenter
                            size: Theme.compact ? 32 : 36
                            name: tile.modelData.name
                            toneKey: tile.modelData.key
                        }
                        Text {
                            id: label
                            anchors.left: badge.right
                            anchors.leftMargin: 11
                            anchors.right: parent.right
                            anchors.rightMargin: tile.hovered || tile.visualFocus || tile.favorite ? 58 : 12
                            anchors.top: parent.top
                            anchors.topMargin: Theme.compact ? 11 : 14
                            text: tile.modelData.name
                            textFormat: Text.PlainText
                            color: Theme.ink
                            font.pixelSize: 13
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        Text {
                            id: detail
                            anchors.left: label.left
                            anchors.right: parent.right
                            anchors.rightMargin: 12
                            anchors.top: label.bottom
                            anchors.topMargin: 3
                            text: tile.feedback ? grid.captureMessage : (tile.hotkey ? tile.hotkey + "  ·  " : "") + grid.description(tile.modelData)
                            textFormat: Text.PlainText
                            font.pixelSize: 11
                            color: tile.feedback ? (grid.captureFailed ? Theme.error : Theme.accent) : Theme.muted
                            elide: Text.ElideRight
                        }
                        WorkButton {
                            anchors.right: parent.right; anchors.rightMargin: 30; y: 6
                            width: 26; height: 26; quiet: true
                            opacity: tile.favorite || hovered || tile.hovered || visualFocus ? 1 : 0
                            text: tile.favorite ? "★" : "☆"
                            Accessible.name: tile.favorite ? "取消收藏" : "收藏"
                            onClicked: workbench.favorite(tile.modelData.key)
                        }
                        WorkButton {
                            anchors.right: parent.right; anchors.rightMargin: 4; y: 5
                            width: 28; height: 28; iconName: "more"; quiet: true
                            opacity: hovered || tile.hovered || visualFocus ? 1 : 0.42
                            Accessible.name: "更多操作"
                            onClicked: grid.showMenu(tile.modelData, tile)
                        }
                    }
                }
            }
        }
    }
}
