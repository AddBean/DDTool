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
    readonly property int columns: Math.max(1, Math.floor((width + 2) / (Theme.compact ? 144 : 160)))
    readonly property int unit: Math.floor((width - 4) / columns)
    readonly property int cardHeight: Theme.compact ? 62 : 76
    readonly property var designs: ({
        "phone-screenshot": ["smartphone", "#167b69"], "lock-now": ["lock", "#6262ba"],
        "postpone-lock": ["clock", "#b96b28"], "keep-awake": ["power", "#148663"],
        "ifconfig": ["globe", "#2e70bd"], "ipconfig": ["globe", "#2e70bd"],
        "netstat": ["activity", "#565dbb"], "ncpa": ["settings", "#53718e"],
        "flushdns": ["refresh", "#0c8294"], "network-settings": ["settings", "#53718e"],
        "hosts": ["file", "#ae6630"], "activity-monitor": ["activity", "#16816c"],
        "taskmgr": ["activity", "#16816c"], "explorer": ["folder", "#b97620"],
        "terminal": ["terminal", "#44536b"], "powershell": ["terminal", "#305db1"]
    })
    function design(item) {
        if (!item.preset) return [item.command.startsWith("open ") ? "folder" : "terminal", "#367569"]
        return designs[item.key.slice(7).replace(/-macos$/, "")] || ["wrench", "#536b88"]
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
    spacing: 13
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
        spacing: 5
        Basic.Button {
            width: parent.width
            height: 31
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
                Icon { name: grid.folded[section.modelData.id] ? "chevron-right" : "chevron-down"; size: 15; tint: Theme.muted }
                Text { text: section.modelData.name; textFormat: Text.PlainText; Layout.maximumWidth: section.width - 70; elide: Text.ElideRight; color: Theme.ink; font.pixelSize: 14; font.weight: Font.DemiBold }
                Text { text: section.modelData.tools.length; color: Theme.muted; font.pixelSize: 12 }
                Rectangle { Layout.fillWidth: true; Layout.leftMargin: 6; implicitHeight: 1; color: Theme.line }
            }
        }
        Grid {
            columns: Math.min(section.modelData.tools.length, grid.columns)
            spacing: 9
            visible: !grid.folded[section.modelData.id]
            Repeater {
                model: section.modelData.tools
                Basic.ItemDelegate {
                    id: tile
                    required property var modelData
                    readonly property var styleInfo: grid.design(modelData)
                    readonly property bool favorite: workbench.favorites.includes(modelData.key)
                    width: Math.floor((section.width + 9) / Math.min(section.modelData.tools.length, grid.columns)) - 9
                    height: grid.cardHeight
                    padding: 0
                    hoverEnabled: true
                    objectName: "toolTile:" + modelData.key
                    Accessible.name: modelData.name
                    onClicked: grid.activate(modelData)
                    Keys.onReturnPressed: grid.activate(modelData)
                    Keys.onSpacePressed: grid.preview(modelData)
                    TapHandler { acceptedButtons: Qt.RightButton; onTapped: grid.showMenu(tile.modelData, tile) }
                    Basic.ToolTip.visible: hovered && label.truncated
                    Basic.ToolTip.delay: 500
                    Basic.ToolTip.text: modelData.name
                    background: Rectangle {
                        radius: 12
                        color: tile.down ? Theme.accentWash : Theme.surface
                        border.color: tile.visualFocus ? Theme.accent : tile.hovered ? Qt.tint(Theme.line, Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.5)) : Theme.line
                        Behavior on border.color { ColorAnimation { duration: 130 } }
                    }
                    contentItem: Item {
                        Rectangle {
                            x: 11; y: 10; width: 26; height: 26; radius: 8
                            color: tile.styleInfo[1]
                            Icon { anchors.centerIn: parent; name: tile.styleInfo[0]; tint: "white"; size: 16 }
                        }
                        Text {
                            x: 44; y: 15; width: Math.max(0, parent.width - 76)
                            text: workbench.hotkeyLabel(tile.modelData.hotkey)
                            font.pixelSize: 11; color: Theme.muted; elide: Text.ElideRight
                        }
                        Text {
                            id: label
                            anchors.left: parent.left
                            anchors.leftMargin: 11
                            anchors.bottom: parent.bottom
                            anchors.bottomMargin: Theme.compact ? 6 : 10
                            width: parent.width - (tile.favorite ? 38 : 20)
                            text: tile.modelData.name
                            textFormat: Text.PlainText
                            color: Theme.ink
                            font.pixelSize: 13
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        Text { visible: tile.favorite; text: "★"; color: Theme.dark ? "#f3bd5b" : "#b5730b"; font.pixelSize: 13; anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: label.verticalCenter }
                        WorkButton {
                            anchors.right: parent.right; anchors.rightMargin: 4; y: 6
                            width: 30; height: 30; iconName: "more"; quiet: true
                            opacity: hovered || tile.hovered || visualFocus ? 1 : 0.55
                            Accessible.name: "更多操作"
                            onClicked: grid.showMenu(tile.modelData, tile)
                        }
                    }
                }
            }
        }
    }
}
