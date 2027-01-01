import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

ColumnLayout {
    id: view
    property string selectedKey: ""
    property int filterMode: workbench.layoutValue("libraryTab")
    property bool grid: workbench.layoutValue("libraryList") === 0
    property bool organizing: false
    property var checkedKeys: []
    property string scope: ""
    readonly property bool browsingTree: (organizing || !grid) && filterMode === 0 && !search.text.trim() && !scope
    property alias dragTarget: list.targetKey
    signal bindRequested(var item)
    onFilterModeChanged: workbench.saveLayoutValue("libraryTab", filterMode)
    onGridChanged: workbench.saveLayoutValue("libraryList", grid ? 0 : 1)
    onOrganizingChanged: {
        checkedKeys = []
        if (organizing) resetFilter()
    }
    function openGroup(key) {
        organizing = false
        resetFilter()
        selectedGroup = key
        scope = key
    }
    function activate(item) {
        if (item.groupRow) { chooseRow(item); return }
        select(item.key)
        if (organizing) {
            if (!item.preset) checkedKeys = checkedKeys.includes(item.key)
                ? checkedKeys.filter(k => k !== item.key) : checkedKeys.concat(item.key)
        } else requestRun(item)
    }
    function requestRun(item) {
        if (!item || workbench.busy || runConfirm.visible) return
        if (item.direct || item.command === "ddtool:lock-now") {
            runRequested(item.key)
        } else {
            runConfirm.target = item
            runConfirm.open()
        }
    }
    Prompt {
        id: runConfirm
        objectName: "toolRunConfirm"
        property var target: null
        title: "确认运行工具？"
        symbol: "terminal"
        message: target ? "将运行「" + target.name + "」" : ""
        confirmText: "确认运行"
        focus: true
        onAccepted: {
            const current = view.items.find(item => item.key === target.key)
            if (current && current.command === target.command && !workbench.busy)
                view.runRequested(current.key)
        }
        onClosed: target = null
    }
    signal runRequested(string key)
    property string selectedGroup: "u:"
    property var folded: ({})
    property var items: workbench.actionItems
    readonly property var selected: items.find(item => item.key === selectedKey) || null
    readonly property bool readOnly: selected !== null && selected.preset
    readonly property var filtered: {
        const query = search.text.trim().toLowerCase()
        const tree = workbench.actionTree
        const recent = workbench.recent.map(a => a.key)
        const favorites = workbench.favorites
        const rows = tree.filter(item => {
            if (!browsingTree) {
                if (item.groupRow) return false
                if (scope && (item.preset || !(item.parentKey === scope || item.parentKey.startsWith(scope + "/")))) return false
                if (filterMode === 1 && !favorites.includes(item.key)) return false
                if (filterMode === 2 && !recent.includes(item.key)) return false
                return !query || workbench.searchTerms(item.name, item.group + " " + item.shell).includes(query)
            }
            let parent = item.parentKey
            while (parent) {
                if (folded[parent]) return false
                const node = tree.find(entry => entry.treeKey === parent)
                parent = node ? node.parentKey : ""
            }
            return true
        })
        if (filterMode === 2) rows.sort((a,b) => recent.indexOf(a.key) - recent.indexOf(b.key))
        if (filterMode === 1) rows.sort((a,b) => favorites.indexOf(a.key) - favorites.indexOf(b.key))
        return rows
    }
    spacing: 12

    function select(key) { selectedKey = key }
    function edit(key, duplicate = false) {
        const item = items.find(a => a.key === key)
        if (item) editor.edit(item, item.menuPath, duplicate)
    }
    ActionEditor {
        id: editor
        onSaved: key => {
            view.resetFilter()
            view.organizing = false
            view.select(key)
            const row = view.filtered.findIndex(a => a.key === key)
            if (row >= 0) {
                if (view.grid) Qt.callLater(tiles.reveal, key)
                else list.positionViewAtIndex(row, ListView.Contain)
            }
        }
    }
    WorkDialog {
        id: preview
        width: Math.min(560, parent.width - 40)
        title: view.selected?.name || "命令预览"
        symbol: "terminal"
        onOpened: { copied.stop(); commandText.reset() }
        contentItem: ColumnLayout {
            spacing: 16
            DialogText {
                id: commandText
                text: view.selected?.command || ""
                code: true
                limit: Math.min(350, Math.max(80, preview.parent.height - 200))
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WorkButton {
                    text: copied.running ? "已复制" : "复制命令"
                    iconName: copied.running ? "check" : "copy"
                    onClicked: { workbench.copyToolResult(commandText.text); copied.restart() }
                    Timer { id: copied; interval: 1400 }
                }
                WorkButton { text: "关闭"; primary: true; onClicked: preview.close() }
            }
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
        scope = ""
        selectedGroup = "u:"
        filterMode = 0
        search.text = ""
    }
    function createAction() {
        editor.edit(null, selectedGroup.startsWith("g:") ? selectedGroup.slice(2) : "", false)
    }
    RowLayout {
        spacing: 9
        Rectangle {
            visible: !view.organizing
            color: Theme.rail
            radius: 10
            implicitHeight: 36
            implicitWidth: tabs.implicitWidth + 6
            Row {
                id: tabs
                anchors.centerIn: parent
                spacing: 2
                Repeater {
                    model: ["全部", "收藏", "最近使用"]
                    Basic.Button {
                        id: tab
                        required property int index
                        required property string modelData
                        readonly property bool selected: !view.scope && view.filterMode === index
                        text: modelData
                        width: index === 2 ? 82 : 58
                        height: 30
                        hoverEnabled: true
                        background: Rectangle {
                            radius: 8
                            color: tab.selected ? Theme.surface : tab.hovered ? Theme.hover : "transparent"
                            border.color: tab.visualFocus ? Theme.accent : tab.selected ? Theme.line : "transparent"
                        }
                        contentItem: Text {
                            text: tab.text
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            color: tab.selected ? Theme.ink : Theme.muted
                            font.pixelSize: 13
                            font.weight: tab.selected ? Font.DemiBold : Font.Normal
                        }
                        onClicked: { view.scope = ""; view.selectedGroup = "u:"; view.filterMode = index }
                    }
                }
            }
        }
        Item { Layout.fillWidth: true }
        WorkButton {
            visible: !search.visible
            iconName: "search"
            quiet: true
            Accessible.name: "筛选当前分组"
            onClicked: { search.expanded = true; search.forceActiveFocus() }
        }
        Field {
            id: search
            property bool expanded: false
            visible: expanded || text.length > 0
            onActiveFocusChanged: if (!activeFocus) expanded = false
            Keys.onEscapePressed: { clear(); expanded = false }
            Layout.preferredWidth: 208
            Layout.minimumWidth: 110
            placeholderText: "筛选当前视图"
            Accessible.name: "筛选工具"
            leftPadding: 33
            Icon { name: "search"; x: 11; size: 14; tint: Theme.muted; anchors.verticalCenter: parent.verticalCenter }
        }
        WorkButton { visible: view.organizing && view.checkedKeys.length > 0; text: "删除选中 (" + view.checkedKeys.length + ")"; danger: true; onClicked: bulkConfirm.open() }
        WorkButton { visible: view.organizing; text: "新建分组"; quiet: true; iconName: "folder-plus"; onClicked: view.groupEditor("create", "", "") }
        WorkButton { text: view.organizing ? "完成" : "整理"; primary: view.organizing; onClicked: view.organizing = !view.organizing }
        WorkButton { visible: !view.organizing; iconName: view.grid ? "rows" : "library"; text: view.grid ? "列表" : "网格"; onClicked: view.grid = !view.grid }
        WorkButton {
            visible: !view.organizing
            objectName: "newAction"
            iconName: "plus"
            text: "新建"
            primary: true
            onClicked: view.createAction()
        }
    }
    Prompt {
        id: bulkConfirm
        title: "删除选中的操作？"
        danger: true
        message: "将移除 " + view.checkedKeys.length + " 个操作及其自动运行设置。"
        confirmText: "删除"
        onAccepted: { workbench.deleteMany(view.checkedKeys); view.checkedKeys = [] }
    }
    RowLayout {
        visible: !!view.scope
        Text { text: view.scope.slice(2); textFormat: Text.PlainText; color: Theme.ink; font.pixelSize: 16; font.weight: Font.DemiBold }
        WorkButton { text: "返回全部"; quiet: true; onClicked: view.resetFilter() }
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 46
        color: Theme.accentWash
        radius: 10
        visible: workbench.powerActive || workbench.mirroring || workbench.sharing
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 13
            anchors.rightMargin: 6
            Rectangle { width: 7; height: 7; radius: 4; color: Theme.accent }
            Text { Layout.fillWidth: true; text: workbench.powerActive ? workbench.powerStatus : "正在运行"; color: Theme.accent; elide: Text.ElideRight }
            WorkButton { visible: workbench.powerActive; text: "停止防睡眠"; onClicked: workbench.stopPower() }
            WorkButton { visible: workbench.mirroring; text: "停止镜像"; onClicked: workbench.runDevice("stop-mirror") }
            WorkButton { visible: workbench.sharing; text: "停止共享"; onClicked: workbench.runDevice("stop-network") }
        }
    }
    GroupedGrid {
        id: tiles
        visible: view.grid && !view.organizing
        Layout.fillWidth: true
        Layout.fillHeight: true
        rows: visible ? view.filtered : []
        emptyLabel: search.text ? "未找到匹配的工具" : view.filterMode === 1 ? "在工具菜单中选择「收藏」即可添加" : "这里还没有工具"
        onActivate: item => view.activate(item)
        onShowMenu: (item, tile) => view.rowMenu(item, tile)
        onPreview: item => { view.select(item.key); preview.open() }
    }
    Item {
        visible: !view.grid || view.organizing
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
                    spacing: 4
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
                        enabled: view.organizing && !search.text.trim()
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
                        height: modelData.groupRow ? (Theme.compact ? 32 : 36) : (Theme.compact ? 42 : 50)
                        rightPadding: 8
                        opacity: list.dragging && list.sourceKey === modelData.treeKey ? 0.5 : 1
                        text: modelData.name
                        hoverEnabled: true
                        activeFocusOnTab: true
                        leftPadding: 8 + (view.browsingTree ? Math.min(modelData.depth, 7) * 14 : 0)
                        onClicked: view.activate(modelData)
                        Keys.onReturnPressed: view.activate(modelData)
                        Keys.onSpacePressed: if (!modelData.groupRow) { view.select(modelData.key); preview.open() }
                        background: Rectangle {
                            radius: 10
                            color: row.dropPosition === "inside" ? Theme.accentWash : !row.modelData.groupRow && (view.organizing ? view.checkedKeys.includes(row.modelData.key) : view.selectedKey === row.modelData.key) ? Theme.accentWash : row.hovered ? Theme.hover : "transparent"
                            border.color: row.visualFocus || row.dropPosition === "inside" ? Theme.accent : "transparent"
                        }
                        contentItem: RowLayout {
                            spacing: 10
                            Icon {
                                visible: row.modelData.groupRow
                                size: 15
                                tint: Theme.muted
                                name: view.folded[row.modelData.treeKey] ? "chevron-right" : "chevron-down"
                            }
                            LetterMark {
                                visible: !row.modelData.groupRow
                                size: Theme.compact ? 28 : 32
                                name: row.modelData.name
                                toneKey: row.modelData.key
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Text {
                                    Layout.fillWidth: true
                                    text: row.modelData.name
                                    textFormat: Text.PlainText
                                    color: row.modelData.groupRow ? Theme.muted : Theme.ink
                                    elide: Text.ElideRight
                                    font.pixelSize: row.modelData.groupRow ? 12 : 14
                                    font.weight: row.modelData.groupRow ? Font.DemiBold : Font.Medium
                                }
                                Text {
                                    visible: !row.modelData.groupRow && !view.organizing && !view.browsingTree
                                    Layout.fillWidth: true
                                    text: row.modelData.group || ""
                                    textFormat: Text.PlainText
                                    color: Theme.muted
                                    elide: Text.ElideRight
                                    font.pixelSize: 11
                                }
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
                                visible: !row.modelData.groupRow && !!(row.modelData.runOnStartup || row.modelData.schedule || row.modelData.events?.length)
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
                                text: "编辑"
                                Accessible.name: "编辑 " + row.modelData.name
                                quiet: true
                                enabled: !workbench.busy
                                onClicked: view.edit(row.modelData.key)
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
                                opacity: row.hovered || dragHandle.overGrip ? 1 : 0.6
                                Layout.fillHeight: true
                                visible: view.organizing && !row.modelData.preset && row.modelData.treeKey !== "u:" && !search.text.trim()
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
                    text: list.dragging ? list.dropHint : view.organizing ? "点击选中 · 拖动行尾手柄排序或移入分组" : search.text.trim()
                        ? "搜索时可右键选择“移动到分组”。"
                        : "单击确认后运行 · 空格预览 · 右键管理"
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
    WorkDialog {
        id: groupDialog
        property string operation
        property string groupKey
        title: operation === "rename" ? "重命名分组" : "新建分组"
        symbol: "folder-plus"
        width: Math.min(400, parent.width - 40)
        contentItem: ColumnLayout {
            spacing: 16
            Field { id: groupName; Layout.fillWidth: true; placeholderText: "分组名称"; onAccepted: if (saveGroup.enabled) saveGroup.clicked() }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WorkButton { text: "取消"; onClicked: groupDialog.close() }
                WorkButton {
                    id: saveGroup
                    enabled: !!groupName.text.trim()
                    text: "保存"
                    primary: true
                    onClicked: {
                        const result = workbench.editGroup(groupDialog.groupKey, groupName.text, groupDialog.operation)
                        if (result) { view.selectedGroup = result; if (view.scope === groupDialog.groupKey) view.scope = result; groupDialog.close() }
                    }
                }
            }
        }
    }
    WorkDialog {
        id: moveDialog
        property string sourceKey
        property string parentKey
        title: "移动到分组"
        symbol: "folder"
        width: Math.min(400, parent.width - 40)
        contentItem: ColumnLayout {
            spacing: 16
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
        padding: 5
        margins: 12
        id: groupMenu
        property var itemData: null
        background: FloatingPanel { radius: 9 }
        delegate: Basic.MenuItem {
            id: groupMenuItem
            contentItem: Text { text: groupMenuItem.text; color: Theme.ink; verticalAlignment: Text.AlignVCenter; opacity: groupMenuItem.enabled ? 1 : 0.38 }
            background: Rectangle { color: groupMenuItem.highlighted ? Theme.hover : "transparent"; radius: 4 }
        }
        Basic.Action { text: "新建子分组"; onTriggered: view.groupEditor("create", groupMenu.itemData.treeKey === "u:" ? "" : groupMenu.itemData.treeKey, "") }
        Basic.Action { text: "重命名"; enabled: groupMenu.itemData && groupMenu.itemData.treeKey !== "u:"; onTriggered: view.groupEditor("rename", groupMenu.itemData.treeKey, groupMenu.itemData.name) }
        Basic.Action { text: "移动到分组…"; enabled: groupMenu.itemData && groupMenu.itemData.treeKey !== "u:"; onTriggered: view.chooseDestination(groupMenu.itemData.treeKey) }
        Basic.Action { text: "删除空分组"; enabled: groupMenu.itemData && groupMenu.itemData.treeKey !== "u:"; onTriggered: { if (workbench.editGroup(groupMenu.itemData.treeKey, "", "remove")) view.resetFilter() } }
    }
    Basic.Menu {
        padding: 5
        margins: 12
        id: actionMenu
        width: 166
        background: FloatingPanel { radius: 9 }
        delegate: Basic.MenuItem {
            id: menuItem
            contentItem: Text { text: menuItem.text; color: Theme.ink; verticalAlignment: Text.AlignVCenter; opacity: menuItem.enabled ? 1 : 0.38 }
            background: Rectangle { color: menuItem.highlighted || menuItem.hovered ? Theme.hover : "transparent"; radius: 4 }
        }
        Basic.Action { text: "设置快捷键"; onTriggered: view.bindRequested(view.selected) }
        Basic.Action { text: "运行"; enabled: !workbench.busy && !view.organizing; onTriggered: view.requestRun(view.selected) }
        Basic.Action { text: "编辑"; onTriggered: view.edit(view.selectedKey) }
        Basic.Action { text: "复制为新操作"; enabled: !!view.selected && !view.selected.builtin; onTriggered: view.edit(view.selectedKey, true) }
        Basic.Action { text: workbench.favorites.includes(view.selectedKey) ? "取消收藏" : "收藏"; onTriggered: workbench.favorite(view.selectedKey) }
        Basic.Action { text: "移动到分组…"; enabled: !view.readOnly; onTriggered: view.chooseDestination("a:" + view.selectedKey) }
        Basic.Action { text: "上移"; enabled: !view.readOnly; onTriggered: workbench.moveAction(view.selectedKey, -1) }
        Basic.Action { text: "下移"; enabled: !view.readOnly; onTriggered: workbench.moveAction(view.selectedKey, 1) }
        Basic.Action { text: "删除"; enabled: !view.readOnly; onTriggered: view.askDelete() }
    }
}
