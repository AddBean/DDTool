import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

Basic.Dialog {
    id: dialog
    objectName: "automationDialog"
    property string actionKey: ""
    property string actionName: ""
    property var weekdays: [false, true, false, false, false, false, false]
    readonly property var weekdayLabels: [{"day": 1, "label": "一"}, {"day": 2, "label": "二"}, {"day": 3, "label": "三"},
                                         {"day": 4, "label": "四"}, {"day": 5, "label": "五"}, {"day": 6, "label": "六"},
                                         {"day": 0, "label": "日"}]
    readonly property string mode: modeChoice.currentValue || "daily"
    readonly property string expression: scheduleToggle.checked ? (mode === "custom" ? cronField.text.trim() : build()) : ""
    readonly property var preview: expression ? workbench.cronPreview(expression) : ({"valid": true, "message": ""})
    signal saved()

    anchors.centerIn: Basic.Overlay.overlay
    width: 460
    modal: true
    padding: 18
    background: Rectangle { color: Theme.panel; border.color: Theme.line; radius: 11 }
    Basic.Overlay.modal: Rectangle { color: "#83090d0e" }
    header: Text {
        leftPadding: 18
        topPadding: 18
        rightPadding: 18
        text: "自动运行 · " + dialog.actionName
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
        if (!item) return
        actionKey = item.key
        actionName = item.name
        startupToggle.checked = item.runOnStartup
        scheduleToggle.checked = !!item.schedule
        intervalBox.value = 30
        minuteBox.value = 0
        hourBox.value = 9
        dayBox.value = 1
        weekdays = [false, true, false, false, false, false, false]
        load(item.schedule || "0 9 * * *")
        errorText.text = ""
        open()
    }

    contentItem: ColumnLayout {
        spacing: 10
        Toggle { id: startupToggle; text: "应用启动时自动运行" }
        Text {
            Layout.fillWidth: true
            text: "配合「设置 → 登录后启动并驻留托盘」，开机后会随应用自动执行。"
            color: Theme.muted
            font.pixelSize: 12
            wrapMode: Text.Wrap
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.line }
        Toggle { id: scheduleToggle; text: "定时运行" }
        GridLayout {
            Layout.fillWidth: true
            enabled: scheduleToggle.checked
            opacity: enabled ? 1 : 0.45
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
            Text { text: "Cron"; color: Theme.muted; font.pixelSize: 12 }
            Field {
                id: cronField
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
            text: dialog.preview.message
            color: dialog.preview.valid ? Theme.muted : Theme.error
            font.pixelSize: 12
            wrapMode: Text.Wrap
        }
        Text { id: errorText; Layout.fillWidth: true; visible: text !== ""; color: Theme.error; font.pixelSize: 12; wrapMode: Text.Wrap }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            WorkButton { text: "取消"; onClicked: dialog.close() }
            WorkButton {
                objectName: "saveAutomation"
                text: "保存"
                primary: true
                enabled: !scheduleToggle.checked || dialog.preview.valid
                onClicked: {
                    const error = workbench.setActionAutomation(dialog.actionKey, startupToggle.checked, dialog.expression)
                    if (error) { errorText.text = error; return }
                    dialog.close()
                    dialog.saved()
                }
            }
        }
    }
}
