import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic as Basic
import DDTool.Mirror 1.0

ColumnLayout {
    id: page
    objectName: "mirrorPage"
    property bool detached: false
    property bool pinned: true
    spacing: 12
    Connections {
        target: mirrorView
        function onChanged() { if (!mirrorView.ready) page.detached = false }
    }
    FileDialog {
        id: saveVideo
        title: "保存无声录屏"
        fileMode: FileDialog.SaveFile
        nameFilters: ["MP4 视频 (*.mp4)"]
        defaultSuffix: "mp4"
        onAccepted: mirrorView.record(selectedFile)
    }
    DropArea {
        Layout.fillWidth: true
        Layout.preferredHeight: 30
        visible: mirrorView.ready && mirrorView.android && !page.detached
        Text { anchors.centerIn: parent; color: Theme.muted; text: "拖放文件到此处发送  ·  点击画面后可输入，右键返回" }
        enabled: mirrorView.android && mirrorView.ready && !workbench.busy
        onDropped: drop => {
            if (drop.hasUrls && drop.urls.length === 1) {
                transfer.url = drop.urls[0]
                transfer.open()
            }
        }
    }
    Prompt {
        id: transfer
        property url url
        title: "发送到手机？"
        message: "将 " + workbench.pathOf(url) + " 复制到手机 Download 文件夹。已有同名文件会被覆盖。"
        onAccepted: mirrorView.push(url)
    }
    Window {
        id: popup
        objectName: "mirrorPopup"
        transientParent: null
        title: "豆荚工具 · 手机镜像"
        visible: page.detached
        color: Theme.canvas
        width: 380; height: 680
        minimumWidth: 320; minimumHeight: 300
        flags: Qt.Window | (page.pinned ? Qt.WindowStaysOnTopHint : 0)
        onClosing: event => { event.accepted = false; page.detached = false }
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 8
            ScreenArea { Layout.fillWidth: true; Layout.fillHeight: true }
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                WorkButton { visible: mirrorView.android; text: "返回"; onClicked: mirrorView.key(4) }
                WorkButton { visible: mirrorView.android; text: "主页"; onClicked: mirrorView.key(3) }
                WorkButton { text: page.pinned ? "取消置顶" : "置顶"; onClicked: page.pinned = !page.pinned }
                WorkButton { text: "收回"; onClicked: page.detached = false }
            }
        }
    }
    component ScreenArea: Item {
        id: area
        MirrorSurface {
            id: screen
            objectName: "mirrorScreen"
            anchors.centerIn: parent
            width: Math.min(area.width, area.height * mirrorView.aspect)
            height: width / mirrorView.aspect
            onVisibleChanged: if (visible) refresh()
            Connections {
                target: mirrorView
                function onFrame() { if (screen.visible) screen.refresh() }
            }
            Keys.onPressed: event => {
                if (event.matches(StandardKey.Paste)) mirrorView.pasteClipboard()
                else if (event.key === Qt.Key_Escape) mirrorView.key(4)
                else if (event.key === Qt.Key_Backspace) mirrorView.key(67)
                else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) mirrorView.key(66)
                else if (event.text && !(event.modifiers & (Qt.ControlModifier | Qt.MetaModifier))) mirrorView.typeText(event.text)
                else return
                event.accepted = true
            }
            MouseArea {
                enabled: mirrorView.android
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                preventStealing: true
                function send(action, m) { mirrorView.pointer(action, m.x / width, m.y / height) }
                onPressed: m => {
                    screen.forceActiveFocus()
                    if (m.button === Qt.RightButton) mirrorView.key(4)
                    else send(0, m)
                }
                onPositionChanged: m => { if (pressedButtons & Qt.LeftButton) send(2, m) }
                onReleased: m => { if (m.button === Qt.LeftButton) send(1, m) }
                onCanceled: mirrorView.pointer(1, mouseX / width, mouseY / height)
            }
        }
    }
    RowLayout {
        Text {
            Layout.fillWidth: true
            color: mirrorView.ready ? Theme.accent : Theme.ink
            font.pixelSize: 14
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            text: mirrorView.status || "选择设备连接方式"
        }
        WorkButton {
            visible: mirrorView.ready
            text: mirrorView.recording ? "结束录屏" : "录屏"
            onClicked: mirrorView.recording ? mirrorView.finishRecording() : saveVideo.open()
        }
        WorkButton {
            visible: mirrorView.ready
            text: page.detached ? "收回小窗" : "独立小窗"
            onClicked: page.detached = !page.detached
        }
        WorkButton {
            visible: workbench.mirroring
            text: mirrorView.active ? "断开" : "关闭备用窗口"
            danger: true
            onClicked: workbench.runDevice("stop-mirror")
        }
    }
    RowLayout {
        visible: mirrorView.ready && !page.detached
        Layout.fillHeight: true
        ScreenArea { Layout.fillWidth: true; Layout.fillHeight: true }
        ColumnLayout {
            WorkButton { visible: mirrorView.android; text: "返回"; onClicked: mirrorView.key(4) }
            WorkButton { visible: mirrorView.android; text: "主页"; onClicked: mirrorView.key(3) }
            WorkButton { visible: mirrorView.android; text: "任务"; onClicked: mirrorView.key(187) }
            WorkButton { visible: mirrorView.android; text: "复制到电脑"; onClicked: mirrorView.copyClipboard() }
            WorkButton { visible: mirrorView.android; text: "粘贴到手机"; onClicked: mirrorView.pasteClipboard() }
            WorkButton { text: "截图"; onClicked: mirrorView.screenshot() }
        }
    }
    Item {
        visible: mirrorView.active && (!mirrorView.ready || page.detached)
        Layout.fillWidth: true; Layout.fillHeight: true
        Text { anchors.centerIn: parent; color: Theme.muted; text: page.detached ? "正在小窗中显示" : "正在准备镜像…" }
    }
    Prompt {
        id: remove
        title: "移除下载的组件？"
        message: "仅删除豆荚工具下载的解码器和 ADB。下次连接时将重新下载。"
        confirmText: "移除"
        onAccepted: mirrorView.uninstall()
    }
    Basic.ScrollView {
        id: scroll
        visible: !mirrorView.active
        Layout.fillWidth: true; Layout.fillHeight: true
        clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: scroll.availableWidth
            spacing: 14
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: android.implicitHeight + 36
                color: Theme.panel; radius: 12; border.color: Theme.line
                ColumnLayout {
                    id: android
                    anchors.fill: parent; anchors.margins: 18; spacing: 12
                    Text { text: "Android"; font.pixelSize: 18; font.bold: true; color: Theme.ink }
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted
                        text: "连接一台手机，打开 USB 调试并允许这台电脑访问。首次使用会按需下载 ADB 和视频解码器。"
                    }
                    RowLayout {
                        enabled: !workbench.busy && !workbench.mirroring
                        WorkButton { primary: true; text: "启动镜像"; onClicked: mirrorView.start() }
                        WorkButton { text: "备用窗口"; onClicked: workbench.runDevice("mirror") }
                        WorkButton { text: "无线连接"; onClicked: wifi.visible = !wifi.visible }
                    }
                    ColumnLayout {
                        id: wifi
                        visible: false
                        Text {
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted
                            text: "在手机的无线调试中选择配对码配对。配对成功后，改填无线调试主页的地址和端口，留空配对码再连接。"
                        }
                        RowLayout {
                            Field { id: endpoint; text: mirrorView.lastAddress; Layout.fillWidth: true; placeholderText: "IP 地址:端口" }
                            Field { id: pin; Layout.preferredWidth: 106; maximumLength: 6; placeholderText: "配对码"; echoMode: TextInput.Password }
                            WorkButton {
                                text: pin.text ? "配对" : "连接"
                                enabled: !workbench.busy && endpoint.text !== ""
                                onClicked: { mirrorView.wireless(endpoint.text, pin.text); pin.clear() }
                            }
                        }
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: apple.implicitHeight + 36
                color: Theme.panel; radius: 12; border.color: Theme.line
                RowLayout {
                    id: apple
                    anchors.fill: parent; anchors.margins: 18
                    ColumnLayout {
                        Text { text: "iPhone"; font.pixelSize: 18; font.bold: true; color: Theme.ink }
                        Text {
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted
                            text: "同一网络下使用 AirPlay 投屏，仅观看。需另装 UxPlay 和 GStreamer。" + (mirrorView.mac ? " 支持 iPhone 镜像的 Mac 也可以使用系统窗口操控。" : "")
                        }
                    }
                    ColumnLayout {
                        WorkButton { text: "AirPlay 测试版"; enabled: !workbench.busy && !workbench.mirroring; onClicked: mirrorView.airplay() }
                        WorkButton { visible: mirrorView.mac; text: "系统镜像"; onClicked: mirrorView.iphone() }
                    }
                }
            }
            WorkButton { quiet: true; text: "移除下载的组件"; enabled: !workbench.busy && !workbench.mirroring; onClicked: remove.open() }
        }
    }
}
