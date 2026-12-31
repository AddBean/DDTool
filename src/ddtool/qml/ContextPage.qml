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
    property bool expandTools: false
    readonly property var modes: [{"key": "chooser", "label": "显示快捷列表"}]
        .concat([{"key": "pinned", "label": "每个固定项分别显示"}])
        .concat(workbench.shellTargets)
    readonly property bool selectsPins: behavior.currentValue === "chooser" || behavior.currentValue === "pinned"

    function reset() {
        enabledToggle.checked = config.enabled
        menuLabel.text = config.label
        behavior.currentIndex = Math.max(0, modes.findIndex(item => item.key === config.mode))
        directRun.checked = config.direct_run
        selected = config.targets.filter(key => workbench.shellTargets.some(item => item.key === key))
    }

    function toggleTarget(key, checked) {
        selected = checked ? selected.concat([key]) : selected.filter(item => item !== key)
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
            description: workbench.mac
                ? "在 Finder 的快速操作或服务中直接选择功能。"
                : "右键文件、文件夹或空白处，直接选择功能。"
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
                        ? "此版本可尝试注册 Windows 11 一级菜单。固定项可在系统子菜单中直接选择，经典菜单中分别显示。首次注册后可能需要重启资源管理器。"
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
                Text { visible: menuLabel.visible; text: "系统菜单名称"; color: Theme.ink; font.pixelSize: 13 }
                Field {
                    id: menuLabel
                    visible: !workbench.mac || behavior.currentValue !== "pinned"
                    Layout.fillWidth: true
                    maximumLength: 36
                    Accessible.name: "系统菜单名称"
                }
                Text { text: "点击后"; color: Theme.ink; font.pixelSize: 13 }
                Choice {
                    id: behavior
                    Layout.fillWidth: true
                    Accessible.name: "点击系统菜单后的行为"
                    model: page.modes
                }
                Text { visible: page.selectsPins; text: "固定项 · 勾选要展示的功能"; color: Theme.ink; font.pixelSize: 13 }
                Toggle {
                    id: directRun
                    visible: behavior.currentValue === "pinned"
                    text: "点击固定操作即执行，不弹出确认"
                    Accessible.description: "仅对信任的命令启用。命令会在右键所选目录运行。"
                }
                Toggle {
                    visible: page.selectsPins
                    text: "展开可直接执行的文件工具（如压缩图片、转换格式）"
                    onToggled: page.expandTools = checked
                }
                GridLayout {
                    visible: page.selectsPins
                    Layout.fillWidth: true
                    columns: width < 450 ? 1 : 2
                    columnSpacing: 12
                    rowSpacing: 3
                    Repeater {
                        model: workbench.shellTargets.filter(item => !item.key.startsWith("tool:") || page.expandTools || page.selected.includes(item.key))
                        Toggle {
                            required property var modelData
                            Layout.fillWidth: true
                            text: modelData.label
                            Accessible.description: modelData.detail
                            checked: page.selected.indexOf(modelData.key) !== -1
                            onToggled: page.toggleTarget(modelData.key, checked)
                        }
                    }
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
                            const error = workbench.saveShellConfig({"enabled": enabledToggle.checked, "label": menuLabel.text,
                                                                  "mode": behavior.currentValue, "targets": page.selected,
                                                                  "direct_run": behavior.currentValue === "pinned" && directRun.checked})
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
