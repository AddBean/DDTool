import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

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
    background: Rectangle { color: Theme.panel; radius: 16; border.color: Theme.line }
    Basic.Overlay.modal: Rectangle { color: "#82000000" }
    property string actionKey
    property bool preset
    property bool builtin
    property bool recording: false
    property string hotkey
    property bool startup
    property string schedule
    property bool initialPin
    signal saved(string key)
    onClosed: workbench.setHotkeyRecording(false)
    function edit(item, group, duplicate) {
        actionKey = item && !duplicate ? item.key : ""
        preset = !!item && item.preset && !duplicate
        builtin = !!item && item.builtin
        nameField.text = item ? item.name + (duplicate ? " 副本" : "") : ""
        groups.model = workbench.actionTree.filter(a => a.groupRow && !a.preset)
            .map(a => ({label: a.group || "未分组", key: a.group}))
        groups.currentIndex = Math.max(0, groups.indexOfValue(group || ""))
        command.text = item ? item.command : ""
        shell.currentIndex = item && item.shell === "powershell" ? 1 : 0
        terminal.currentIndex = item ? Math.max(0, terminal.indexOfValue(item.terminal)) : 0
        keep.checked = !!item && item.keepTerminal
        hotkey = actionKey ? item.hotkey : ""
        startup = !!actionKey && item.runOnStartup
        schedule = actionKey ? item.schedule : ""
        initialPin = !!actionKey && workbench.shellConfig.targets.includes("action:" + actionKey)
        pin.checked = initialPin
        error.text = ""
        advanced.checked = keep.checked || shell.currentIndex > 0
        scroll.contentItem.contentY = 0
        open()
        if (!preset) nameField.forceActiveFocus()
    }
    function save() {
        const result = workbench.saveDraft({key: actionKey, name: nameField.text, group: groups.currentValue || "",
            command: command.text, keep: keep.checked, shell: shell.currentValue, terminal: terminal.currentValue,
            hotkey: hotkey, startup: startup, schedule: schedule})
        if (result.error) { error.text = result.error; return }
        actionKey = result.key
        saved(actionKey)
        if (initialPin !== pin.checked) {
            const issue = workbench.toggleShellPin(actionKey)
            if (issue) { error.text = "操作已保存，右键菜单未更新：" + issue; return }
        }
        close()
    }
    Connections {
        target: workbench
        function onCaptured(sequence) { editor.hotkey = sequence; error.text = "" }
        function onInvalidChord(message) { error.text = message }
        function onHotkeyRecordingChanged(active) { editor.recording = active }
    }
    AutomationDialog {
        id: automation
        onSaved: (startupValue, expressionValue) => {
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
                RowLayout {
                    LabelText { text: "名称" }
                    Field { id: nameField; objectName: "draftName"; Layout.fillWidth: true; readOnly: editor.preset; placeholderText: "例如，打开项目目录" }
                }
                RowLayout {
                    visible: !editor.preset
                    LabelText { text: "分组" }
                    Choice { id: groups; Layout.fillWidth: true }
                }
                LabelText { text: "执行命令"; visible: !editor.builtin }
                Basic.ScrollView {
                    visible: !editor.builtin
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
                    LabelText { text: "全局快捷键" }
                    WorkButton {
                        objectName: "recordChord"
                        Layout.fillWidth: true
                        text: editor.recording ? "按下组合键 · Esc 取消" : editor.hotkey ? workbench.hotkeyLabel(editor.hotkey) : "点击录制"
                        onClicked: { error.text = ""; workbench.setHotkeyRecording(!editor.recording) }
                        onActiveFocusChanged: if (!activeFocus && editor.recording) workbench.setHotkeyRecording(false)
                    }
                    WorkButton { quiet: true; text: "清除"; enabled: !!editor.hotkey && !editor.recording; onClicked: editor.hotkey = "" }
                }
                RowLayout {
                    LabelText { text: "自动运行" }
                    Text {
                        Layout.fillWidth: true
                        color: Theme.ink
                        font.pixelSize: 13
                        elide: Text.ElideRight
                        text: (editor.startup ? "启动时运行  " : "") + (editor.schedule ? workbench.cronPreview(editor.schedule).label : editor.startup ? "" : "未开启")
                    }
                    WorkButton {
                        text: "设置"
                        onClicked: automation.openFor({key: editor.actionKey, name: nameField.text, runOnStartup: editor.startup, schedule: editor.schedule})
                    }
                }
                Toggle { id: pin; text: "固定到系统右键菜单"; visible: workbench.shellSupported }
                Toggle { id: advanced; text: "显示高级设置"; visible: !editor.builtin && !editor.preset }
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
