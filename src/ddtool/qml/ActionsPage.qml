import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

ColumnLayout {
    id: view
    property string selectedKey: ""
    property int filterMode: 0
    property bool grid: false
    signal runRequested(string key)
    property string selectedGroup: "u:"
    property var folded: ({})
    property var items: workbench.actionItems
    readonly property var selected: items.find(item => item.key === selectedKey) || null
    readonly property bool readOnly: selected !== null && selected.preset
    readonly property var filtered: workbench.actionTree.filter(item => {
        const query = search.text.trim().toLocaleLowerCase()
        if (filterMode || query || grid) {
            if (item.groupRow) return false
            if (filterMode === 1 && !workbench.favorites.includes(item.key)) return false
            if (filterMode === 2 && !item.schedule && !item.runOnStartup) return false
            return (item.name + " " + item.group + " " + item.shell).toLocaleLowerCase().includes(query)
        }
        let parent = item.parentKey
        const tree = workbench.actionTree
        while (parent) {
            if (folded[parent]) return false
            const node = tree.find(entry => entry.treeKey === parent)
            parent = node ? node.parentKey : ""
        }
        return true
    })
    spacing: 10

    readonly property var actionIcons: ({
        "ddtool:phone-screenshot": "smartphone",
        "ddtool:keep-awake": "power",
        "ddtool:postpone-lock": "activity",
        "ddtool:lock-now": "shield"
    })

    function select(key) { selectedKey = key }
    function edit(key, duplicate = false) {
        const item = items.find(a => a.key === key)
        if (item) editor.edit(item, item.menuPath, duplicate)
    }
    ActionEditor {
        id: editor
        onSaved: key => {
            view.resetFilter()
            view.select(key)
            const row = view.filtered.findIndex(a => a.key === key)
            if (row >= 0) list.positionViewAtIndex(row, ListView.Contain)
        }
    }
    Basic.Dialog {
        id: preview
        modal: true
        width: 460
        anchors.centerIn: Basic.Overlay.overlay
        padding: 20
        background: Rectangle { color: Theme.panel; radius: 12; border.color: Theme.line }
        contentItem: ColumnLayout {
            Text { Layout.fillWidth: true; text: view.selected?.name || ""; textFormat: Text.PlainText; font.pixelSize: 18; color: Theme.ink; elide: Text.ElideRight }
            Text { Layout.fillWidth: true; text: view.selected?.command || ""; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; maximumLineCount: 10; color: Theme.muted; font.family: Theme.mono }
            WorkButton { text: "关闭"; Layout.alignment: Qt.AlignRight; onClicked: preview.close() }
        }
    }
    function chooseRow(item) {
        if (item.groupRow) {
            selectedGroup = item.treeKey
            const state = Object.assign({}, folded)
            state[item.treeKey] = !state[item.treeKey]
            folded = state
        } else {
            selectedGroup = item.parentKey
            select(item.key)
        }
    }
    function groupEditor(operation, key, name) {
        groupDialog.operation = operation
        groupDialog.groupKey = key
        groupName.text = name
        groupDialog.open()
        groupName.forceActiveFocus()
    }
    function moveItem(sourceKey, targetKey, placement) {
        const result = workbench.moveTree(sourceKey, targetKey, placement)
        if (!result) return
        if (placement === "inside") {
            const state = Object.assign({}, folded)
            delete state[targetKey]
            folded = state
        }
        const moved = workbench.actionTree.find(item => item.treeKey === result)
        if (moved) selectedGroup = moved.groupRow ? moved.treeKey : moved.parentKey
        const index = filtered.findIndex(item => item.treeKey === result)
        if (index >= 0) list.positionViewAtIndex(index, ListView.Contain)

    }
    function canMoveInto(sourceKey, parentKey) {
        return sourceKey !== parentKey && !(sourceKey.startsWith("g:") && parentKey.startsWith(sourceKey + "/"))
    }
    function chooseDestination(sourceKey) {
        const source = workbench.actionTree.find(item => item.treeKey === sourceKey)
        if (!source) return
        moveDialog.sourceKey = sourceKey
        moveDialog.parentKey = source.parentKey
        destination.model = workbench.actionTree.filter(item => item.groupRow && !item.preset
            && view.canMoveInto(sourceKey, item.treeKey)).map(item => ({ key: item.treeKey, label: item.group || item.name }))
        destination.currentIndex = Math.max(0, destination.indexOfValue(source.parentKey))
        moveDialog.open()
        destination.forceActiveFocus()
    }
    function rowMenu(item, row) {
        if (item.groupRow) {
            if (item.preset) return
            groupMenu.itemData = item
            groupMenu.popup(row, row.width / 2, row.height)
        } else {
            select(item.key)
            actionMenu.popup(row, Math.max(0, row.width - actionMenu.width), row.height)
        }
    }
    function resetFilter() {
        grid = false
        filterMode = 0
        search.text = ""
    }
    function createAction() {
        editor.edit(null, selectedGroup.startsWith("g:") ? selectedGroup.slice(2) : "", false)
    }
    RowLayout {
        Repeater {
            model: ["全部", "收藏", "自动化"]
            WorkButton {
                required property int index
                required property string modelData
                text: modelData
                quiet: view.filterMode !== index
                enabled: view.filterMode !== index
                opacity: 1
                onClicked: view.filterMode = index
            }
        }
        Field { id: search; Layout.fillWidth: true; placeholderText: "筛选操作"; Accessible.name: "筛选操作" }
        WorkButton { text: "新建分组"; quiet: true; iconName: "folder-plus"; onClicked: view.groupEditor("create", "", "") }
        WorkButton { text: view.grid ? "列表" : "网格"; onClicked: view.grid = !view.grid }
    }
    GridView {
        id: tiles
        visible: view.grid
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        cellWidth: width / Math.max(1, Math.floor(width / 186))
        cellHeight: 102
        model: view.grid ? view.filtered : []
        delegate: Rectangle {
            required property var modelData
            width: tiles.cellWidth - 10
            height: tiles.cellHeight - 10
            color: Theme.panel
            radius: 10
            border.color: Theme.line
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                Text { Layout.fillWidth: true; text: modelData.name; textFormat: Text.PlainText; color: Theme.ink; elide: Text.ElideRight; font.pixelSize: 14 }
                RowLayout {
                    WorkButton { text: "运行"; enabled: !workbench.busy; onClicked: view.runRequested(modelData.key) }
                    WorkButton { text: "编辑"; quiet: true; onClicked: view.edit(modelData.key) }
                }
            }
        }
    }
    Item {
        visible: !view.grid
        Layout.fillWidth: true
        Layout.fillHeight: true


        Rectangle {
            anchors.fill: parent
            color: Theme.canvas
            ColumnLayout {
                anchors.fill: parent
                anchors.rightMargin: 6
                spacing: 10

                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                ListView {
                    id: list
                    objectName: "actionTreeList"
                    property string sourceKey: ""
                    property string targetKey: ""
                    property string placement: ""
                    property string dropHint: "拖到自定义分组或操作上"
                    property bool dragging: false
                    property point pressPoint
                    property point pointerPosition
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: view.filtered
                    clip: true
                    spacing: 3
                    Basic.ScrollBar.vertical: Basic.ScrollBar { }

                    function rowAt(point) {
                        return itemAt(contentX + point.x, contentY + point.y)
                    }
                    function updateTarget() {
                        targetKey = ""
                        placement = ""
                        dropHint = "松手可取消 · Esc 取消"
                        const point = pointerPosition
                        if (point.x < 0 || point.x >= width || point.y < 0 || point.y >= height) return
                        const row = rowAt(point) || rowAt(Qt.point(point.x, point.y + spacing))
                            || rowAt(Qt.point(point.x, point.y - spacing))
                        if (!row || row.modelData.preset || row.modelData.treeKey === sourceKey) return
                        const item = row.modelData
                        const fraction = mapToItem(row, point.x, point.y).y / row.height
                        const position = item.treeKey === "u:" ? "inside" : item.groupRow
                            ? (fraction < 0.25 ? "before" : fraction > 0.75 ? "after" : "inside")
                            : (fraction < 0.5 ? "before" : "after")
                        if (!view.canMoveInto(sourceKey, position === "inside" ? item.treeKey : item.parentKey)) return
                        targetKey = item.treeKey
                        placement = position
                        dropHint = (position === "inside" ? "移入分组：" : position === "before" ? "插到前面：" : "插到后面：") + item.name
                    }
                    function clearDrag() {
                        sourceKey = ""
                        targetKey = ""
                        placement = ""
                        dragging = false
                    }
                    onModelChanged: clearDrag()

                    Shortcut { sequence: "Escape"; enabled: list.dragging; onActivated: list.clearDrag() }
                    Timer {
                        interval: 16
                        repeat: true
                        running: list.dragging
                        onTriggered: {
                            const point = list.pointerPosition
                            if (point.x < 0 || point.x >= list.width || point.y < 0 || point.y >= list.height) return
                            const edge = Math.min(list.height / 4, 46)
                            const speed = point.y < edge ? -(edge - point.y) : Math.max(0, point.y - (list.height - edge))
                            if (!speed) return
                            const next = Math.max(list.originY, Math.min(list.originY + Math.max(0, list.contentHeight - list.height), list.contentY + speed / 3))
                            if (next === list.contentY) return
                            list.contentY = next
                            list.updateTarget()
                        }
                    }
                    MouseArea {
                        id: dragHandle
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        width: 44
                        z: 3
                        enabled: !search.text.trim()
                        preventStealing: true
                        cursorShape: list.dragging ? Qt.ClosedHandCursor : overGrip ? Qt.OpenHandCursor : Qt.ArrowCursor
                        hoverEnabled: true
                        readonly property bool overGrip: {
                            const scrollPosition = list.contentY
                            return containsMouse && gripAt(mapToItem(list, mouseX, mouseY), scrollPosition)
                        }

                        function gripAt(point, scrollPosition) {
                            const row = list.itemAt(list.contentX + point.x, scrollPosition + point.y)
                            if (!row || !row.grip.visible) return false
                            const local = list.mapToItem(row.grip, point.x, point.y)
                            return local.x >= 0 && local.x < row.grip.width && local.y >= 0 && local.y < row.grip.height
                        }
                        onPressed: mouse => {
                            const point = mapToItem(list, mouse.x, mouse.y)
                            if ((workbench.mac && mouse.modifiers & Qt.MetaModifier) || !gripAt(point, list.contentY)) {
                                mouse.accepted = false
                                return
                            }
                            list.cancelFlick()
                            list.pressPoint = point
                            list.sourceKey = list.rowAt(point).modelData.treeKey
                        }
                        onPositionChanged: mouse => {
                            if (!pressed || !list.sourceKey) return
                            const point = mapToItem(list, mouse.x, mouse.y)
                            if (!list.dragging && Math.hypot(point.x - list.pressPoint.x, point.y - list.pressPoint.y) < 6) return
                            list.pointerPosition = point
                            list.updateTarget()
                            list.dragging = true
                        }
                        onReleased: mouse => {
                            if (list.dragging) {
                                list.pointerPosition = mapToItem(list, mouse.x, mouse.y)
                                list.updateTarget()
                                if (list.targetKey) Qt.callLater(view.moveItem, list.sourceKey, list.targetKey, list.placement)
                            }
                            list.clearDrag()
                        }
                        onCanceled: list.clearDrag()
                    }
                    delegate: Basic.ItemDelegate {
                        id: row
                        required property var modelData
                        readonly property alias grip: grip
                        readonly property string dropPosition: list.targetKey === modelData.treeKey ? list.placement : ""
                        objectName: "treeDrop:" + modelData.treeKey
                        width: list.width - 10
                        height: Theme.rowHeight
                        rightPadding: 8
                        opacity: list.dragging && list.sourceKey === modelData.treeKey ? 0.5 : 1
                        text: modelData.name
                        hoverEnabled: true
                        activeFocusOnTab: true
                        leftPadding: 8 + Math.min(modelData.depth, 7) * 13
                        onClicked: view.chooseRow(modelData)
                        onDoubleClicked: if (!modelData.groupRow) view.edit(modelData.key)
                        Keys.onSpacePressed: if (!modelData.groupRow) { view.select(modelData.key); preview.open() }
                        background: Rectangle {
                            radius: 6
                            color: row.dropPosition === "inside" ? Theme.accentWash : !row.modelData.groupRow && view.selectedKey === row.modelData.key ? Theme.accentWash : row.hovered ? Theme.hover : "transparent"
                            border.color: row.visualFocus || row.dropPosition === "inside" ? Theme.accent : "transparent"
                        }
                        contentItem: RowLayout {
                            spacing: 9
                            Icon {
                                size: 16
                                tint: row.modelData.groupRow ? Theme.muted : row.modelData.builtin ? Theme.accent : Theme.ink
                                name: row.modelData.groupRow ? (view.folded[row.modelData.treeKey] ? "chevron-right" : "chevron-down")
                                    : row.modelData.builtin ? (view.actionIcons[row.modelData.command] || "shield") : "terminal"
                            }
                            Text {
                                Layout.fillWidth: true
                                text: row.modelData.name
                                textFormat: Text.PlainText
                                color: row.modelData.groupRow ? Theme.muted : Theme.ink
                                elide: Text.ElideRight
                                font.pixelSize: row.modelData.groupRow ? 12 : 14
                                font.weight: row.modelData.groupRow ? Font.DemiBold : Font.Normal
                            }
                            Text {
                                visible: text.length > 0
                                text: row.modelData.hotkey ? workbench.hotkeyLabel(row.modelData.hotkey) : ""
                                color: Theme.muted
                                font.pixelSize: 12
                                Layout.maximumWidth: row.width * 0.32
                                elide: Text.ElideRight
                            }
                            Text {
                                visible: !row.modelData.groupRow && !!(row.modelData.runOnStartup || row.modelData.schedule)
                                text: "自动"
                                color: Theme.accent
                                font.pixelSize: 12
                            }
                            WorkButton {
                                visible: !row.modelData.groupRow
                                text: workbench.favorites.includes(row.modelData.key) ? "★" : "☆"
                                Accessible.name: "切换收藏"
                                quiet: true
                                onClicked: workbench.favorite(row.modelData.key)
                            }
                            WorkButton {
                                visible: !row.modelData.groupRow
                                text: "▶"
                                Accessible.name: "运行 " + row.modelData.name
                                quiet: true
                                enabled: !workbench.busy
                                onClicked: view.runRequested(row.modelData.key)
                            }
                            WorkButton {
                                visible: !row.modelData.groupRow || !row.modelData.preset
                                text: "•••"
                                quiet: true
                                Accessible.name: "更多操作"
                                onClicked: view.rowMenu(row.modelData, row)
                            }
                            Rectangle {
                                id: grip
                                objectName: "treeDrag:" + row.modelData.treeKey
                                Layout.preferredWidth: 24
                                opacity: row.hovered || dragHandle.overGrip ? 1 : 0
                                Layout.fillHeight: true
                                visible: !view.filterMode && !row.modelData.preset && row.modelData.treeKey !== "u:" && !search.text.trim()
                                color: row.hovered && dragHandle.overGrip ? Theme.hover : "transparent"
                                radius: 6
                                Icon { name: "grip-vertical"; tint: Theme.muted; anchors.centerIn: parent }
                            }
                        }
                        Rectangle {
                            visible: row.dropPosition === "before" || row.dropPosition === "after"
                            x: row.leftPadding
                            y: row.dropPosition === "before" ? 0 : row.height - height
                            width: row.width - x - 4
                            height: 3
                            radius: 1.5
                            color: Theme.accent
                        }
                        TapHandler {
                            acceptedButtons: Qt.RightButton
                            onTapped: view.rowMenu(row.modelData, row)
                        }
                        TapHandler {
                            enabled: workbench.mac
                            acceptedButtons: Qt.LeftButton
                            acceptedModifiers: Qt.MetaModifier
                            onTapped: view.rowMenu(row.modelData, row)
                        }
                        Keys.onPressed: event => {
                            if (event.key === Qt.Key_Menu || (event.key === Qt.Key_F10 && event.modifiers & Qt.ShiftModifier)) {
                                view.rowMenu(row.modelData, row)
                                event.accepted = true
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: list.count === 0
                        text: search.text ? "没有匹配的操作" : "还没有操作，点击上方新建。"
                        color: Theme.muted
                        font.pixelSize: 13
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: list.dragging ? list.dropHint : search.text.trim()
                        ? "搜索时可右键选择“移动到分组”。"
                        : "双击编辑 · 空格预览 · 拖动行尾手柄排序"
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: list.dragging && list.targetKey ? Theme.accent : Theme.muted
                    font.pixelSize: 12
                }
            }
        }

    }

    function askDelete() {
        deletion.actionKey = selectedKey
        deletion.message = "删除「" + selected.name + "」后，托盘中的入口也会移除。"
        deletion.open()
    }
    Prompt {
        id: deletion
        property string actionKey
        title: "删除快捷操作？"
        danger: true
        confirmText: "删除"
        onAccepted: workbench.deleteAction(actionKey)
    }
    Basic.Dialog {
        id: groupDialog
        property string operation
        property string groupKey
        anchors.centerIn: Basic.Overlay.overlay
        modal: true
        width: 340
        background: Rectangle { color: Theme.panel; border.color: Theme.line; radius: 10 }
        contentItem: ColumnLayout {
            Text { text: groupDialog.operation === "rename" ? "重命名分组" : "新建分组"; color: Theme.ink; font.pixelSize: 18 }
            Field { id: groupName; Layout.fillWidth: true; placeholderText: "分组名称"; onAccepted: saveGroup.clicked() }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WorkButton { text: "取消"; onClicked: groupDialog.close() }
                WorkButton {
                    id: saveGroup
                    text: "保存"
                    primary: true
                    onClicked: {
                        const result = workbench.editGroup(groupDialog.groupKey, groupName.text, groupDialog.operation)
                        if (result) { view.selectedGroup = result; groupDialog.close() }
                    }
                }
            }
        }
    }
    Basic.Dialog {
        id: moveDialog
        property string sourceKey
        property string parentKey
        anchors.centerIn: Basic.Overlay.overlay
        modal: true
        width: 340
        background: Rectangle { color: Theme.panel; border.color: Theme.line; radius: 10 }
        contentItem: ColumnLayout {
            Text { text: "移动到分组"; color: Theme.ink; font.pixelSize: 18 }
            Choice { id: destination; Layout.fillWidth: true; Accessible.name: "目标分组" }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WorkButton { text: "取消"; onClicked: moveDialog.close() }
                WorkButton {
                    text: "移动"
                    primary: true
                    enabled: destination.currentIndex >= 0 && destination.currentValue !== moveDialog.parentKey
                    onClicked: {
                        view.moveItem(moveDialog.sourceKey, destination.currentValue, "inside")
                        moveDialog.close()
                    }
                }
            }
        }
    }
    Basic.Menu {
        id: groupMenu
        property var itemData: null
        background: Rectangle { color: Theme.panel; border.color: Theme.line; radius: 8 }
        delegate: Basic.MenuItem {
            id: groupMenuItem
            contentItem: Text { text: groupMenuItem.text; color: Theme.ink; verticalAlignment: Text.AlignVCenter; opacity: groupMenuItem.enabled ? 1 : 0.38 }
            background: Rectangle { color: groupMenuItem.highlighted ? Theme.hover : "transparent"; radius: 4 }
        }
        Basic.Action { text: "新建子分组"; onTriggered: view.groupEditor("create", groupMenu.itemData.treeKey === "u:" ? "" : groupMenu.itemData.treeKey, "") }
        Basic.Action { text: "重命名"; enabled: groupMenu.itemData && groupMenu.itemData.treeKey !== "u:"; onTriggered: view.groupEditor("rename", groupMenu.itemData.treeKey, groupMenu.itemData.name) }
        Basic.Action { text: "移动到分组…"; enabled: groupMenu.itemData && groupMenu.itemData.treeKey !== "u:"; onTriggered: view.chooseDestination(groupMenu.itemData.treeKey) }
        Basic.Action { text: "删除空分组"; enabled: groupMenu.itemData && groupMenu.itemData.treeKey !== "u:"; onTriggered: workbench.editGroup(groupMenu.itemData.treeKey, "", "remove") }
    }
    Basic.Menu {
        id: actionMenu
        width: 166
        background: Rectangle { color: Theme.panel; border.color: Theme.line; radius: 8 }
        delegate: Basic.MenuItem {
            id: menuItem
            contentItem: Text { text: menuItem.text; color: Theme.ink; verticalAlignment: Text.AlignVCenter; opacity: menuItem.enabled ? 1 : 0.38 }
            background: Rectangle { color: menuItem.highlighted || menuItem.hovered ? Theme.hover : "transparent"; radius: 4 }
        }
        Basic.Action { text: "运行"; enabled: !workbench.busy; onTriggered: view.runRequested(view.selectedKey) }
        Basic.Action { text: "编辑"; onTriggered: view.edit(view.selectedKey) }
        Basic.Action { text: "复制为新操作"; enabled: !!view.selected && !view.selected.builtin; onTriggered: view.edit(view.selectedKey, true) }
        Basic.Action { text: workbench.favorites.includes(view.selectedKey) ? "取消收藏" : "收藏"; onTriggered: workbench.favorite(view.selectedKey) }
        Basic.Action { text: "移动到分组…"; enabled: !view.readOnly; onTriggered: view.chooseDestination("a:" + view.selectedKey) }
        Basic.Action { text: "上移"; enabled: !view.readOnly; onTriggered: workbench.moveAction(view.selectedKey, -1) }
        Basic.Action { text: "下移"; enabled: !view.readOnly; onTriggered: workbench.moveAction(view.selectedKey, 1) }
        Basic.Action { text: "删除"; enabled: !view.readOnly; onTriggered: view.askDelete() }
    }
}
