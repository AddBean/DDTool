import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

Window {
    id: dialog
    objectName: "toolResultWindow"
    transientParent: null
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
    color: Theme.panel
    readonly property var rows: current.rows || []
    readonly property bool inspect: rows.length > 0
    property int limit: 710
    width: inspect ? 646 : 466
    onCurrentChanged: {
        search.clear()
        category.currentIndex = 0
        list.positionViewAtBeginning()
        copied.stop()
    }
    height: body.implicitHeight + 36
    property var results: []
    property int index: 0
    property string task: ""
    property int waiting: 0
    property bool background: false
    readonly property var current: results[index] || ({})
    readonly property bool brief: results.length > 0 && results.every(item => item.brief) && !task
    title: current.title || "文件工具"

    function present() {
        const area = workbench.toolScreen()
        limit = Math.min(710, area.height - 100)
        x = area.x + Math.round((area.width - width) / 2)
        y = area.y + (brief ? area.height - height - 24 : Math.round((area.height - height) / 2))
        show()
        raise()
        if (!brief && results.length) requestActivate()
    }
    function dismiss() {
        background = !!task
        hide()
        expire.stop()
        index = 0
        results = []
    }
    onClosing: dismiss()
    Shortcut { sequence: "Esc"; enabled: dialog.active; onActivated: dialog.dismiss() }
    Timer { id: expire; interval: 3000; onTriggered: dialog.dismiss() }
    Timer {
        id: delay
        interval: 600
        onTriggered: if (dialog.task && !dialog.background && !dialog.visible) dialog.present()
    }
    Connections {
        target: workbench
        function onToolProgress(name, queued) {
            dialog.task = name
            dialog.waiting = queued
            if (name) {
                expire.stop()
                if (!delay.running && !dialog.visible) delay.start()
            } else {
                delay.stop()
                dialog.background = false
                if (dialog.brief) expire.restart()
            }
        }
        function onToolResult(result) {
            expire.stop()
            if (!dialog.waiting && !result.busy) dialog.task = ""
            dialog.results = dialog.results.concat([result])
            dialog.index = dialog.results.length - 1
            if (!dialog.background || !dialog.task || result.error) dialog.present()
            if (dialog.brief) expire.restart()
        }
    }
    ColumnLayout {
        id: body
        x: 20
        y: 18
        width: parent.width - 40
        spacing: 14
        Text {
            visible: !!dialog.task
            Layout.fillWidth: true
            text: dialog.task + (dialog.waiting ? "  ·  排队 " + dialog.waiting : "")
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            color: Theme.ink
        }
        Basic.ProgressBar { visible: !!dialog.task; indeterminate: visible; Layout.fillWidth: true }
        RowLayout {
            visible: dialog.results.length > 0
            spacing: 15
            Rectangle {
                Layout.preferredWidth: dialog.inspect ? 76 : 40
                Layout.preferredHeight: width
                radius: 10
                color: dialog.current.error ? Qt.tint(Theme.panel, Qt.alpha(Theme.error, .12)) : Theme.accentWash
                Icon {
                    anchors.centerIn: parent
                    visible: preview.status !== Image.Ready
                    name: dialog.current.error ? "x" : dialog.inspect ? "file" : "check"
                    size: dialog.inspect ? 28 : 20
                    tint: dialog.current.error ? Theme.error : Theme.accent
                }
                Image {
                    id: preview
                    anchors.fill: parent
                    anchors.margins: 4
                    source: dialog.current.preview || ""
                    sourceSize: Qt.size(180, 180)
                    asynchronous: true
                    autoTransform: true
                    cache: false
                    fillMode: Image.PreserveAspectFit
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 5
                Text {
                    Layout.fillWidth: true
                    text: dialog.current.filename || dialog.current.title || ""
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                    font.pixelSize: dialog.inspect ? 19 : 16
                    font.weight: Font.DemiBold
                    color: Theme.ink
                }
                Text {
                    visible: dialog.inspect || !!dialog.current.error
                    Layout.fillWidth: true
                    text: dialog.current.error ? "处理失败" : dialog.current.summary || ""
                    font.pixelSize: 13
                    font.weight: Font.Medium
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: dialog.current.error ? Theme.error : Theme.accent
                }
                Text {
                    visible: !!dialog.current.path
                    Layout.fillWidth: true
                    text: dialog.current.path || ""
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                    font.pixelSize: 12
                    color: Theme.muted
                }
            }
        }
        RowLayout {
            visible: dialog.inspect
            spacing: 10
            Basic.ComboBox {
                id: category
                Layout.preferredWidth: 172
                Layout.preferredHeight: 36
                model: ["全部信息"].concat([...new Set(dialog.rows.map(r => r.group))])
                palette.button: Theme.inset
                palette.buttonText: Theme.ink
                palette.text: Theme.ink
                palette.base: Theme.panel
                palette.window: Theme.panel
                palette.windowText: Theme.ink
                palette.highlight: Theme.hover
                palette.highlightedText: Theme.ink
                font.pixelSize: 13
                background: Rectangle { color: Theme.inset; radius: 7; border.color: Theme.line }
            }
            Field {
                id: search
                Layout.fillWidth: true
                placeholderText: "搜索属性或内容"
                leftPadding: 34
                rightPadding: 65
                Icon { x: 11; anchors.verticalCenter: parent.verticalCenter; name: "search"; tint: Theme.muted; size: 15 }
                Text {
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: list.count + " 项"
                    color: Theme.muted
                    font.pixelSize: 12
                }
            }
        }
        Rectangle {
            visible: dialog.inspect
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(110, dialog.limit - 266 - (dialog.results.length > 1 ? 48 : 0) - (dialog.task ? 60 : 0))
            color: Theme.inset
            radius: 10
            Text { anchors.centerIn: parent; visible: !list.count; text: "没有匹配的属性"; color: Theme.muted }
            ListView {
                id: list
                anchors.fill: parent
                anchors.margins: 6
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                Basic.ScrollBar.vertical: Basic.ScrollBar {}
                readonly property string query: search.text.trim().toLowerCase()
                model: dialog.rows.filter(r => (category.currentIndex <= 0 || r.group === category.currentText)
                    && (!query || (r.group + " " + r.label + " " + r.value).toLowerCase().includes(query)))
                onModelChanged: positionViewAtBeginning()
                section.property: "group"
                section.delegate: Rectangle {
                    required property string section
                    width: list.width
                    height: 36
                    color: Theme.inset
                    Text {
                        x: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: parent.section
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                        color: Theme.accent
                    }
                }
                delegate: Rectangle {
                    id: row
                    required property var modelData
                    width: list.width - 5
                    height: Math.max(label.implicitHeight, value.implicitHeight, 18) + 16
                    color: hover.hovered ? Theme.hover : "transparent"
                    radius: 5
                    HoverHandler { id: hover }
                    Rectangle {
                        x: 10; y: parent.height - 1
                        width: parent.width - 15; height: 1
                        color: Theme.line; opacity: 0.55
                    }
                    Text {
                        id: label
                        x: 10; y: 8
                        width: Math.floor(row.width * 0.32)
                        text: row.modelData.label
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        font.pixelSize: 13
                        color: Theme.muted
                    }
                    TextEdit {
                        id: value
                        x: label.x + label.width + 36; y: 8
                        width: row.width - x - 5
                        horizontalAlignment: TextEdit.AlignRight
                        text: row.modelData.value
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        readOnly: true
                        selectByMouse: true
                        font.pixelSize: 13
                        color: Theme.ink
                        selectionColor: Theme.accent
                        selectedTextColor: Theme.accentInk
                    }
                    Basic.ToolButton {
                        visible: hover.hovered || flash.running
                        width: 30; height: 30
                        x: label.x + Math.min(label.contentWidth, label.width) + 3
                        y: 2
                        contentItem: Icon { name: flash.running ? "check" : "copy"; size: 14; tint: Theme.accent }
                        background: null
                        Accessible.name: "复制" + label.text
                        onClicked: { workbench.copyToolResult(value.text); flash.restart() }
                        Timer { id: flash; interval: 1200 }
                    }
                }
            }
        }
        Basic.ScrollView {
            visible: dialog.results.length > 0 && !dialog.inspect
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? Math.min(230, output.implicitHeight) : 0
            contentWidth: availableWidth
            Basic.TextArea {
                id: output
                text: dialog.inspect ? "" : dialog.current.message || ""
                textFormat: TextEdit.PlainText
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
                color: Theme.ink
                padding: 12
                background: Rectangle { color: Theme.inset; radius: 8 }
            }
        }
        RowLayout {
            visible: dialog.results.length > 1
            WorkButton { text: "上一条"; enabled: dialog.index > 0; onClicked: dialog.index-- }
            Text { text: (dialog.index + 1) + " / " + dialog.results.length; color: Theme.muted }
            WorkButton { text: "下一条"; enabled: dialog.index + 1 < dialog.results.length; onClicked: dialog.index++ }
        }
        RowLayout {
            Layout.fillWidth: true
            WorkButton { text: "查看日志"; quiet: true; onClicked: workbench.showToolLog() }
            WorkButton {
                visible: !!dialog.current.folder
                text: "打开目录"
                quiet: true
                iconName: "folder"
                onClicked: Qt.openUrlExternally(dialog.current.folder)
            }
            Item { Layout.fillWidth: true }
            WorkButton { text: dialog.task ? "后台运行" : "关闭"; onClicked: dialog.dismiss() }
            WorkButton {
                visible: dialog.results.length > 0
                text: copied.running ? "已复制" : dialog.inspect ? "复制全部" : "复制结果"
                iconName: copied.running ? "check" : "copy"
                primary: true
                onClicked: { workbench.copyToolResult(dialog.current.message); copied.restart() }
                Timer { id: copied; interval: 1500 }
            }
        }
    }
    Shortcut { sequences: [StandardKey.Find]; enabled: dialog.active && dialog.inspect; onActivated: search.forceActiveFocus() }
}
