import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: view
    signal showActivity()
    spacing: 15
    Section {
        Layout.fillWidth: true
        title: "手机工具"
        description: "通过 USB 连接 Android 设备。请先开启 USB 调试并在手机上授权。"
    }
    Timer { interval: 6000; repeat: true; triggeredOnStart: true; running: view.visible && view.Window.window && view.Window.window.visible; onTriggered: workbench.checkPhone() }
    RowLayout {
        Text { Layout.fillWidth: true; text: workbench.phoneStatus; textFormat: Text.PlainText; color: workbench.connected ? Theme.accent : Theme.muted; wrapMode: Text.Wrap }
        WorkButton { text: "刷新"; onClicked: workbench.checkPhone() }
    }
    Repeater {
        model: [
            {"tag": "01 / SCRCPY", "title": "手机镜像", "description": "在电脑上显示并操作连接的 Android 手机。", "button": "启动镜像", "key": "mirror"},
            {"tag": "02 / ADB", "title": "快捷截屏", "description": "截取当前手机屏幕，并自动复制图片到剪贴板，方便直接粘贴。", "button": "截屏并复制", "key": "screenshot"},
            {"tag": "03 / ADB", "title": "手机 MCP", "description": "映射手机端口，并写入 Cursor、Claude Code 和 Codex 配置。", "button": "安装 MCP", "key": "mcp"},
            {"tag": "04 / GNIREHTET", "title": "共享网络", "description": "通过 USB 把电脑网络共享给手机。", "button": "启动共享", "key": "network"}
        ]
        delegate: Rectangle {
            id: device
            required property var modelData
            readonly property bool running: (modelData.key === "network" && workbench.sharing)
                || (modelData.key === "mirror" && workbench.mirroring)
            Layout.fillWidth: true
            Layout.preferredHeight: body.implicitHeight + 27
            color: Theme.panel
            border.color: Theme.line
            radius: 9
            RowLayout {
                id: body
                anchors.fill: parent
                anchors.margins: 14
                spacing: 10
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Text { text: device.modelData.tag; font.family: Theme.mono; color: Theme.accent; font.pixelSize: 11 }
                    Text { text: device.modelData.title; color: Theme.ink; font.pixelSize: 16; font.weight: Font.DemiBold }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: device.modelData.description; color: Theme.muted; font.pixelSize: 12 }
                }
                Text { visible: device.running; text: "运行中"; color: Theme.accent; font.pixelSize: 12 }
                WorkButton {
                    text: device.running ? "停止" : device.modelData.button
                    enabled: !workbench.busy && (device.running || workbench.connected)
                    primary: !device.running
                    onClicked: workbench.runDevice((device.running ? "stop-" : "") + device.modelData.key)
                }
            }
        }
    }
    WorkButton { text: "查看运行动态"; iconName: "arrow-right"; onClicked: view.showActivity() }
    Item { Layout.fillHeight: true }
}
