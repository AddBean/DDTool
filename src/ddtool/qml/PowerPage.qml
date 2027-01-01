import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: view
    signal requestLock()
    required property var scroll
    spacing: 15
    Section {
        Layout.fillWidth: true
        title: "电源与锁屏"
        description: "为下载、调试等长时间任务临时保持电脑唤醒。"
    }
    Connections {
        target: workbench
        function onShowShutdown() {
            shutdownSettings.visible = true
            scroll.contentItem.contentY = 0
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: shutdownBody.implicitHeight + 32
        color: Theme.panel
        border.color: Theme.line
        radius: 10
        ColumnLayout {
            id: shutdownBody
            anchors.fill: parent
            anchors.margins: 16
            spacing: 10
            RowLayout {
                Text { text: "定时关机"; color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold }
                Item { Layout.fillWidth: true }
                WorkButton {
                    text: shutdownSettings.visible ? "收起" : "设置计划"
                    onClicked: shutdownSettings.visible = !shutdownSettings.visible
                }
                WorkButton { visible: workbench.shutdownActive; text: "取消计划"; onClicked: workbench.cancelShutdown() }
            }
            Text {
                Layout.fillWidth: true
                text: workbench.shutdownStatus
                color: workbench.shutdownActive ? Theme.accent : Theme.muted
                wrapMode: Text.Wrap
            }
            ColumnLayout {
                id: shutdownSettings
                objectName: "shutdownSettings"
                visible: false
                Layout.fillWidth: true
                spacing: 10
                RowLayout {
                    Choice {
                        id: cycle
                        Layout.preferredWidth: 148
                        Accessible.name: "关机周期"
                        model: [{key:"timer",label:"倒计时"}, {key:"once",label:"单次（最近一次）"},
                                {key:"daily",label:"每天"}, {key:"weekdays",label:"周一至周五"}, {key:"weekend",label:"周末"}]
                            .concat(Array.from("一二三四五六日", (day,i) => ({key:String(i+1),label:"每周"+day})))
                        onCurrentIndexChanged: errorText.text = ""
                    }
                    Field {
                        id: minutes
                        visible: cycle.currentValue === "timer"
                        Layout.preferredWidth: 90
                        text: "60"
                        validator: IntValidator { bottom: 1; top: 43200 }
                        Accessible.name: "倒计时分钟数"
                    }
                    Field {
                        id: clock
                        visible: !minutes.visible
                        Layout.preferredWidth: 90
                        text: "23:30"
                        validator: RegularExpressionValidator { regularExpression: /([01]?[0-9]|2[0-3]):[0-5][0-9]/ }
                        Accessible.name: "关机时间"
                    }
                    Text { text: minutes.visible ? "分钟后" : "时:分"; color: Theme.muted }
                    Item { Layout.fillWidth: true }
                    WorkButton {
                        primary: true
                        text: workbench.shutdownActive ? "替换计划" : "启用计划"
                        enabled: minutes.visible ? minutes.acceptableInput : clock.acceptableInput
                        onClicked: planPrompt.open()
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: "请保持应用运行和电脑唤醒。睡眠或退出期间错过的计划不会补执行。"
                    color: Theme.muted; wrapMode: Text.Wrap; font.pixelSize: 12
                }
                Text { id: errorText; visible: text !== ""; color: Theme.error }
            }
        }
    }
    Prompt {
        id: planPrompt
        title: "确认定时关机？"
        symbol: "power"
        message: (minutes.visible ? minutes.text + " 分钟后" : cycle.displayText + " " + clock.text)
            + " 将请求系统关机。请提前保存工作。" + (workbench.shutdownActive ? "这会替换当前关机计划。" : "")
        confirmText: "确认启用"
        danger: true
        onAccepted: errorText.text = workbench.scheduleShutdown(cycle.currentValue, minutes.visible ? minutes.text : clock.text)
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: body.implicitHeight + 34
        color: Theme.panel
        border.color: Theme.line
        radius: 10
        ColumnLayout {
            id: body
            anchors.fill: parent
            anchors.margins: 17
            spacing: 11
            Text { text: "防睡眠计时"; color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold }
            Text { Layout.fillWidth: true; text: workbench.powerStatus; color: workbench.powerActive ? Theme.accent : Theme.muted; font.pixelSize: 13; wrapMode: Text.Wrap }
            RowLayout {
                Text { text: "时长"; color: Theme.muted; font.pixelSize: 13 }
                Repeater {
                    model: workbench.durations
                    WorkButton {
                        required property var modelData
                        text: modelData.label
                        primary: duration.text === String(modelData.minutes)
                        onClicked: duration.text = String(modelData.minutes)
                    }
                }
                Item { Layout.fillWidth: true }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { text: "自定义分钟"; color: Theme.muted; font.pixelSize: 13 }
                Field {
                    id: duration
                    Layout.preferredWidth: 85
                    text: "60"
                    inputMethodHints: Qt.ImhDigitsOnly
                    validator: IntValidator { bottom: 1; top: workbench.maximumPowerMinutes }
                    Accessible.name: "自定义防睡眠分钟数"
                }
                Text { text: "到期后"; color: Theme.muted; font.pixelSize: 13 }
                Choice { id: endAction; Layout.fillWidth: true; model: workbench.endActions; Accessible.name: "计时结束动作" }
            }
            Toggle { id: allowDisplayOff; text: "允许显示器黑屏" }
            RowLayout {
                WorkButton {
                    text: workbench.powerActive ? "重新计时" : "开始防睡眠"
                    enabled: duration.acceptableInput
                    primary: true
                    onClicked: {
                        if (endAction.currentValue === "shutdown") shutdownPrompt.open()
                        else workbench.startPower(Number(duration.text), endAction.currentValue, allowDisplayOff.checked)
                    }
                }
                WorkButton { text: "停止"; enabled: workbench.powerActive; onClicked: workbench.stopPower() }
            }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: postpone.implicitHeight + 30
        color: Theme.panel
        border.color: Theme.line
        radius: 10
        RowLayout {
            id: postpone
            anchors.fill: parent
            anchors.margins: 15
            ColumnLayout {
                Layout.fillWidth: true
                Text { text: "推迟锁屏"; color: Theme.ink; font.pixelSize: 16; font.weight: Font.DemiBold }
                Text { text: "从现在起 1 小时后自动锁屏。再次点击重新计时。"; color: Theme.muted; font.pixelSize: 12 }
            }
            ColumnLayout {
                spacing: 8
                WorkButton { text: "立即锁屏"; primary: true; onClicked: view.requestLock() }
                WorkButton { text: "设为 1 小时"; onClicked: workbench.postponeLock() }
            }
        }
    }
    Item { Layout.fillHeight: true }
    Prompt {
        id: shutdownPrompt
        title: "确认定时关机？"
        symbol: "power"
        message: "防睡眠计时结束后会请求系统关机。请先保存工作。"
        confirmText: "开始计时"
        danger: true
        onAccepted: workbench.startPower(Number(duration.text), "shutdown", allowDisplayOff.checked)
    }
}
