import QtQuick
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
    readonly property bool narrow: availableWidth < 510
    readonly property bool shortView: availableHeight < 340
    readonly property var rows: dataModel.rows.filter(r => filterIndex === states.length || r.status === states[filterIndex])
        .sort((a,b) => a.page.localeCompare(b.page))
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
    onAboutToShow: reset()
    parent: Basic.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(680, parent.width - 20)
    height: Math.min(600, parent.height - 20)
    modal: true; focus: true; padding: width < 530 ? 10 : 18
    background: FloatingPanel { radius: 14 }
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
                    Text {
                        Layout.fillWidth: true; Layout.leftMargin: 6; Layout.topMargin: 5
                        visible: entry.index === 0 || dialog.rows[entry.index - 1]?.page !== entry.modelData.page
                        text: entry.modelData.page; textFormat: Text.PlainText; elide: Text.ElideMiddle
                        color: Theme.muted; font.pixelSize: 12; font.weight: Font.DemiBold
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
                objectName: "markCopy"
                primary: true; text: "复制给 AI · " + dialog.total
                enabled: dialog.total > 0 && !dialog.dataModel.busy
                onClicked: { dialog.store.copy(dialog.selected, dialog.full); dialog.close() }
            }
        }
    }
}
