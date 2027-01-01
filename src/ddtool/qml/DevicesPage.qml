import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs

ColumnLayout {
    id: view
    signal showActivity()
    signal showMirror()
    spacing: 15
    FileDialog {
        id: apk
        title: "选择要安装到手机的 APK"
        nameFilters: ["Android 安装包 (*.apk)"]
        onAccepted: {
            confirm.message = "将 " + workbench.pathOf(selectedFile) + " 安装到 " + workbench.phoneStatus + "。"
            confirm.open()
        }
    }
    Prompt { id: confirm; symbol: "smartphone"; title: "安装到手机？"; confirmText: "安装"; onAccepted: workbench.installApk(apk.selectedFile) }
    Timer { interval: 6000; repeat: true; triggeredOnStart: true; running: view.visible && view.Window.window && view.Window.window.visible; onTriggered: workbench.checkPhone() }
    RowLayout {
        Icon { name: "smartphone"; size: 28; tint: Theme.accent }
        Text { Layout.fillWidth: true; font.pixelSize: 16; text: workbench.phoneStatus; textFormat: Text.PlainText; color: workbench.connected ? Theme.accent : Theme.muted; wrapMode: Text.Wrap }
        WorkButton { text: "安装 APK"; enabled: workbench.connected && !workbench.busy; onClicked: apk.open() }
        WorkButton { text: "刷新"; onClicked: workbench.checkPhone() }
    }
    Repeater {
        model: [
            {"title": "移动开发", "description": "连接 Android 手机或打开 iPhone 投屏。", "button": "打开镜像", "key": "mirror"},
            {"title": "快捷截屏", "description": "截取当前手机屏幕，并自动复制图片到剪贴板，方便直接粘贴。", "button": "截屏并复制", "key": "screenshot"},
            {"title": "手机 MCP", "description": "映射手机端口，并写入 Cursor、Claude Code 和 Codex 配置。", "button": "安装 MCP", "key": "mcp"},
            {"title": "共享网络", "description": "通过 USB 把电脑网络共享给手机。", "button": "启动共享", "key": "network"}
        ]
        delegate: Rectangle {
            id: device
            required property var modelData
            readonly property bool running: (modelData.key === "network" && workbench.sharing)
                || (modelData.key === "mcp" && workbench.forwarding && workbench.connected)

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
                    Text { text: device.modelData.title; color: Theme.ink; font.pixelSize: 16; font.weight: Font.DemiBold }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: device.modelData.description; color: Theme.muted; font.pixelSize: 12 }
                }
                Text { visible: device.running; text: "运行中"; color: Theme.accent; font.pixelSize: 12 }
                WorkButton {
                    text: device.running ? "停止" : device.modelData.button
                    enabled: !workbench.busy && (device.modelData.key === "mirror" || device.running || workbench.connected)
                    primary: !device.running
                    onClicked: device.modelData.key === "mirror" ? view.showMirror() : workbench.runDevice((device.running ? "stop-" : "") + device.modelData.key)
                }
            }
        }
    }
    WorkButton { text: "查看运行动态"; iconName: "arrow-right"; onClicked: view.showActivity() }
    Item { Layout.fillHeight: true }
}
