import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

Basic.ScrollView {
    id: page
    contentWidth: availableWidth
    clip: true
    Basic.ScrollBar.horizontal.policy: Basic.ScrollBar.AlwaysOff
    readonly property var config: workbench.shellConfig
    property var selected: []
    property string feedback: ""
    property bool failed: false
    readonly property var options: workbench.shellTargets.filter(item => !item.key.startsWith("tool:") && item.key !== "tools")

    function reset() {
        enabledToggle.checked = config.enabled
        directRun.checked = config.direct_run
        selected = config.targets.filter(key => options.some(item => item.key === key))
    }

    function move(from, to) {
        const copy = selected.slice()
        copy.splice(to, 0, copy.splice(from, 1)[0])
        selected = copy
    }

    Component.onCompleted: reset()
    Connections {
        target: workbench
        function onShellConfigChanged() { page.reset() }
    }

    ColumnLayout {
        width: page.availableWidth
        spacing: 14
        Section {
            Layout.fillWidth: true
            title: "系统右键"
            description: "右键会分成「豆荚智能」和「豆荚工具」两个入口。智能入口按文件类型显示适用工具，工具入口只放固定操作。"
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: launchContent.implicitHeight + 30
            visible: workbench.shellSource !== "" && page.config.enabled
            color: Theme.accentWash
            border.color: Theme.line
            radius: 9
            ColumnLayout {
                id: launchContent
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 15
                spacing: 8
                Text { text: "来自系统右键 · " + workbench.shellSource; color: Theme.accent; font.pixelSize: 12; textFormat: Text.PlainText }
                Text {
                    Layout.fillWidth: true
                    text: workbench.shellDirectory || "未收到可用路径；仍可打开工作台功能。"
                    color: Theme.ink; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                    font.family: Theme.mono; font.pixelSize: 13
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: Array.from(workbench.shellTools).concat(page.config.targets.filter(key => key !== "tools" && !key.startsWith("tool:")).map(key => workbench.shellTargets.find(item => item.key === key)).filter(Boolean))
                        WorkButton {
                            required property var modelData
                            objectName: "shell-" + modelData.key
                            text: modelData.label
                            enabled: modelData.key !== "folder" || workbench.shellDirectory !== ""
                            onClicked: modelData.tool ? workbench.runShellTool(modelData.key) : workbench.openShellTarget(modelData.key)
                        }
                    }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: form.implicitHeight + 32
            radius: 9
            color: Theme.panel
            border.color: Theme.line
            ColumnLayout {
                id: form
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 16
                spacing: 9
                RowLayout {
                    Layout.fillWidth: true
                    Toggle {
                        id: enabledToggle
                        text: "启用系统右键入口"
                        enabled: workbench.shellCanInstall
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: workbench.shellWarning ? "请检查注册状态" : page.config.enabled ? "已启用" : "未启用"
                        color: workbench.shellWarning ? Theme.error : page.config.enabled ? Theme.accent : Theme.muted
                        font.pixelSize: 12
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: !workbench.shellSupported ? "当前系统不支持系统菜单注册。" : !workbench.shellCanInstall
                        ? "源码模式仅预览；请用打包版注册系统入口。"
                        : workbench.mac ? "开启后点“保存并应用”，再右键单个文件或文件夹，查看“服务”或“快速操作”。空白处不显示。若仍缺失，请在系统设置 → 键盘 → 键盘快捷键 → 服务中勾选此入口。"
                        : workbench.modernMenuAvailable
                        ? "右键单个文件或文件夹，可展开「豆荚智能」和「豆荚工具」。也可以在「显示更多选项」中使用经典菜单。"
                        : "本机可用经典菜单。Windows 11 请右键点“显示更多选项”。正式版一级菜单需要受信任的签名扩展。"
                    color: Theme.muted; wrapMode: Text.Wrap; font.pixelSize: 13
                }
                Text {
                    Layout.fillWidth: true
                    visible: !!workbench.shellWarning
                    text: workbench.shellWarning
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.error
                    font.pixelSize: 13
                }
                WorkButton {
                    visible: workbench.menuTrustNeeded
                    text: "启用 Windows 11 右键菜单…"
                    onClicked: workbench.requestMenuTrust()
                }
                Text { text: "固定操作"; color: Theme.ink; font.pixelSize: 15; font.bold: true }
                RowLayout {
                    Layout.fillWidth: true
                    Choice {
                        id: picker
                        Layout.fillWidth: true
                        Accessible.name: "选择要固定的操作"
                        model: page.options.filter(item => !page.selected.includes(item.key))
                    }
                    WorkButton {
                        text: "添加操作"
                        enabled: !!picker.currentValue
                        onClicked: {
                            const key = picker.currentValue
                            if (key.startsWith("action:")) directRun.checked = false
                            page.selected = page.selected.concat([key])
                            picker.currentIndex = 0
                        }
                    }
                }
                Text {
                    visible: !page.selected.length
                    text: "未固定操作时，「豆荚工具」只保留工作台入口；文件工具仍在「豆荚智能」中自动显示。"
                    color: Theme.muted; font.pixelSize: 13
                }
                ListView {
                    id: pins
                    Layout.fillWidth: true
                    implicitHeight: count * 46
                    interactive: false
                    model: page.selected
                    delegate: RowLayout {
                        id: pin
                        required property int index
                        required property string modelData
                        width: pins.width
                        height: 46
                        z: grip.drag.active ? 2 : 0
                        MouseArea {
                            id: grip
                            implicitWidth: 28; implicitHeight: 42
                            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                            drag.target: pin
                            drag.axis: Drag.YAxis
                            drag.minimumY: 0
                            drag.maximumY: pins.height - pin.height
                            preventStealing: true
                            onCanceled: pin.y = pin.index * pin.height
                            onReleased: {
                                const dest = Math.round(pin.y / pin.height)
                                pin.y = pin.index * pin.height
                                if (dest !== pin.index) page.move(pin.index, dest)
                            }
                            Icon { anchors.centerIn: parent; name: "grip-vertical"; tint: Theme.muted }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: page.options.find(item => item.key === pin.modelData)?.label || ""
                            textFormat: Text.PlainText; color: Theme.ink; elide: Text.ElideRight
                        }
                        WorkButton { text: "↑"; Accessible.name: "上移"; enabled: pin.index > 0; onClicked: page.move(pin.index, pin.index - 1) }
                        WorkButton { text: "↓"; Accessible.name: "下移"; enabled: pin.index + 1 < pins.count; onClicked: page.move(pin.index, pin.index + 1) }
                        WorkButton {
                            text: "取消固定"; quiet: true
                            onClicked: page.selected = page.selected.filter(key => key !== pin.modelData)
                        }
                    }
                }
                Toggle {
                    id: directRun
                    visible: page.selected.some(key => key.startsWith("action:"))
                    text: "自定义命令免确认执行"
                    Accessible.description: "仅对信任的命令启用。命令会在右键所选目录运行。"
                }
                Text {
                    Layout.fillWidth: true
                    visible: page.feedback !== ""
                    text: page.feedback
                    textFormat: Text.PlainText
                    color: page.failed ? Theme.error : Theme.accent
                    font.pixelSize: 13
                    wrapMode: Text.Wrap
                    Accessible.role: Accessible.StaticText
                }
                RowLayout {
                    WorkButton {
                        objectName: "saveShellShortcuts"
                        text: "保存并应用"
                        onClicked: {
                            const error = workbench.saveShellConfig({"enabled": enabledToggle.checked, "label": "豆荚工具",
                                                                  "mode": "pinned", "targets": page.selected,
                                                                  "direct_run": directRun.visible && directRun.checked})
                            page.failed = error !== ""
                            page.feedback = error || (workbench.shellWarning ? "" : !enabledToggle.checked ? "设置已保存，系统入口未启用。"
                                : !workbench.mac && !workbench.modernMenuAvailable ? "经典菜单已更新。Windows 11 请点“显示更多选项”。"
                                : "系统入口已更新。")
                            if (!error) page.reset()
                        }
                    }
                    WorkButton {
                        text: "还原未保存的更改"
                        quiet: true
                        onClicked: { page.reset(); page.feedback = "" }
                    }
                }
            }
        }
    }
}
