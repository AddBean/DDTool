import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

Basic.ScrollView {
    id: panel
    objectName: "hotspotPanel"
    contentWidth: availableWidth
    clip: true
    readonly property var info: hotspot.status
    readonly property bool online: info.state === "On"
    readonly property bool waiting: info.busy && info.target !== ""
    readonly property bool known: online || info.state === "Off"
    Timer {
        interval: 15000
        repeat: true; triggeredOnStart: true
        running: hotspot.supported && panel.visible && panel.Window.window && panel.Window.window.visible
        onTriggered: hotspot.request("")
    }
    component Label: Text {
        Layout.fillWidth: true
        color: Theme.muted; font.pixelSize: 13
        textFormat: Text.PlainText; wrapMode: Text.Wrap
    }
    component Stat: ColumnLayout {
        required property string title
        required property string value
        Layout.fillWidth: true; Layout.preferredWidth: 1
        spacing: 6
        Label { text: parent.title }
        Label {
            text: parent.value || "—"
            color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold
            maximumLineCount: 2; elide: Text.ElideRight
            Basic.ToolTip.visible: truncated && hover.hovered
            Basic.ToolTip.text: text
            HoverHandler { id: hover }
        }
    }
    ColumnLayout {
        width: panel.availableWidth
        spacing: 16
        RowLayout {
            Section {
                Layout.fillWidth: true
                title: "移动热点"
                description: "把这台 Windows 电脑的网络共享给其他设备。"
            }
            WorkButton {
                iconName: "refresh"; text: panel.info.busy && !panel.waiting ? "检测中" : "刷新"
                enabled: !panel.info.busy; onClicked: hotspot.request("")
            }
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: contents.implicitHeight + 40
            radius: 14; color: Theme.panel; border.color: Theme.line
            ColumnLayout {
                id: contents
                anchors.fill: parent; anchors.margins: 20; spacing: 18
                RowLayout {
                    spacing: 14
                    Rectangle {
                        implicitWidth: 50; implicitHeight: 50; radius: 15
                        color: panel.online ? Theme.accentWash : Theme.inset
                        Icon { anchors.centerIn: parent; name: "wifi"; size: 26; tint: panel.online ? Theme.accent : Theme.muted }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Label {
                            font.pixelSize: 18; font.weight: Font.DemiBold; color: Theme.ink
                            text: panel.waiting ? (panel.info.target === "On" ? "正在开启…" : "正在关闭…")
                                : panel.online ? "热点已开启" : panel.known ? "热点已关闭"
                                : panel.info.state === "InTransition" ? "系统正在切换热点"
                                : panel.info.busy ? "正在检测…" : "热点状态未知"
                        }
                        Label { text: "面板打开时每 15 秒更新一次" }
                    }
                    WorkButton {
                        objectName: "toggleHotspot"
                        visible: panel.known
                        primary: !panel.online; danger: panel.online
                        text: panel.online ? "关闭热点" : "开启热点"
                        enabled: !panel.info.busy
                        onClicked: hotspot.request(panel.online ? "Off" : "On")
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                RowLayout {
                    spacing: 16
                    Stat { title: "热点名称"; value: panel.info.ssid }
                    Stat { title: "共享来源"; value: panel.info.source }
                    Stat {
                        title: "已连接设备"
                        value: panel.known ? panel.info.clients + (panel.info.limit ? " / " + panel.info.limit : "") : ""
                    }
                }
                Label { visible: text !== ""; color: Theme.error; text: panel.info.error }
            }
        }
        RowLayout {
            ColumnLayout {
                Layout.fillWidth: true
                Label { text: "热点设置"; color: Theme.ink; font.weight: Font.DemiBold; font.pixelSize: 15 }
                Label { text: "在 Windows 中修改名称、密码、共享方式和节能选项。" }
            }
            WorkButton { text: "打开系统设置"; iconName: "arrow-up-right"; onClicked: hotspot.settings() }
        }
        Label { text: "无人连接时热点自动关闭？请检查 Windows 热点设置中的节能选项。" }
    }
}
