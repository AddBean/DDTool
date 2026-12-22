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
    spacing: 10
    property bool focused: false
    property string section: ""
    property bool macro: false
    property bool marking: false
    readonly property var notes: mirrorView.annotations
    readonly property var marks: notes.state
    onMarkingChanged: if (!marking) notes.cancel()
    readonly property bool managing: section !== ""
    onVisibleChanged: if (!visible) gestures.stop()
    Connections {
        target: page.Window.window
        function onVisibleChanged() { if (!page.Window.window.visible) gestures.stop() }
    }
    Timer {
        interval: 5000; repeat: true; triggeredOnStart: true
        running: page.visible && mirrorView.android && mirrorView.ready
        onTriggered: workbench.checkPhone()
    }
    readonly property bool shortWindow: height < 495
    Connections {
        target: mirrorView
        function onChanged() {
            if (mirrorView.ready) return
            page.detached = false
            page.focused = false
            page.section = ""
            page.marking = false
            page.macro = false
            replay.close()
            transfer.close()
        }
    }
    FileDialog {
        id: saveVideo
        title: "保存无声录屏"
        fileMode: FileDialog.SaveFile
        nameFilters: ["MP4 视频 (*.mp4)"]
        defaultSuffix: "mp4"
        onAccepted: mirrorView.record(selectedFile)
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
        title: "豆荚工具 · " + (mirrorView.recording ? "录制中 " + mirrorView.elapsed : mirrorView.device)
        visible: page.detached
        color: Theme.canvas
        width: 380; height: 680
        minimumWidth: 350; minimumHeight: 300
        flags: Qt.Window | (page.pinned ? Qt.WindowStaysOnTopHint : 0)
        onClosing: event => { event.accepted = false; page.detached = false }
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 8
            MarkBar { visible: mirrorView.android }
            ScreenArea { Layout.fillWidth: true; Layout.fillHeight: true }
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                WorkButton { visible: mirrorView.android; text: "返回"; onClicked: mirrorView.key(4) }
                WorkButton { visible: mirrorView.android; text: "主页"; onClicked: mirrorView.key(3) }
                WorkButton { iconName: "camera"; Accessible.name: "复制截图"; onClicked: mirrorView.screenshot() }
                WorkButton { text: page.pinned ? "取消置顶" : "置顶"; onClicked: page.pinned = !page.pinned }
                WorkButton { text: "收回"; onClicked: page.detached = false }
            }
        }
    }
    component MarkBar: RowLayout {
        Layout.fillWidth: true
        WorkButton {
            objectName: "markToggle"
            text: page.marking ? "退出标注" : "UI 标注"
            primary: page.marking
            enabled: gestures.state === "idle"
            onClicked: page.marking = !page.marking
        }
        Text {
            Layout.fillWidth: true; elide: Text.ElideRight
            color: Theme.muted; font.pixelSize: 12; textFormat: Text.PlainText
            text: page.marking ? (page.marks.message || "右键点选 · 回车保存") + (page.marks.app ? "  ·  " + page.marks.app : "") : ""
        }
        WorkButton {
            visible: page.marking
            objectName: "markList"
            text: "列表 · " + page.marks.todo
            onClicked: history.open()
        }
        WorkButton {
            visible: page.marking
            enabled: page.marks.todo > 0 && !page.marks.busy
            primary: true
            text: "复制给 AI"
            onClicked: page.notes.copy()
        }
        AnnotationList { id: history; store: page.notes }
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
                function onFrame() { if (screen.visible && !editor.visible) screen.refresh() }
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
                    if (m.button === Qt.RightButton && page.marking) {
                        editor.pick(m.x / width, m.y / height)
                        return
                    }
                    if (m.button === Qt.RightButton) mirrorView.key(4)
                    else send(0, m)
                }
                onPositionChanged: m => { if (pressedButtons & Qt.LeftButton) send(2, m) }
                onReleased: m => { if (m.button === Qt.LeftButton) send(1, m) }
                onCanceled: if (!editor.visible) mirrorView.pointer(1, mouseX / width, mouseY / height)
            }
            AnnotationEditor {
                id: editor
                store: page.notes
                host: area
                active: page.marking && screen.visible
                onClosed: { screen.refresh(); screen.forceActiveFocus() }
            }
        }
    }
    FileDialog {
        id: saveImage
        title: "保存截图"; fileMode: FileDialog.SaveFile
        nameFilters: ["PNG 图片 (*.png)"]; defaultSuffix: "png"
        onAccepted: mirrorView.saveScreenshot(selectedFile)
    }
    FileDialog {
        id: sendFile
        title: "选择要发送到手机的文件"
        onAccepted: { transfer.url = selectedFile; transfer.open() }
    }
    MirrorConnect {
        visible: !mirrorView.active
        Layout.fillWidth: true; Layout.fillHeight: true
    }
    RowLayout {
        visible: mirrorView.active
        spacing: 9
        Rectangle {
            width: 9; height: 9; radius: 5
            color: mirrorView.recording ? Theme.error : mirrorView.ready ? Theme.accent : Theme.muted
        }
        ColumnLayout {
            Layout.fillWidth: true; spacing: 3
            Text {
                Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                text: mirrorView.ready ? mirrorView.device : "准备镜像"
                color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold
            }
            Text {
                Layout.fillWidth: true; elide: Text.ElideRight
                visible: mirrorView.ready
                text: mirrorView.resolution + "   ·   " + (mirrorView.fps < 0 ? "采样中" : mirrorView.fps === 0 ? "画面静止" : mirrorView.fps + " fps") + "   ·   " + (mirrorView.recording ? "录制 " : "") + mirrorView.elapsed
                color: mirrorView.recording ? Theme.error : Theme.muted; font.pixelSize: 12
            }
        }
        WorkButton {
            visible: mirrorView.ready && !page.detached && !page.managing
            enabled: gestures.state === "idle"
            text: page.focused ? "显示工具" : "专注"
            iconName: page.focused ? "minimize-2" : "maximize-2"
            onClicked: page.focused = !page.focused
        }
        WorkButton {
            visible: mirrorView.ready && !page.managing && gestures.state === "idle"
            iconName: "arrow-up-right"
            text: page.detached ? "收回小窗" : "独立小窗"
            onClicked: page.detached = !page.detached
        }
        WorkButton {
            visible: mirrorView.ready
            iconName: "record"; danger: mirrorView.recording
            text: mirrorView.recording ? "结束录屏" : "录屏"
            onClicked: mirrorView.recording ? mirrorView.finishRecording() : saveVideo.open()
        }
        WorkButton {
            text: mirrorView.ready ? "断开" : "取消"
            danger: true; onClicked: mirrorView.stop()
        }
    }
    RowLayout {
        visible: mirrorView.android && mirrorView.ready && !page.detached && !page.focused
        spacing: 4
        Repeater {
            model: [{key:"", name:"镜像"}, {key:"apps", name:"应用"}, {key:"files", name:"文件"}, {key:"info", name:"设备信息"}]
            WorkButton {
                required property var modelData
                text: modelData.name; primary: page.section === modelData.key
                quiet: !primary; enabled: !workbench.busy && gestures.state === "idle"
                onClicked: { page.macro = false; page.section = modelData.key }
            }
        }
        Item { Layout.fillWidth: true }
        WorkButton {
            objectName: "markToggle"
            visible: !page.managing && !page.macro && !page.marking
            enabled: gestures.state === "idle"
            text: "UI 标注"
            onClicked: page.marking = true
        }
        WorkButton {
            visible: !page.managing && !page.marking
            text: page.macro ? "收起回放" : "操作回放"
            enabled: gestures.state === "idle"
            onClicked: { page.marking = false; page.macro = !page.macro }
        }
        Choice {
            Layout.preferredWidth: 152
            visible: mirrorView.devices.length > 1
            model: mirrorView.devices
            currentIndex: mirrorView.selected
            enabled: !workbench.busy && !mirrorView.recording && gestures.state === "idle"
            onActivated: i => mirrorView.selectDevice(i)
        }
    }
    MarkBar {
        visible: (page.marking || page.focused) && mirrorView.android && mirrorView.ready && !page.detached && !page.managing && !page.macro
    }
    DevicePanel {
        visible: page.managing
        section: page.section
        Layout.fillWidth: true; Layout.fillHeight: true
    }
    RowLayout {
        visible: page.macro && !page.detached
        WorkButton {
            text: gestures.state === "capture" ? "停止采集" : gestures.count ? "重新采集" : "采集手势"
            enabled: gestures.state !== "playing"
            onClicked: gestures.state === "capture" ? gestures.stop() : gestures.begin()
        }
        Text {
            Layout.fillWidth: true; elide: Text.ElideRight; color: Theme.muted
            text: gestures.count ? "已记录 " + gestures.count + " 个手势" : "仅记录点击与滑动，断开后清空"
        }
        NumberBox { id: loops; from: 1; to: 10; value: 1; enabled: gestures.state === "idle" }
        Text { text: "次"; color: Theme.muted }
        WorkButton {
            text: gestures.state === "playing" ? "停止回放" : "回放"
            enabled: gestures.count > 0 && gestures.state !== "capture"
            primary: true
            onClicked: gestures.state === "playing" ? gestures.stop() : replay.open()
        }
        WorkButton { text: "清空"; enabled: gestures.state === "idle" && gestures.count; onClicked: gestures.clear() }
    }
    Prompt {
        id: replay
        title: "在当前手机上回放？"
        message: "将在 " + mirrorView.device + " 上重复 " + loops.value + " 次。请确认手机已回到起始画面，避免误触。"
        confirmText: "开始回放"
        onAccepted: gestures.play(loops.value)
    }
    component GroupTitle: Text {
        Layout.topMargin: page.shortWindow ? 0 : 4
        font.pixelSize: 12; font.weight: Font.DemiBold; color: Theme.muted
    }
    component Tool: WorkButton {
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        implicitHeight: page.shortWindow ? 27 : 32
    }
    RowLayout {
        visible: mirrorView.ready && !page.detached && !page.managing
        Layout.fillHeight: true; Layout.fillWidth: true; spacing: 12
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true
            color: Theme.dark ? "#101317" : "#e6ebf0"; radius: 12
            ScreenArea { anchors.fill: parent; anchors.margins: 9 }
            DropArea {
                anchors.fill: parent
                enabled: mirrorView.android && !workbench.busy
                onDropped: drop => {
                    if (drop.hasUrls && drop.urls.length === 1) {
                        transfer.url = drop.urls[0]
                        transfer.open()
                    }
                }
                Rectangle {
                    anchors.fill: parent; radius: 12; opacity: .93
                    visible: parent.containsDrag
                    color: Theme.accentWash; border.color: Theme.accent; border.width: 2
                    Text { anchors.centerIn: parent; text: "松开发送文件"; color: Theme.ink; font.pixelSize: 18 }
                }
            }
        }
        Rectangle {
            visible: !page.focused
            Layout.preferredWidth: 204; Layout.fillHeight: true
            color: Theme.panel; radius: 12; border.color: Theme.line
            Basic.ScrollView {
                id: rail
                anchors.fill: parent; anchors.margins: page.shortWindow ? 8 : 12
                contentWidth: availableWidth; clip: true
                ColumnLayout {
                    width: rail.availableWidth; spacing: page.shortWindow ? 4 : 8
                    ColumnLayout {
                        visible: mirrorView.android
                        Layout.fillWidth: true; spacing: page.shortWindow ? 4 : 8
                        GroupTitle { text: "手机控制" }
                        RowLayout {
                            Tool { iconName: "left"; text: "返回"; onClicked: mirrorView.key(4) }
                            Tool { iconName: "home"; text: "主页"; onClicked: mirrorView.key(3) }
                        }
                        RowLayout {
                            Tool { iconName: "rows"; text: "任务"; onClicked: mirrorView.key(187) }
                            Tool { iconName: "rotate"; text: "旋转"; onClicked: mirrorView.rotate() }
                        }
                        RowLayout {
                            Tool { iconName: "minus"; Accessible.name: "降低音量"; onClicked: mirrorView.key(25) }
                            Icon { name: "volume"; tint: Theme.muted; size: 16 }
                            Tool { iconName: "plus"; Accessible.name: "提高音量"; onClicked: mirrorView.key(24) }
                        }
                    }
                    GroupTitle { text: "截图" }
                    RowLayout {
                        Tool { iconName: "camera"; text: "复制"; onClicked: mirrorView.screenshot() }
                        Tool { iconName: "download"; text: "保存"; onClicked: saveImage.open() }
                    }
                    ColumnLayout {
                        visible: mirrorView.android
                        Layout.fillWidth: true; spacing: page.shortWindow ? 4 : 8
                        GroupTitle { text: "剪贴板与文件" }
                        Tool { iconName: "copy"; text: "复制到电脑"; onClicked: mirrorView.copyClipboard() }
                        Tool { iconName: "paste"; text: "粘贴到手机"; onClicked: mirrorView.pasteClipboard() }
                        Tool { iconName: "file"; text: "发送文件"; enabled: !workbench.busy; onClicked: sendFile.open() }
                    }
                }
            }
        }
    }
    Text {
        Layout.fillWidth: true
        visible: mirrorView.ready && !page.detached && !page.managing && (!page.focused || mirrorView.status !== "")
        textFormat: Text.PlainText; elide: Text.ElideRight
        font.pixelSize: 12; color: mirrorView.status ? Theme.accent : Theme.muted
        text: page.marking ? "右键标注 · 左键操作手机 · Esc 取消输入 · 复制包含完整控件树，请注意隐私" : mirrorView.status || (mirrorView.android ? "点击画面后可输入   ·   右键返回   ·   拖入文件发送到手机" : "AirPlay 仅支持观看")
    }
    Rectangle {
        visible: mirrorView.active && (!mirrorView.ready || page.detached)
        Layout.fillWidth: true; Layout.fillHeight: true
        color: Theme.panel; radius: 12
        ColumnLayout {
            anchors.centerIn: parent; width: parent.width - 60; spacing: 16
            Basic.BusyIndicator { running: parent.visible && !page.detached; visible: running; Layout.alignment: Qt.AlignHCenter }
            Icon { visible: page.detached; name: "arrow-up-right"; size: 32; tint: Theme.accent; Layout.alignment: Qt.AlignHCenter }
            Text {
                Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                textFormat: Text.PlainText; wrapMode: Text.Wrap
                color: Theme.ink; font.pixelSize: 15
                text: page.detached ? "镜像已在独立小窗中打开" : mirrorView.status
            }
        }
    }
}
