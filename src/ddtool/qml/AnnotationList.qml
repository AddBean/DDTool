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
    readonly property bool narrow: availableWidth < 604
    readonly property bool shortView: availableHeight < 340
    readonly property var rows: dataModel.rows.filter(r => filterIndex === states.length || r.status === states[filterIndex])
    readonly property int total: selected.length || dataModel.todo
    readonly property string currentApp: dataModel.app
    function reset() {
        selected = []
        previewing = false
        filterIndex = 0
        full = false
    }
    function setFilter(i) {
        selected = []
        filterIndex = i
        list.positionViewAtBeginning()
    }
    function update(keys, status) {
        store.setStatus(keys, status)
        selected = []
    }
    onCurrentAppChanged: reset()
    onAboutToShow: { reset(); store.refreshAgents() }
    parent: Basic.Overlay.overlay
    // Use coordinates, not a center anchor, so Qt can keep a separate popup on screen.
    x: Math.round((parent.Window.width - width) / 2)
    y: Math.round((parent.Window.height - height) / 2)
    popupType: parent.Window.width < 292 || parent.Window.height < 260 ? Basic.Popup.Window : Basic.Popup.Item
    width: Math.max(280, Math.min(680, parent.Window.width - 12))
    height: Math.max(248, Math.min(600, parent.Window.height - 12))
    modal: true; focus: true; padding: width < 350 || height < 340 ? 6 : width < 530 ? 10 : 18
    background: FloatingPanel { radius: 14 }

    AnnotationPreview { id: screenshot; parent: dialog.contentItem; store: dialog.store }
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
            error = ""
            open()
        }
        function launch() {
            error = ""
            if (!selectedAgent) {
                error = "未检测到已安装的 Agent，请先安装 Claude Code、Codex 或 Cursor CLI"
                return
            }
            if (!dialog.dataModel.projectDir) {
                pickProjectDir.runAfterPick = true
                pickProjectDir.open()
                return
            }
            if (dialog.store.fixWithAgent(selectedAgent, dialog.selected, dialog.full)) {
                close()
                dialog.close()
            } else {
                error = dialog.store.state.message
            }
        }
        parent: dialog.contentItem
        anchors.centerIn: parent
        width: Math.min(dialog.width, 440)
        modal: true; focus: true; padding: 14
        closePolicy: Basic.Popup.CloseOnEscape | Basic.Popup.CloseOnPressOutside
        background: FloatingPanel {}
        contentItem: ColumnLayout {
            spacing: 10
            Text {
                text: "一键修复 · " + dialog.total + " 条标注"
                color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold
            }
            Text { text: "选择 Agent（未配置豆荚 MCP 时自动安装）"; color: Theme.muted; font.pixelSize: 12 }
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
            Text { text: "项目代码目录（" + (dialog.currentApp || "当前项目") + "）"; color: Theme.muted; font.pixelSize: 12 }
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
            WorkButton { text: "关闭"; quiet: true; onClicked: dialog.close() }
        }
        RowLayout {
            visible: !dialog.narrow && !dialog.previewing
            spacing: 4
            Repeater {
                model: dialog.filters
                WorkButton {
                    required property int index
                    required property var modelData
                    objectName: "markFilter" + index
                    Layout.fillWidth: true
                    text: modelData.label
                    primary: dialog.filterIndex === index; quiet: !primary
                    onClicked: dialog.setFilter(index)
                }
            }
        }
        RowLayout {
            visible: !dialog.previewing
            Choice {
                visible: dialog.narrow
                Layout.fillWidth: true; Layout.minimumWidth: 95
                model: dialog.filters
                currentIndex: dialog.filterIndex
                onActivated: i => dialog.setFilter(i)
            }
            Toggle {
                objectName: "markAll"
                text: dialog.narrow ? "" : "全选"
                Accessible.name: "全选筛选结果"
                enabled: dialog.rows.length > 0
                checked: enabled && dialog.selected.length === dialog.rows.length
                onClicked: dialog.selected = checked ? dialog.rows.map(r => r.key) : []
            }
            Text {
                Layout.fillWidth: true; visible: !dialog.narrow
                color: Theme.muted; font.pixelSize: 12
                text: dialog.selected.length ? "已选 " + dialog.selected.length + " 条" : "勾选后可批量修改或单独复制"
            }
            Choice {
                objectName: "markBatch"
                Layout.preferredWidth: dialog.narrow ? 115 : 140
                enabled: dialog.selected.length > 0
                opacity: enabled ? 1 : .55
                model: dialog.states.map(s => ({label:s, key:s}))
                displayText: "批量修改状态"
                currentIndex: -1
                onActivated: i => { dialog.update(dialog.selected, dialog.states[i]); currentIndex = -1 }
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
                model: dialog.rows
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
                    Basic.Button {
                        id: header
                        objectName: "markScreenshot" + entry.index
                        Layout.fillWidth: true; implicitHeight: 68; padding: 6
                        visible: entry.index === 0 || dialog.rows[entry.index - 1]?.group !== entry.modelData.group
                        text: "查看截图 · " + entry.modelData.page
                        hoverEnabled: true
                        background: Rectangle {
                            radius: 7; color: header.hovered ? Theme.hover : "transparent"
                            border.color: header.visualFocus ? Theme.accent : "transparent"
                        }
                        contentItem: RowLayout {
                            spacing: 8
                            Image {
                                Layout.preferredWidth: 52; Layout.preferredHeight: 56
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
                                        + entry.modelData.project + " · " + entry.modelData.groupCount + " 条标注"
                                    color: Theme.muted; font.pixelSize: 12
                                }
                            }
                            Text { text: "查看大图"; color: Theme.accent; font.pixelSize: 12 }
                        }
                        onClicked: screenshot.showImage(entry.modelData.key)
                    }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: grid.implicitHeight + 14
                        color: selectedBox.checked ? Theme.accentWash : Theme.panel
                        radius: 7
                        GridLayout {
                            id: grid
                            anchors.centerIn: parent; width: parent.width - 16
                            columns: dialog.narrow ? 2 : 3; columnSpacing: 6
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
                                WorkButton {
                                    visible: entry.modelData.history.length > 0
                                    text: expanded ? "收起记录" : "处理记录 · " + entry.modelData.history.length
                                    quiet: true
                                    property bool expanded: false
                                    id: historyButton
                                    onClicked: expanded = !expanded
                                }
                                Text {
                                    Layout.fillWidth: true; visible: historyButton.expanded
                                    wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText
                                    color: Theme.muted; font.pixelSize: 12
                                    text: entry.modelData.history.map(h => h.time + " " + h.source + " " + h.previous + " → " + h.status + " " + h.comment + (h.note ? " · " + h.oldNote + " → " + h.note : "")).join("\n")
                                }
                            }
                            RowLayout {
                                Layout.columnSpan: dialog.narrow ? 2 : 1
                                Layout.alignment: Qt.AlignRight
                                Choice {
                                    objectName: "markStatus" + entry.index
                                    Layout.preferredWidth: 105; implicitHeight: 30
                                    model: dialog.states.map(s => ({label:s, key:s}))
                                    currentIndex: dialog.states.indexOf(entry.modelData.status)
                                    onActivated: i => dialog.update([entry.modelData.key], dialog.states[i])
                                }
                                WorkButton {
                                    objectName: "markEdit" + entry.index
                                    text: "编辑"; quiet: true
                                    onClicked: revision.edit(entry.modelData)
                                }
                                WorkButton {
                                    property bool armed: false
                                    text: armed ? "确认删除" : "删除"; quiet: true; danger: true
                                    onClicked: {
                                        if (!armed) { armed = true; return }
                                        dialog.selected = dialog.selected.filter(k => k !== entry.modelData.key)
                                        dialog.store.remove(entry.modelData.key)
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
                    text: dialog.previewing && dialog.total > 0 ? dialog.store.preview(dialog.selected, dialog.full) : ""
                }
            }
        }
        Text {
            Layout.fillWidth: true; visible: !dialog.shortView
            color: Theme.muted; font.pixelSize: 12; wrapMode: Text.Wrap
            text: dialog.dataModel.message.includes("未保存") || dialog.dataModel.message.includes("失败")
                  ? dialog.dataModel.message
                  : (dialog.selected.length ? "仅复制勾选项" : "未勾选时仅复制未处理项")
                    + (dialog.full ? " · 含完整控件树，请检查隐私" : " · 复制后状态不变")
        }
        RowLayout {
            Choice {
                objectName: "markFormat"
                Layout.preferredWidth: dialog.narrow ? 89 : 128
                model: [{label: dialog.narrow ? "精简" : "精简内容"}, {label: dialog.narrow ? "完整" : "完整布局"}]
                currentIndex: dialog.full ? 1 : 0
                onActivated: i => dialog.full = i === 1
            }
            Item { Layout.fillWidth: true }
            WorkButton {
                objectName: "markPreview"
                text: dialog.previewing ? "返回" : "预览"
                enabled: dialog.total > 0 || dialog.previewing
                onClicked: dialog.previewing = !dialog.previewing
            }
            WorkButton {
                objectName: "markAutoFix"
                text: dialog.availableWidth < 360 ? "修复" : (dialog.narrow ? "一键修复" : "一键修复 · " + dialog.total)
                enabled: dialog.total > 0 && !dialog.dataModel.busy
                onClicked: fixDialog.openDialog()
            }
            WorkButton {
                objectName: "markCopy"
                primary: true; text: "复制给 AI · " + dialog.total
                enabled: dialog.total > 0 && !dialog.dataModel.busy
                onClicked: { dialog.store.copy(dialog.selected, dialog.full); dialog.close() }
            }
        }
    }
}
