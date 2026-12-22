import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts
import QtQuick.Dialogs

Basic.Dialog {
    id: editor
    objectName: "actionEditor"
    anchors.centerIn: Basic.Overlay.overlay
    width: Math.min(550, parent.width - 48)
    height: Math.min(650, parent.height - 44)
    padding: 20
    modal: true
    focus: true
    closePolicy: Basic.Popup.NoAutoClose
    background: FloatingPanel { radius: 16 }
    Basic.Overlay.modal: Rectangle { color: "#82000000" }
    property string actionKey
    property bool preset
    property bool builtin
    readonly property bool recording: chord.recording
    property string hotkey
    property bool startup
    property var events: []
    property string schedule
    property bool initialPin
    signal saved(string key)
    onClosed: chord.stop()
    function edit(item, group, duplicate) {
        actionKey = item && !duplicate ? item.key : ""
        preset = !!item && item.preset && !duplicate
        builtin = !!item && item.builtin
        nameField.text = item ? item.name + (duplicate ? " 副本" : "") : ""
        groups.model = workbench.actionTree.filter(a => a.groupRow && !a.preset)
            .map(a => ({label: a.group || "未分组", key: a.group}))
        groups.currentIndex = Math.max(0, groups.indexOfValue(group || ""))
        kind.currentIndex = 0
        targetField.text = ""
        command.text = item ? item.command : ""
        shell.currentIndex = item && item.shell === "powershell" ? 1 : 0
        terminal.currentIndex = item ? Math.max(0, terminal.indexOfValue(item.terminal)) : 0
        keep.checked = !!item && item.keepTerminal
        hotkey = actionKey ? item.hotkey : ""
        chord.reset(hotkey)
        events = actionKey ? item.events : []
        startup = !!actionKey && item.runOnStartup
        schedule = actionKey ? item.schedule : ""
        initialPin = !!actionKey && workbench.shellConfig.targets.includes("action:" + actionKey)
        publication.load(actionKey)
        pin.checked = initialPin
        error.text = ""
        advanced.checked = keep.checked || shell.currentIndex > 0
        scroll.contentItem.contentY = 0
        open()
        if (!preset) nameField.forceActiveFocus()
    }
    function save() {
        const generated = !actionKey && kind.currentIndex > 0
        const script = generated ? workbench.launchCommand(kind.currentValue, targetField.text) : command.text
        if (!script.trim()) { error.text = "请填写有效的命令、路径或 http(s) 地址。"; return }
        const result = workbench.saveDraft({key: actionKey, name: nameField.text, group: groups.currentValue || "",
            command: script, keep: keep.checked, shell: generated && !workbench.mac ? "powershell" : shell.currentValue, terminal: terminal.currentValue,
            hotkey: hotkey, startup: startup, events: events, schedule: schedule})
        if (result.error) { error.text = result.error; return }
        actionKey = result.key
        if (!preset) {
            const issue = publication.save(actionKey)
            if (issue) { error.text = "操作已保存，MCP 未更新：" + issue; return }
        }
        if (generated) { command.text = script; kind.currentIndex = 0; if (!workbench.mac) shell.currentIndex = 1 }
        saved(actionKey)
        if (result.warning) { error.text = result.warning; return }
        if (initialPin !== pin.checked) {
            const issue = workbench.toggleShellPin(actionKey)
            if (issue) { error.text = "操作已保存，右键菜单未更新：" + issue; return }
        }
        close()
    }
    FileDialog {
        id: pickFile
        onAccepted: targetField.text = workbench.pathOf(selectedFile)
    }
    FolderDialog {
        id: pickFolder
        onAccepted: targetField.text = workbench.pathOf(selectedFolder)
    }
    AutomationDialog {
        id: automation
        onSaved: (startupValue, expressionValue, eventValues) => {
            editor.events = eventValues
            editor.startup = startupValue
            editor.schedule = expressionValue
        }
    }
    component LabelText: Text { color: Theme.muted; font.pixelSize: 13; Layout.preferredWidth: 76 }
    contentItem: ColumnLayout {
        spacing: 12
        Text { text: editor.preset ? "内置工具设置" : editor.actionKey ? "编辑操作" : "新建操作"; color: Theme.ink; font.pixelSize: 20; font.weight: Font.DemiBold }
        Basic.ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: scroll.availableWidth
                spacing: 12
                LabelText { text: "全局快捷键" }
                ChordInput {
                    id: chord
                    ownerKey: editor.actionKey
                    Layout.fillWidth: true
                    onChanged: sequence => { editor.hotkey = sequence; error.text = "" }
                }
                RowLayout {
                    LabelText { text: "名称" }
                    Field { id: nameField; objectName: "draftName"; Layout.fillWidth: true; readOnly: editor.preset; placeholderText: "例如，打开项目目录" }
                }
                RowLayout {
                    visible: !editor.preset
                    LabelText { text: "分组" }
                    Choice { id: groups; Layout.fillWidth: true }
                }
                RowLayout {
                    visible: !editor.actionKey
                    LabelText { text: "操作类型" }
                    Choice {
                        id: kind
                        Layout.fillWidth: true
                        model: [{label:"执行命令",key:"cmd"},{label:"打开应用",key:"app"},{label:"打开文件",key:"file"},
                            {label:"打开文件夹",key:"folder"},{label:"打开网址",key:"url"},{label:workbench.mac ? "执行 zsh 脚本" : "执行 PowerShell 脚本",key:"script"}]
                        onActivated: targetField.text = ""
                    }
                }
                RowLayout {
                    visible: kind.currentIndex > 0
                    Field { id: targetField; Layout.fillWidth: true; placeholderText: kind.currentValue === "url" ? "https://…" : "输入本地路径" }
                    WorkButton {
                        visible: kind.currentValue !== "url"
                        text: "选择…"
                        onClicked: kind.currentValue === "folder" ? pickFolder.open() : pickFile.open()
                    }
                }
                LabelText { text: "执行命令"; visible: !editor.builtin && kind.currentIndex === 0 }
                Basic.ScrollView {
                    visible: !editor.builtin && kind.currentIndex === 0
                    Layout.fillWidth: true
                    Layout.preferredHeight: 110
                    clip: true
                    background: Rectangle { color: Theme.inset; border.color: command.activeFocus ? Theme.accent : Theme.line; radius: 8 }
                    Basic.TextArea {
                        id: command
                        objectName: "draftCommand"
                        readOnly: editor.preset
                        placeholderText: "输入本地命令"
                        placeholderTextColor: Theme.muted
                        color: Theme.ink
                        textFormat: TextEdit.PlainText
                        font.family: Theme.mono
                        font.pixelSize: 13
                        wrapMode: TextEdit.WrapAnywhere
                        padding: 10
                        background: null
                    }
                }
                RowLayout {
                    LabelText { text: "自动运行" }
                    Text {
                        Layout.fillWidth: true
                        color: Theme.ink
                        font.pixelSize: 13
                        elide: Text.ElideRight
                        text: [editor.startup ? "应用启动" : "", editor.events.length ? editor.events.length + " 个事件" : "",
                               editor.schedule ? workbench.cronPreview(editor.schedule).label : ""].filter(Boolean).join(" · ") || "未开启"
                    }
                    WorkButton {
                        text: "设置"
                        onClicked: automation.openFor({key: editor.actionKey, name: nameField.text, runOnStartup: editor.startup, events: editor.events, schedule: editor.schedule})
                    }
                }
                McpPublication { id: publication; visible: !editor.preset; Layout.fillWidth: true }
                Toggle { id: pin; text: "固定到系统右键菜单"; visible: workbench.shellSupported }
                Toggle { id: advanced; text: "显示高级设置"; visible: !editor.builtin && !editor.preset && !kind.currentIndex }
                RowLayout {
                    visible: advanced.checked && advanced.visible
                    Choice {
                        id: shell
                        Layout.fillWidth: true
                        model: workbench.mac ? [{label:"zsh",key:"zsh"}] : [{label:"CMD",key:"cmd"},{label:"PowerShell",key:"powershell"}]
                    }
                    Toggle { id: keep; text: "在外部终端中运行" }
                }
                Choice {
                    id: terminal
                    Layout.fillWidth: true
                    visible: advanced.visible && advanced.checked && keep.checked && workbench.mac
                    model: [{label:"自动",key:"auto"},{label:"Ghostty",key:"ghostty"},{label:"Terminal",key:"terminal"},{label:"iTerm2",key:"iterm2"}]
                }
            }
        }
        Text { id: error; Layout.fillWidth: true; visible: !!text; color: Theme.error; textFormat: Text.PlainText; wrapMode: Text.Wrap; font.pixelSize: 13 }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            WorkButton { text: "取消"; onClicked: editor.close() }
            WorkButton { objectName: "saveDraft"; text: "保存"; primary: true; enabled: !editor.recording; onClicked: editor.save() }
        }
    }
}
