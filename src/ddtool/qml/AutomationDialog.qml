import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

Basic.Dialog {
    id: dialog
    objectName: standalone ? "scheduleEditor" : "automationDialog"
    property bool standalone: false
    property bool adding: false
    property bool writeCode: false
    property var original: null
    readonly property var available: workbench.actionItems.filter(a => !a.schedule && !a.runOnStartup && !a.events.length)
    readonly property bool invalidDays: scheduleToggle.checked && mode === "weekly" && !weekdays.includes(true)
    readonly property bool invalidTime: scheduleToggle.checked && (!expression || !preview.valid || invalidDays)

    property string actionKey: ""
    property string actionName: ""
    property var weekdays: [false, true, false, false, false, false, false]
    readonly property var weekdayLabels: [{"day": 1, "label": "一"}, {"day": 2, "label": "二"}, {"day": 3, "label": "三"},
                                         {"day": 4, "label": "四"}, {"day": 5, "label": "五"}, {"day": 6, "label": "六"},
                                         {"day": 0, "label": "日"}]
    readonly property string mode: modeChoice.currentValue || "daily"
    readonly property string expression: scheduleToggle.checked ? (mode === "custom" ? cronField.text.trim() : build()) : ""
    readonly property var preview: expression ? workbench.cronPreview(expression) : ({"valid": true, "message": ""})
    property var events: []
    signal saved(bool startupValue, string expressionValue, var eventValues)

    anchors.centerIn: Basic.Overlay.overlay
    implicitWidth: 540
    width: Math.min(540, parent.width - 44)
    height: Math.min((Basic.Overlay.overlay?.height || parent.height) - 40, form.implicitHeight + header.implicitHeight + buttons.implicitHeight + 70)
    focus: true
    closePolicy: Basic.Popup.CloseOnEscape
    modal: true
    padding: 18
    background: FloatingPanel { radius: 16; color: Theme.surface }
    Basic.Overlay.modal: Rectangle { color: "#83090d0e" }
    header: Text {
        leftPadding: 18
        topPadding: 18
        rightPadding: 18
        textFormat: Text.PlainText
        text: dialog.adding ? "添加自动化" : "自动运行 · " + dialog.actionName
        elide: Text.ElideRight
        color: Theme.ink
        font.pixelSize: 18
        font.weight: Font.DemiBold
    }

    function build() {
        const minute = minuteBox.value, hour = hourBox.value
        if (mode === "interval") return "*/" + intervalBox.value + " * * * *"
        if (mode === "hourly") return minute + " * * * *"
        if (mode === "daily") return minute + " " + hour + " * * *"
        if (mode === "weekly") {
            const days = []
            for (let day = 0; day < 7; ++day) if (weekdays[day]) days.push(day)
            return minute + " " + hour + " * * " + (days.length ? days.join(",") : "1")
        }
        return minute + " " + hour + " " + dayBox.value + " * *"
    }

    function load(expression) {
        const parts = expression.split(/\s+/)
        const numeric = text => /^\d+$/.test(text)
        const custom = () => {
            modeChoice.currentIndex = modeChoice.indexOfValue("custom")
            cronField.text = expression
        }
        modeChoice.currentIndex = modeChoice.indexOfValue("daily")
        if (parts.length !== 5) return custom()
        const [minute, hour, day, month, weekday] = parts
        if (minute.startsWith("*/") && numeric(minute.slice(2)) && hour === "*" && day === "*" && month === "*" && weekday === "*") {
            intervalBox.value = parseInt(minute.slice(2))
            modeChoice.currentIndex = modeChoice.indexOfValue("interval")
            return
        }
        if (!numeric(minute) || month !== "*") return custom()
        minuteBox.value = parseInt(minute)
        if (hour === "*" && day === "*" && weekday === "*") {
            modeChoice.currentIndex = modeChoice.indexOfValue("hourly")
            return
        }
        if (!numeric(hour)) return custom()
        hourBox.value = parseInt(hour)
        if (day === "*" && weekday === "*") return
        if (day === "*" && /^\d(,\d)*$/.test(weekday)) {
            const selected = [false, false, false, false, false, false, false]
            weekday.split(",").forEach(value => selected[parseInt(value) % 7] = true)
            weekdays = selected
            modeChoice.currentIndex = modeChoice.indexOfValue("weekly")
            return
        }
        if (weekday === "*" && numeric(day)) {
            dayBox.value = parseInt(day)
            modeChoice.currentIndex = modeChoice.indexOfValue("monthly")
            return
        }
        custom()
    }

    function openFor(item) {
        original = item || null
        adding = standalone && !item
        writeCode = adding ? !available.length : standalone && !item.preset && item.menuPath === "自动化"
        actionKey = item?.key || ""
        actionName = item?.name || ""
        targets.currentIndex = 0
        scriptName.text = adding ? "" : actionName
        code.text = writeCode && item ? item.command : ""
        shell.currentIndex = !workbench.mac && item?.shell === "powershell" ? 1 : 0
        startupToggle.checked = !!item?.runOnStartup
        events = item?.events || []
        scheduleToggle.checked = !!item?.schedule
        intervalBox.value = 30
        minuteBox.value = 0
        hourBox.value = 9
        dayBox.value = 1
        weekdays = [false, true, false, false, false, false, false]
        load(item?.schedule || "0 9 * * *")
        errorText.text = ""
        scroll.contentItem.contentY = 0
        open()
    }

    function submit() {
        errorText.text = ""
        if (!standalone) {
            saved(startupToggle.checked, expression, events)
        } else if (writeCode) {
            const result = workbench.saveDraft({
                key: actionKey, name: scriptName.text, group: "自动化", command: code.text,
                keep: original?.keepTerminal || false, terminal: original?.terminal || "auto",
                shell: shell.currentValue, hotkey: original?.hotkey || "",
                startup: startupToggle.checked, schedule: expression, events: events
            })
            if (result.error) { errorText.text = result.error; return }
            if (result.warning) { errorText.text = result.warning; return }
        } else {
            const key = adding ? targets.currentValue : actionKey
            if (!key) { errorText.text = "请选择要执行的指令。"; return }
            const issue = workbench.setActionAutomation(key, startupToggle.checked, expression, events)
            if (issue) { errorText.text = issue; return }
        }
        close()
    }

    contentItem: ColumnLayout {
        spacing: 10
        Basic.ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                id: form
                width: scroll.availableWidth
                spacing: 11
                RowLayout {
                    visible: dialog.adding
                    WorkButton {
                        Layout.fillWidth: true
                        text: "已有指令"
                        iconName: "terminal"
                        primary: !dialog.writeCode
                        enabled: !!dialog.available.length
                        onClicked: { dialog.writeCode = false; errorText.text = "" }
                    }
                    WorkButton {
                        objectName: dialog.standalone ? "writeAutomationCode" : ""
                        Layout.fillWidth: true
                        text: "直接写代码"
                        iconName: "plus"
                        primary: dialog.writeCode
                        onClicked: { dialog.writeCode = true; errorText.text = "" }
                    }
                }
                Choice {
                    id: targets
                    objectName: dialog.standalone ? "scheduleTarget" : ""
                    visible: dialog.adding && !dialog.writeCode
                    Layout.fillWidth: true
                    Accessible.name: "选择已有指令"
                    model: [{key:"", label:"请选择指令…"}].concat(dialog.available.map(a => ({
                        key:a.key, label:a.group + "  /  " + a.name
                    })))
                }
                Text {
                    visible: dialog.adding && !dialog.writeCode
                    text: "已设自动化的指令可在任务列表中直接编辑。"
                    font.pixelSize: 12
                    color: Theme.muted
                }
                RowLayout {
                    visible: dialog.writeCode
                    Field { id: scriptName; objectName: dialog.standalone ? "scheduleName" : ""; Layout.fillWidth: true; placeholderText: "任务名称" }
                    Choice {
                        id: shell
                        Layout.preferredWidth: 142
                        Accessible.name: "脚本解释器"
                        model: workbench.mac ? [{label:"zsh",key:"zsh"}] : [{label:"CMD",key:"cmd"},{label:"PowerShell",key:"powershell"}]
                    }
                }
                Basic.ScrollView {
                    visible: dialog.writeCode
                    Layout.fillWidth: true
                    Layout.preferredHeight: 108
                    clip: true
                    background: Rectangle { radius: 9; color: Theme.inset; border.color: code.activeFocus ? Theme.accent : Theme.line }
                    Basic.TextArea {
                        id: code
                        objectName: dialog.standalone ? "scheduleCode" : ""
                        placeholderText: "输入要执行的命令，支持多行"
                        placeholderTextColor: Theme.muted
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.WrapAnywhere
                        font.family: Theme.mono
                        color: Theme.ink
                        padding: 11
                        background: null
                    }
                }
                Text {
                    visible: dialog.writeCode
                    color: Theme.muted
                    font.pixelSize: 12
                    text: "代码将保存到工具库的「自动化」分组，保存时不会执行。"
                }
                Rectangle { visible: dialog.standalone; Layout.fillWidth: true; implicitHeight: 1; color: Theme.line }
                RowLayout {
                    spacing: 24
                    Toggle { id: startupToggle; text: "应用启动时运行" }
                    Toggle { id: scheduleToggle; objectName: dialog.standalone ? "scheduleToggle" : ""; text: "定时运行" }
                }
                GridLayout {
                    Layout.fillWidth: true
                    visible: scheduleToggle.checked
                    columns: 2
                    columnSpacing: 10
                    rowSpacing: 8
                    Text { text: "频率"; color: Theme.muted; font.pixelSize: 12 }
                    Choice {
                        id: modeChoice
                        Layout.fillWidth: true
                        Accessible.name: "定时频率"
                        model: [{"key": "interval", "label": "每隔 N 分钟"}, {"key": "hourly", "label": "每小时"},
                                {"key": "daily", "label": "每天"}, {"key": "weekly", "label": "每周"},
                                {"key": "monthly", "label": "每月"}, {"key": "custom", "label": "自定义 Cron"}]
                    }
                    Text { visible: dialog.mode === "interval"; text: "间隔"; color: Theme.muted; font.pixelSize: 12 }
                    RowLayout {
                        visible: dialog.mode === "interval"
                        NumberBox { id: intervalBox; from: 1; to: 59; value: 30 }
                        Text { text: "分钟"; color: Theme.muted }
                    }
                    Text { visible: dialog.mode === "weekly"; text: "星期"; color: Theme.muted; font.pixelSize: 12 }
                    RowLayout {
                        visible: dialog.mode === "weekly"
                        spacing: 4
                        Repeater {
                            model: dialog.weekdayLabels
                            WorkButton {
                                required property var modelData
                                implicitWidth: 36
                                text: modelData.label
                                primary: dialog.weekdays[modelData.day]
                                onClicked: {
                                    const next = dialog.weekdays.slice()
                                    next[modelData.day] = !next[modelData.day]
                                    dialog.weekdays = next
                                }
                            }
                        }
                    }
                    Text { visible: dialog.mode === "monthly"; text: "日期"; color: Theme.muted; font.pixelSize: 12 }
                    RowLayout {
                        visible: dialog.mode === "monthly"
                        NumberBox { id: dayBox; from: 1; to: 31; value: 1 }
                        Text { text: "日"; color: Theme.muted }
                    }
                    Text {
                        visible: ["hourly", "daily", "weekly", "monthly"].includes(dialog.mode)
                        text: "时间"; color: Theme.muted; font.pixelSize: 12
                    }
                    RowLayout {
                        visible: ["hourly", "daily", "weekly", "monthly"].includes(dialog.mode)
                        NumberBox { id: hourBox; from: 0; to: 23; value: 9; visible: dialog.mode !== "hourly" }
                        Text { text: "时"; color: Theme.muted; visible: dialog.mode !== "hourly" }
                        NumberBox { id: minuteBox; from: 0; to: 59; value: 0 }
                        Text { text: dialog.mode === "hourly" ? "分（每小时）" : "分"; color: Theme.muted }
                    }
                    Text { visible: dialog.mode === "custom"; text: "Cron"; color: Theme.muted; font.pixelSize: 12 }
                    Field {
                        id: cronField
                        visible: dialog.mode === "custom"
                        Layout.fillWidth: true
                        readOnly: dialog.mode !== "custom"
                        font.family: Theme.mono
                        placeholderText: "分 时 日 月 周，例如 0 9 * * 1-5"
                        Accessible.name: "Cron 表达式"
                        Binding on text {
                            when: dialog.mode !== "custom"
                            value: dialog.build()
                            restoreMode: Binding.RestoreNone
                        }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    visible: scheduleToggle.checked
                    text: dialog.invalidDays ? "请选择至少一天" : !dialog.expression ? "请输入 Cron 表达式" : dialog.preview.message
                    color: dialog.invalidTime ? Theme.error : Theme.muted
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                }
                Text { text: "事件触发 · 可多选，任一发生时运行"; color: Theme.muted; font.pixelSize: 12 }
                Repeater {
                    model: workbench.eventGroups
                    delegate: ColumnLayout {
                        id: group
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 3
                        Text { text: group.modelData.title; color: Theme.ink; font.weight: Font.DemiBold; font.pixelSize: 13 }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: width < 420 ? 2 : 3
                            rowSpacing: 1
                            columnSpacing: 8
                            Repeater {
                                model: group.modelData.items
                                delegate: Toggle {
                                    required property var modelData
                                    objectName: dialog.standalone ? "event_" + modelData.key : ""
                                    Layout.fillWidth: true
                                    text: modelData.label
                                    checked: dialog.events.includes(modelData.key)
                                    onToggled: dialog.events = checked ? dialog.events.concat([modelData.key])
                                                                       : dialog.events.filter(key => key !== modelData.key)
                                }
                            }
                        }
                    }
                }
                Text {
                    visible: !scheduleToggle.checked && !startupToggle.checked && !dialog.events.length
                    text: dialog.adding ? "请至少选择一种触发方式" : "保存后将关闭自动运行，保留原指令。"
                    color: Theme.muted
                    font.pixelSize: 12
                }
            }
        }
        Text { id: errorText; Layout.fillWidth: true; visible: !!text; textFormat: Text.PlainText; color: Theme.error; font.pixelSize: 12; wrapMode: Text.Wrap }
        RowLayout {
            id: buttons
            Layout.alignment: Qt.AlignRight
            WorkButton { text: "取消"; quiet: true; onClicked: dialog.close() }
            WorkButton {
                objectName: dialog.standalone ? "commitSchedule" : "saveAutomation"
                text: dialog.adding ? "添加任务" : dialog.standalone ? "保存" : "完成"
                primary: true
                enabled: !dialog.invalidTime && (!dialog.adding || (startupToggle.checked || scheduleToggle.checked || dialog.events.length > 0)
                    && (dialog.writeCode ? !!scriptName.text.trim() && !!code.text.trim() : !!targets.currentValue))
                onClicked: dialog.submit()
            }
        }
    }
}
