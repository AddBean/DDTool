pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

Basic.Popup {
    id: dialog
    required property var store
    readonly property var dataModel: store.state
    readonly property var states: dataModel.statuses
    readonly property var filters: states.concat(["全部"]).map(s => ({
        key: s, label: s + " " + dataModel.rows.filter(r => s === "全部" || r.status === s).length
    }))
    property int filterIndex: 0
    property var selected: []
    property bool full: false
    property bool previewing: false
    readonly property bool narrow: availableWidth < 570
    readonly property bool shortView: availableHeight < 340
    readonly property var rows: dataModel.rows.filter(r => filterIndex === states.length || r.status === states[filterIndex])
    property var collapsed: []
    property string locatedKey: ""
    property var hoveredRow: null
    readonly property var visibleRows: rows.filter((r, i) =>
        !collapsed.includes(r.group) || !i || rows[i-1].group !== r.group)
    readonly property var targets: rows.filter(r => selected.length ? selected.includes(r.key) : r.status === states[0])
    readonly property var keys: targets.map(r => r.key)
    readonly property int total: keys.length
    function toggleKeys(ids) {
        selected = ids.every(k => selected.includes(k))
            ? selected.filter(k => !ids.includes(k))
            : selected.concat(ids.filter(k => !selected.includes(k)))
    }
    function locate(key) {
        if (!rows.some(r => r.key === key))
            setFilter(states.length)
        const row = rows.find(r => r.key === key)
        if (!row) return
        collapsed = collapsed.filter(g => g !== row.group)
        locatedKey = key
        highlight.restart()
        Qt.callLater(() => list.positionViewAtIndex(visibleRows.findIndex(r => r.key === key), ListView.Center))
    }
    Timer { id: highlight; interval: 2200; onTriggered: dialog.locatedKey = "" }
    readonly property string currentApp: dataModel.app
    function reset() {
        collapsed = []
        selected = []
        previewing = false
        filterIndex = 0
        full = false
    }
    function setFilter(i) {
        selected = []
        collapsed = []
        filterIndex = i
        list.positionViewAtBeginning()
    }
    function update(keys, status) {
        store.setStatus(keys, status)
        selected = []
    }
    onCurrentAppChanged: reset()
    onAboutToShow: reset()
    parent: Basic.Overlay.overlay
    // Use coordinates, not a center anchor, so Qt can keep a separate popup on screen.
    x: Math.round((parent.Window.width - width) / 2)
    y: Math.round((parent.Window.height - height) / 2)
    popupType: parent.Window.width < 292 || parent.Window.height < 260 ? Basic.Popup.Window : Basic.Popup.Item
    width: Math.max(280, Math.min(680, parent.Window.width - 12))
    height: Math.max(248, Math.min(600, parent.Window.height - 12))
    modal: true; focus: true; padding: width < 350 || height < 340 ? 6 : width < 530 ? 10 : 18
    background: FloatingPanel { radius: 14 }

    AnnotationPreview { id: screenshot; parent: dialog.contentItem; store: dialog.store; onLocated: key => dialog.locate(key) }
    FolderDialog {
        id: pickProjectDir
        property bool runAfterPick: false
        title: "选择项目代码目录"
        onAccepted: {
            dialog.store.setProjectDir(selectedFolder.toString())
            if (runAfterPick) {
                runAfterPick = false
                fixDialog.launch()
            }
        }
        onRejected: runAfterPick = false
    }
    Basic.Popup {
        id: fixDialog
        property string serial: ""
        property var taskKeys: []
        property string project: ""
        property string selectedAgent: ""
        property string error: ""
        function pickDefaultAgent() {
            const list = dialog.dataModel.agents || []
            const last = dialog.dataModel.lastAgent || ""
            if (last && list.some(a => a.name === last && a.installed))
                return last
            const first = list.find(a => a.installed)
            return first ? first.name : ""
        }
        function openDialog() {
            dialog.store.refreshAgents()
            selectedAgent = pickDefaultAgent()
            project = dialog.currentApp
            taskKeys = dialog.keys
            serial = dialog.targets.every(r => r.platform === "android") ? dialog.dataModel.installSerial : ""
            install.checked = !!serial && dialog.dataModel.installAfterFix
            error = ""
            open()
        }
        function launch() {
            error = ""
            if (project !== dialog.currentApp || !taskKeys.length ||
                    taskKeys.length !== dialog.total || !taskKeys.every(k => dialog.keys.includes(k))) {
                error = "标注范围已变化，请重新打开一键修复"
                return
            }
            if (!selectedAgent) {
                error = "未检测到已安装的 Agent，请先安装 Claude Code、Codex 或 Cursor CLI"
                return
            }
            if (!dialog.dataModel.projectDir) {
                pickProjectDir.runAfterPick = true
                pickProjectDir.open()
                return
            }
            if (dialog.store.fixWithAgent(selectedAgent, taskKeys, dialog.full, install.checked ? serial : "")) {
                close()
                dialog.close()
            } else {
                error = dialog.store.state.message
            }
        }
        parent: dialog.contentItem
        anchors.centerIn: parent
        width: Math.min(dialog.width, 440)
        height: Math.min(dialog.height, fixForm.implicitHeight + 28)
        modal: true; focus: true; padding: 14
        closePolicy: Basic.Popup.CloseOnEscape | Basic.Popup.CloseOnPressOutside
        background: FloatingPanel {}
        contentItem: Basic.ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                id: fixForm
                width: fixDialog.availableWidth - 10
                spacing: 8
                Text {
                    text: "一键修复 · " + fixDialog.taskKeys.length + " 条标注"
                    color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold
                }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "选择 Agent（自动配置豆荚 MCP）"; color: Theme.muted; font.pixelSize: 12 }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 6
                    Repeater {
                        model: dialog.dataModel.agents || []
                        delegate: Rectangle {
                            id: agentRow
                            required property var modelData
                            readonly property bool chosen: fixDialog.selectedAgent === modelData.name
                            Layout.fillWidth: true; implicitHeight: 36; radius: 8
                            color: chosen ? Theme.accentWash : Theme.inset
                            border.color: chosen ? Theme.accent : Theme.line
                            opacity: modelData.installed ? 1 : 0.5
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                                Text {
                                    text: agentRow.modelData.name
                                    color: Theme.ink; font.pixelSize: 13; font.weight: agentRow.chosen ? Font.DemiBold : Font.Normal
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: agentRow.modelData.installed ? (agentRow.chosen ? "已选" : "可用") : "未安装"
                                    color: agentRow.chosen ? Theme.accent : Theme.muted; font.pixelSize: 12
                                }
                            }
                            MouseArea {
                                anchors.fill: parent
                                enabled: agentRow.modelData.installed
                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: fixDialog.selectedAgent = agentRow.modelData.name
                            }
                        }
                    }
                }
                Text { Layout.fillWidth: true; elide: Text.ElideMiddle; text: "项目代码目录（" + (dialog.currentApp || "当前项目") + "）"; color: Theme.muted; font.pixelSize: 12 }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: 34; radius: 7
                        color: Theme.inset; border.color: Theme.line
                        Text {
                            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                            verticalAlignment: Text.AlignVCenter; elide: Text.ElideMiddle
                            text: dialog.dataModel.projectDir || "未设置（点击开始修复时选择）"
                            color: dialog.dataModel.projectDir ? Theme.ink : Theme.muted; font.pixelSize: 12
                        }
                    }
                    WorkButton {
                        text: dialog.dataModel.projectDir ? "更改" : "选择"
                        quiet: true
                        onClicked: { pickProjectDir.runAfterPick = false; pickProjectDir.open() }
                    }
                }
                Basic.Switch {
                    id: install
                    Layout.fillWidth: true
                    padding: 0
                    indicator: Rectangle {
                        width: 34; height: 20; radius: 10
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        color: install.checked ? Theme.accent : Theme.line
                        border.color: install.visualFocus ? Theme.accent : "transparent"
                        Rectangle {
                            width: 14; height: 14; radius: 7
                            x: install.checked ? 17 : 3; y: 3
                            color: install.checked ? Theme.accentInk : Theme.muted
                        }
                    }
                    contentItem: Text {
                        text: install.text; color: Theme.ink; font.pixelSize: 13
                        verticalAlignment: Text.AlignVCenter
                    }
                    objectName: "markInstall"
                    text: "修完后安装到当前手机"
                    enabled: !!fixDialog.serial
                    opacity: enabled ? 1 : .5
                }
                Text {
                    Layout.fillWidth: true; elide: Text.ElideMiddle
                    text: fixDialog.serial ? "Android · " + fixDialog.serial : "仅支持已连接的 Android 手机和 Android 标注"
                    color: Theme.muted; font.pixelSize: 11
                }
                Text {
                    Layout.fillWidth: true; visible: !!text; wrapMode: Text.Wrap
                    text: fixDialog.error; color: Theme.error; font.pixelSize: 12
                }
                RowLayout {
                    Layout.alignment: Qt.AlignRight; spacing: 8
                    WorkButton { text: "取消"; quiet: true; onClicked: fixDialog.close() }
                    WorkButton {
                        objectName: "markAutoFixConfirm"
                        text: "开始修复"; primary: true
                        enabled: !!fixDialog.selectedAgent && dialog.total > 0
                        onClicked: fixDialog.launch()
                    }
                }
            }
        }
    }
    Basic.Popup {
        id: revision
        property var row
        property string error: ""
        function edit(item) {
            row = item
            error = ""
            note.text = item.label
            feedback.clear()
            open()
            note.forceActiveFocus()
        }
        parent: dialog.contentItem
        anchors.centerIn: parent
        width: Math.min(dialog.width, 460); height: Math.min(dialog.height, 320)
        modal: true; focus: true; padding: 12
        closePolicy: Basic.Popup.CloseOnEscape
        background: FloatingPanel {}
        component Input: Basic.ScrollView {
            property alias field: area
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredHeight: 86
            background: Rectangle {
                color: Theme.inset; radius: 7
                border.color: area.activeFocus ? Theme.accent : Theme.line
            }
            Basic.TextArea {
                id: area
                padding: 8; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
                color: Theme.ink; font.pixelSize: 13; selectByMouse: true
                selectionColor: Theme.accent; selectedTextColor: Theme.accentInk
            }
        }
        readonly property alias note: noteInput.field
        readonly property alias feedback: feedbackInput.field
        contentItem: ColumnLayout {
            Text {
                text: "编辑标注 " + (revision.row?.number || "")
                color: Theme.ink; font.pixelSize: 14; font.weight: Font.DemiBold
            }
            Input { id: noteInput; field.objectName: "markNote" }
            Text { text: "追加反馈（可选）"; color: Theme.muted; font.pixelSize: 13 }
            Input { id: feedbackInput; field.objectName: "markFeedback" }
            Text {
                objectName: "markRevisionError"
                Layout.fillWidth: true; visible: !!text; wrapMode: Text.Wrap
                text: revision.error; textFormat: Text.PlainText
                color: Theme.error; font.pixelSize: 12
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WorkButton { text: "取消"; quiet: true; onClicked: revision.close() }
                WorkButton {
                    objectName: "markRevise"
                    text: "保存"; primary: true
                    enabled: !!revision.note.text.trim()
                        && (revision.note.text.trim() !== revision.row?.label || !!revision.feedback.text.trim())
                    onClicked: {
                        const original = revision.row
                        if (dialog.store.revise(original.key, revision.note.text, revision.feedback.text, original.label))
                            revision.close()
                        else
                            revision.error = dialog.store.state.message
                    }
                }
            }
        }
    }
    component ActionMenu: Basic.Popup {
        default property alias buttons: options.data
        x: parent.width - width
        y: parent.mapToItem(dialog.contentItem, 0, 0).y > height ? -height : parent.height
        padding: 5; margins: 5; focus: true; modal: true
        background: FloatingPanel { radius: 9 }
        contentItem: ColumnLayout { id: options; spacing: 1 }
    }
    contentItem: ColumnLayout {
        spacing: dialog.shortView ? 3 : 9
        RowLayout {
            Text {
                text: dialog.previewing ? "复制预览" : "UI 标注"
                color: Theme.ink; font.weight: Font.DemiBold; font.pixelSize: 16
            }
            Choice {
                Layout.fillWidth: true; Layout.minimumWidth: 50
                visible: count > 0 && !dialog.previewing
                model: dialog.dataModel.apps
                currentIndex: model.findIndex(a => a.key === dialog.currentApp)
                onActivated: i => dialog.store.choose(model[i].key)
            }
            Item { Layout.fillWidth: true; visible: dialog.previewing || !dialog.dataModel.apps.length }
            Choice {
                visible: dialog.previewing
                Layout.preferredWidth: 102
                model: [{label:"精简"}, {label:"完整布局"}]
                currentIndex: dialog.full ? 1 : 0
                onActivated: i => dialog.full = i === 1
            }
            WorkButton { text: "关闭"; quiet: true; onClicked: dialog.close() }
        }
        RowLayout {
            visible: !dialog.previewing
            spacing: 3
            Choice {
                visible: dialog.narrow
                Layout.fillWidth: true
                model: dialog.filters
                currentIndex: dialog.filterIndex
                onActivated: i => dialog.setFilter(i)
            }
            Repeater {
                model: dialog.narrow ? [] : dialog.filters
                Basic.Button {
                    id: tab
                    required property int index
                    required property var modelData
                    objectName: "markFilter" + index
                    Layout.fillWidth: true
                    implicitHeight: 32
                    highlighted: dialog.filterIndex === index
                    text: modelData.label
                    contentItem: Text {
                        text: tab.text; font.pixelSize: 12; font.bold: tab.highlighted
                        color: tab.highlighted ? Theme.accent : Theme.muted
                        verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
                    }
                    background: Rectangle {
                        color: tab.hovered ? Theme.hover : "transparent"
                        Rectangle {
                            anchors.bottom: parent.bottom; width: parent.width; height: 2
                            color: Theme.accent; visible: tab.highlighted || tab.visualFocus
                        }
                    }
                    onClicked: dialog.setFilter(index)
                }
            }
            Toggle {
                objectName: "markAll"
                text: dialog.narrow ? "全选" : ""
                Accessible.name: "全选筛选结果"
                enabled: dialog.rows.length > 0
                checked: enabled && dialog.rows.every(r => dialog.selected.includes(r.key))
                onClicked: dialog.selected = checked ? dialog.rows.map(r => r.key) : []
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 48
            radius: 9; color: Theme.inset; border.color: Theme.line
            ListView {
                id: list
                anchors.fill: parent; anchors.margins: 5
                visible: !dialog.previewing
                clip: true; spacing: 4
                model: dialog.visibleRows
                Basic.ScrollBar.vertical: Basic.ScrollBar {}
                Text {
                    anchors.centerIn: parent; visible: !list.count
                    text: dialog.dataModel.rows.length ? "此状态下暂无标注" : "右键点击镜像，添加第一条标注"
                    color: Theme.muted; font.pixelSize: 13
                }
                delegate: ColumnLayout {
                    id: entry
                    required property var modelData
                    required property int index
                    width: list.width - 8; spacing: 4
                    property bool showHistory: false
                    readonly property bool folded: dialog.collapsed.includes(modelData.group)
                    RowLayout {
                        visible: entry.index === 0 || dialog.visibleRows[entry.index - 1]?.group !== entry.modelData.group
                        spacing: 1
                        readonly property var ids: dialog.rows.filter(r => r.group === entry.modelData.group).map(r => r.key)
                        id: groupHeader
                        WorkButton {
                            text: entry.folded ? "▸" : "▾"; quiet: true
                            objectName: "markFold" + entry.index
                            Accessible.name: entry.folded ? "展开" : "折叠"
                            onClicked: dialog.collapsed = entry.folded
                                ? dialog.collapsed.filter(g => g !== entry.modelData.group)
                                : dialog.collapsed.concat([entry.modelData.group])
                        }
                        Basic.Button {
                            id: header
                            objectName: "markScreenshot" + entry.index
                            Layout.fillWidth: true; implicitHeight: 54; padding: 3
                            text: "查看截图 · " + entry.modelData.page
                            hoverEnabled: true
                            background: Rectangle {
                                radius: 7; color: header.hovered ? Theme.hover : "transparent"
                                border.color: header.visualFocus ? Theme.accent : "transparent"
                            }
                            contentItem: RowLayout {
                                spacing: 8
                                Image {
                                    id: thumb
                                    Layout.preferredWidth: 44; Layout.preferredHeight: 48
                                    Rectangle {
                                        readonly property var mark: dialog.hoveredRow
                                        visible: mark?.group === entry.modelData.group
                                        width: 10; height: 10; radius: 5; color: Theme.accent
                                        border.color: "white"; border.width: 2
                                        x: (thumb.width - thumb.paintedWidth)/2 + (mark?.x ?? 0)*thumb.paintedWidth - 5
                                        y: (thumb.height - thumb.paintedHeight)/2 + (mark?.y ?? 0)*thumb.paintedHeight - 5
                                    }
                                    source: header.visible ? entry.modelData.imageUrl : ""
                                    asynchronous: true; sourceSize: Qt.size(104, 112)
                                    fillMode: Image.PreserveAspectFit
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text {
                                        Layout.fillWidth: true; elide: Text.ElideMiddle; textFormat: Text.PlainText
                                        text: entry.modelData.page; color: Theme.ink
                                        font.pixelSize: 13; font.weight: Font.DemiBold
                                    }
                                    Text {
                                        Layout.fillWidth: true; elide: Text.ElideMiddle; textFormat: Text.PlainText
                                        text: (entry.modelData.platform === "ios" ? "iOS" : "Android") + " · "
                                            + groupHeader.ids.length + " 条标注"
                                        color: Theme.muted; font.pixelSize: 12
                                    }
                                }
                                Text { visible: !dialog.narrow; text: "查看大图"; color: Theme.accent; font.pixelSize: 12 }
                            }
                            onClicked: screenshot.showImage(entry.modelData.key)
                        }
                        WorkButton {
                            objectName: "markGroup" + entry.index
                            quiet: true
                            text: groupHeader.ids.every(k => dialog.selected.includes(k)) ? "取消本页" : "本页全选"
                            onClicked: dialog.toggleKeys(groupHeader.ids)
                        }
                    }
                    Rectangle {
                        visible: !entry.folded
                        HoverHandler {
                            id: hover
                            onHoveredChanged: {
                                if (hovered) dialog.hoveredRow = entry.modelData
                                else if (dialog.hoveredRow?.key === entry.modelData.key) dialog.hoveredRow = null
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: dialog.toggleKeys([entry.modelData.key])
                        }
                        border.color: dialog.locatedKey === entry.modelData.key ? Theme.accent : "transparent"
                        Layout.fillWidth: true; implicitHeight: grid.implicitHeight + 14
                        color: selectedBox.checked ? Theme.accentWash : hover.hovered ? Theme.hover : Theme.panel
                        radius: 7
                        GridLayout {
                            id: grid
                            anchors.centerIn: parent; width: parent.width - 16
                            columns: dialog.availableWidth < 390 ? 2 : 3; columnSpacing: 6
                            Toggle {
                                id: selectedBox
                                Accessible.name: "选择 " + entry.modelData.number
                                checked: dialog.selected.includes(entry.modelData.key)
                                onClicked: dialog.selected = checked ? dialog.selected.concat([entry.modelData.key])
                                    : dialog.selected.filter(k => k !== entry.modelData.key)
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 3
                                Text {
                                    Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.ink
                                    text: entry.modelData.number + "  " + entry.modelData.label
                                    textFormat: Text.PlainText; font.pixelSize: 14
                                }
                                Text {
                                    Layout.fillWidth: true; elide: Text.ElideMiddle; color: Theme.muted
                                    text: entry.modelData.target; textFormat: Text.PlainText
                                    font.pixelSize: 11
                                }
                                Text {
                                    Layout.fillWidth: true; visible: entry.showHistory
                                    wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText
                                    color: Theme.muted; font.pixelSize: 12
                                    text: entry.modelData.history.map(h => h.time + " " + h.source + " " + h.previous + " → " + h.status + " " + h.comment + (h.note ? " · " + h.oldNote + " → " + h.note : "")).join("\n")
                                }
                            }
                            RowLayout {
                                Layout.columnSpan: dialog.availableWidth < 390 ? 2 : 1
                                Layout.alignment: Qt.AlignRight
                                Choice {
                                    objectName: "markStatus" + entry.index
                                    id: status
                                    Layout.preferredWidth: 91; implicitHeight: 27
                                    readonly property color tint: [
                                        Theme.dark ? "#f1c276" : "#875409",
                                        Theme.dark ? "#9ec9ff" : "#194f9b",
                                        Theme.dark ? "#d4affe" : "#7637a9",
                                        Theme.dark ? "#68dab1" : "#087958"
                                    ][currentIndex] || Theme.muted
                                    model: dialog.states.map(s => ({label:s, key:s}))
                                    currentIndex: dialog.states.indexOf(entry.modelData.status)
                                    indicator: null
                                    rightPadding: 5
                                    contentItem: Text {
                                        text: "●  " + status.displayText
                                        color: status.tint; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter
                                    }
                                    background: Rectangle { radius: 9; color: Qt.alpha(status.tint, .12) }
                                    onActivated: i => dialog.update([entry.modelData.key], dialog.states[i])
                                }
                                WorkButton {
                                    objectName: "markMore" + entry.index
                                    text: "···"; quiet: true; Accessible.name: "更多操作"
                                    onClicked: actions.open()
                                    ActionMenu {
                                        id: actions
                                        onClosed: removeButton.armed = false
                                        WorkButton {
                                            objectName: "markEdit" + entry.index
                                            text: "编辑"; quiet: true
                                            onClicked: { actions.close(); revision.edit(entry.modelData) }
                                        }
                                        WorkButton {
                                            visible: entry.modelData.history.length > 0
                                            text: entry.showHistory ? "收起记录" : "处理记录"; quiet: true
                                            onClicked: { entry.showHistory = !entry.showHistory; actions.close() }
                                        }
                                        WorkButton {
                                            id: removeButton
                                            property bool armed: false
                                            text: armed ? "确认删除" : "删除"; quiet: true; danger: true
                                            onClicked: {
                                                if (!armed) { armed = true; return }
                                                actions.close()
                                                dialog.selected = dialog.selected.filter(k => k !== entry.modelData.key)
                                                dialog.store.remove(entry.modelData.key)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Basic.ScrollView {
                anchors.fill: parent; anchors.margins: 8
                visible: dialog.previewing
                Basic.TextArea {
                    readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                    textFormat: TextEdit.PlainText; color: Theme.ink; font.pixelSize: 13
                    text: dialog.previewing && dialog.total > 0 ? dialog.store.preview(dialog.keys, dialog.full) : ""
                }
            }
        }
        Text {
            Layout.fillWidth: true; visible: !!text
            color: Theme.error; font.pixelSize: 12; wrapMode: Text.Wrap
            text: /未保存|失败/.test(dialog.dataModel.message) ? dialog.dataModel.message : ""
        }
        GridLayout {
            columns: dialog.narrow && selection.visible ? 1 : 2
            rowSpacing: 2
            RowLayout {
                id: selection
                visible: !!dialog.selected.length && !dialog.previewing
                WorkButton {
                    text: "已选 " + dialog.total + " 条 ×"; quiet: true
                    Accessible.name: "清空选择"
                    onClicked: dialog.selected = []
                }
                Choice {
                    objectName: "markBatch"
                    Layout.preferredWidth: 110
                    model: dialog.states.map(s => ({label:s, key:s}))
                    displayText: "改状态"
                    currentIndex: -1
                    onActivated: i => { dialog.update(dialog.selected, dialog.states[i]); currentIndex = -1 }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.columnSpan: selection.visible ? 1 : 2
                WorkButton {
                    visible: dialog.previewing
                    text: "返回"; quiet: true
                    onClicked: { dialog.previewing = false; dialog.full = false }
                }
                Item { Layout.fillWidth: true }
                WorkButton {
                    objectName: "markCopy"
                    text: dialog.previewing ? (dialog.full ? "复制完整布局" : "精简复制") : "复制给 AI ▾"
                    enabled: dialog.total > 0 && !dialog.dataModel.busy
                    onClicked: {
                        if (!dialog.previewing) { copyMenu.open(); return }
                        dialog.store.copy(dialog.keys, dialog.full)
                        dialog.close()
                    }
                    ActionMenu {
                        id: copyMenu
                        WorkButton {
                            text: "精简复制"; quiet: true
                            onClicked: { copyMenu.close(); dialog.store.copy(dialog.keys, false); dialog.close() }
                        }
                        WorkButton {
                            text: "完整复制（含控件树）"; quiet: true
                            onClicked: { copyMenu.close(); dialog.store.copy(dialog.keys, true); dialog.close() }
                        }
                        WorkButton {
                            objectName: "markPreview"
                            text: "预览内容"; quiet: true
                            onClicked: { copyMenu.close(); dialog.previewing = true }
                        }
                    }
                }
                WorkButton {
                    objectName: "markAutoFix"
                    visible: !dialog.previewing
                    primary: true
                    text: "一键修复" + (dialog.total ? " · " + dialog.total : "")
                    enabled: dialog.total > 0 && !dialog.dataModel.busy
                    onClicked: fixDialog.openDialog()
                }
            }
        }
    }
}
