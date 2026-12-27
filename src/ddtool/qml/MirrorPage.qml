import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic as Basic
import DDTool.Mirror 1.0

ColumnLayout {
    id: page
    objectName: "mirrorPage"
    property bool detached: false
    onDetachedChanged: {
        if (detached) popup.open()
        else if (popup.visible) { popup.remember(); popup.hide() }
    }
    function record() { if (mirrorView.recording) mirrorView.finishRecording(); else saveVideo.open() }
    spacing: 10
    property bool focused: false
    property string section: ""
    property bool macro: false
    property bool marking: false
    readonly property var notes: mirrorView.annotations
    readonly property var marks: notes.state
    readonly property bool frozen: marks.frozen
    readonly property real displayRatio: frozen ? marks.aspect : mirrorView.aspect
    property bool hideMarks: false
    onFrozenChanged: hideMarks = false
    property bool exitAfterDiscard: false
    function cancelBatch(exitMode) {
        exitAfterDiscard = exitMode
        if (marks.drafts.length) {
            if (detached) popup.askDiscard()
            else cancelGroup.open()
            return
        }
        finishDiscard()
    }
    function finishDiscard() {
        notes.discard()
        marking = !exitAfterDiscard
    }
    function toggleMarks() {
        if (frozen) cancelBatch(true)
        else marking = !marking
    }
    onMarkingChanged: if (!marking) notes.cancel()
    Timer {
        interval: 4000; repeat: true; triggeredOnStart: true
        running: page.marking && mirrorView.android && mirrorView.ready && !page.frozen
                 && (page.visible || page.detached) && !projectField.activeFocus && !popup.editingProject
        onTriggered: page.notes.detectProject()
    }
    Prompt {
        id: cancelGroup; title: "放弃本组标注？"; danger: true
        message: "尚未完成的标注会被删除。"; confirmText: "放弃"
        onAccepted: page.finishDiscard()
    }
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
    readonly property bool shortWindow: height < 610
    Connections {
        target: mirrorView
        function onChanged() {
            if (mirrorView.ready) { if (page.frozen) page.marking = true; return }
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
    MirrorFloat {
        id: popup
        controller: page
        ScreenArea { anchors.fill: parent }
    }
    AnnotationList { id: history; store: page.notes }
    component Hint: Text {
        Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; color: Theme.muted
        font.pixelSize: 12; textFormat: Text.PlainText
    }
    component Quick: WorkButton {
        required property string tip
        quiet: true; Accessible.name: tip
        Basic.ToolTip.text: tip; Basic.ToolTip.visible: hovered
    }
    component ScreenArea: Item {
        id: area
        MirrorSurface {
            id: screen
            objectName: "mirrorScreen"
            anchors.centerIn: parent
            width: Math.min(area.width, area.height * page.displayRatio)
            height: width / page.displayRatio
            onVisibleChanged: if (visible) refresh()
            Connections {
                target: mirrorView
                function onFrame() { if (screen.visible && !editor.editing && !page.frozen) screen.refresh() }
            }
            Connections {
                target: page
                function onFrozenChanged() {
                    screen.refresh()
                    if (screen.visible) screen.forceActiveFocus()
                }
            }
            Shortcut {
                sequences: [StandardKey.Undo]
                enabled: screen.visible && page.frozen && !editor.editing && page.marks.canUndo && screen.activeFocus
                onActivated: page.notes.undo()
            }
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Escape && page.marking) {
                    page.toggleMarks(); event.accepted = true; return
                }
                if (page.frozen) { event.accepted = true; return }
                if (event.matches(StandardKey.Paste)) mirrorView.pasteClipboard()
                else if (event.key === Qt.Key_Escape) { if (mirrorView.android) mirrorView.key(4); else if (mirrorView.controllable) mirrorView.key(3) }
                else if (event.key === Qt.Key_Backspace) mirrorView.key(67)
                else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) mirrorView.key(66)
                else if (event.text && !(event.modifiers & (Qt.ControlModifier | Qt.MetaModifier))) mirrorView.typeText(event.text)
                else return
                event.accepted = true
            }
            MouseArea {
                enabled: (mirrorView.android || mirrorView.controllable) && !page.frozen
                anchors.fill: parent
                acceptedButtons: page.marking ? Qt.LeftButton : Qt.LeftButton | Qt.RightButton
                preventStealing: true
                function send(action, m) { mirrorView.pointer(action, m.x / width, m.y / height) }
                onPressed: m => {
                    screen.forceActiveFocus()
                    if (m.button === Qt.RightButton) { if (mirrorView.android) mirrorView.key(4) }
                    else send(0, m)
                }
                onPositionChanged: m => { if (pressedButtons & Qt.LeftButton) send(2, m) }
                onReleased: m => { if (m.button === Qt.LeftButton) send(1, m) }
                onCanceled: if (!editor.editing && !page.frozen) mirrorView.pointer(1, mouseX / width, mouseY / height)
                onWheel: wheel => { if (!page.marking) mirrorView.wheel(wheel.angleDelta.y) }
            }
            AnnotationEditor {
                id: editor
                store: page.notes
                host: area
                active: page.marking && screen.visible
                hidden: page.hideMarks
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
        visible: mirrorView.ready && !page.detached
        Layout.fillHeight: true; Layout.fillWidth: true; spacing: 12
        DevicePanel {
            visible: page.managing
            section: page.section
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0
        }
        Rectangle {
            visible: !page.managing
            Layout.fillWidth: true; Layout.fillHeight: true
            color: Theme.dark ? "#101317" : "#e6ebf0"; radius: 12
            ScreenArea { anchors.fill: parent; anchors.margins: 2 }
            DropArea {
                anchors.fill: parent
                enabled: !page.frozen && mirrorView.android && !workbench.busy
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
            Layout.preferredWidth: page.focused ? 54 : 264
            Layout.fillHeight: true
            color: Theme.panel; radius: 12; border.color: Theme.line
            ColumnLayout {
                anchors.fill: parent; anchors.margins: page.focused ? 8 : 10
                spacing: 7
                ColumnLayout {
                    visible: !page.focused
                    Layout.fillWidth: true
                    RowLayout {
                        Rectangle { width: 8; height: 8; radius: 4; color: mirrorView.recording ? Theme.error : Theme.accent }
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                            text: mirrorView.device; color: Theme.ink; font.pixelSize: 14; font.weight: Font.DemiBold
                        }
                    }
                    Rectangle {
                        id: markEntry
                        visible: !page.marking && !page.managing && !page.macro
                        Layout.fillWidth: true; implicitHeight: 40; radius: 10
                        color: entryArea.pressed ? Qt.darker(Theme.accent, 1.12) : Theme.accent
                        Behavior on color { ColorAnimation { duration: 120 } }
                        Accessible.role: Accessible.Button; Accessible.name: "进入 UI 标注"
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 10; spacing: 8
                            Icon { name: "mouse-pointer-2"; tint: Theme.accentInk; size: 16 }
                            Text {
                                Layout.fillWidth: true; text: "UI 标注"; color: Theme.accentInk
                                font.pixelSize: 14; font.weight: Font.DemiBold; elide: Text.ElideRight
                            }
                            Rectangle {
                                visible: page.marks.todo > 0
                                implicitWidth: entryBadge.implicitWidth + 10; implicitHeight: 20; radius: 10
                                color: Qt.alpha(Theme.accentInk, .22)
                                Text {
                                    id: entryBadge; anchors.centerIn: parent
                                    text: "待处理 " + page.marks.todo
                                    color: Theme.accentInk; font.pixelSize: 11; font.weight: Font.Medium
                                }
                            }
                            Icon { name: "chevron-right"; tint: Theme.accentInk; size: 16 }
                        }
                        MouseArea {
                            id: entryArea; objectName: "markEnter"
                            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: page.toggleMarks()
                        }
                    }
                    Hint {
                        visible: !page.marking
                        font.pixelSize: 11
                        color: mirrorView.recording ? Theme.error : Theme.muted
                        text: mirrorView.resolution + " · " + (mirrorView.fps < 0 ? "采样中" : mirrorView.fps + " fps") + " · " + (mirrorView.recording ? "录制 " : "") + mirrorView.elapsed
                    }
                    Choice {
                        Layout.fillWidth: true
                        visible: mirrorView.android && mirrorView.devices.length > 1 && !page.marking
                        model: mirrorView.devices; currentIndex: mirrorView.selected
                        enabled: !page.frozen && !workbench.busy && !mirrorView.recording && gestures.state === "idle"
                        onActivated: i => mirrorView.selectDevice(i)
                    }
                    GridLayout {
                        visible: mirrorView.android && !page.marking; columns: 2
                        Layout.fillWidth: true
                        Repeater {
                            model: [{key:"", name:"镜像"}, {key:"apps", name:"应用"}, {key:"files", name:"文件"}, {key:"info", name:"设备信息"}]
                            Tool {
                                required property var modelData
                                text: modelData.name; primary: page.section === modelData.key
                                quiet: !primary; enabled: !page.frozen && !workbench.busy && gestures.state === "idle"
                                onClicked: { page.macro = false; page.marking = false; page.section = modelData.key }
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                }
                Basic.ScrollView {
                    id: rail
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                    contentWidth: availableWidth; clip: true
                    ColumnLayout {
                        width: rail.availableWidth; spacing: 6
                        ColumnLayout {
                            visible: page.focused
                            Quick { iconName: "minimize-2"; tip: "显示工具"; onClicked: page.focused = false }
                            Quick { iconName: "camera"; tip: "截图"; onClicked: mirrorView.screenshot() }
                            Quick { iconName: "record"; danger: mirrorView.recording; tip: danger ? "结束录屏" : "录屏"; onClicked: page.record() }
                            Quick { visible: mirrorView.android; iconName: "left"; tip: "返回"; onClicked: mirrorView.key(4) }
                            Quick { visible: mirrorView.android || mirrorView.controllable; iconName: "home"; tip: "主页"; onClicked: mirrorView.key(3) }
                            Quick { iconName: "mouse-pointer-2"; tip: "UI 标注"; onClicked: { page.focused = false; page.marking = true } }
                            Quick { iconName: "arrow-up-right"; tip: "独立小窗"; onClicked: page.detached = true }
                        }
                        ColumnLayout {
                            visible: !page.focused
                            Layout.fillWidth: true
                            Rectangle {
                                visible: !page.managing && !page.macro && page.marking
                                Layout.fillWidth: true
                                implicitHeight: markPanel.implicitHeight + (page.marking ? 20 : 12)
                                radius: 10
                                color: page.marking ? Qt.tint(Theme.panel, Qt.alpha(Theme.accent, .08)) : Theme.inset
                                border.color: page.marking ? Qt.alpha(Theme.accent, .52) : Theme.line
                                Behavior on color { ColorAnimation { duration: 120 } }
                                property bool editingProject: false
                                ColumnLayout {
                                    id: markPanel
                                    anchors.centerIn: parent; width: parent.width - (page.marking ? 20 : 12)
                                    spacing: 8
                                    // Level 2 & Level 3 header with Back navigation
                                    ColumnLayout {
                                        visible: page.marking; spacing: 8; Layout.fillWidth: true
                                        RowLayout {
                                            Layout.fillWidth: true; spacing: 4
                                            WorkButton {
                                                objectName: page.frozen ? "markCancel" : "markToggle"
                                                quiet: true; implicitHeight: 26
                                                iconName: "left"; text: "返回"
                                                Accessible.name: page.frozen ? "返回上一页" : "返回投屏工具"
                                                onClicked: page.frozen ? page.cancelBatch(false) : page.toggleMarks()
                                            }
                                            Text {
                                                Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                                                text: page.frozen ? "连续标注" : "UI 标注"; color: Theme.ink
                                                font.pixelSize: 13; font.weight: Font.DemiBold; elide: Text.ElideRight
                                            }
                                            Text {
                                                objectName: "markMode"; color: Theme.accent; font.pixelSize: 11; font.weight: Font.DemiBold
                                                text: page.frozen ? "● 冻结" : "● 实时"
                                            }
                                        }
                                        Rectangle { Layout.fillWidth: true; height: 1; color: Qt.alpha(Theme.accent, .24) }
                                        // Level 2: Quick annotation (live screen)
                                        ColumnLayout {
                                            visible: !page.frozen; spacing: 8; Layout.fillWidth: true
                                            Tool {
                                                objectName: "markCopyAI"
                                                visible: page.marks.todo > 0
                                                enabled: !page.marks.busy
                                                primary: true
                                                text: "复制给 AI · " + page.marks.todo + " 条待处理"
                                                onClicked: page.notes.copy()
                                            }
                                            Rectangle {
                                                visible: page.marks.todo === 0
                                                Layout.fillWidth: true; implicitHeight: 38; radius: 8
                                                color: Theme.panel; border.color: Theme.line
                                                Text {
                                                    anchors.centerIn: parent; text: "右键点选或拖框开始标注"
                                                    color: Theme.muted; font.pixelSize: 13
                                                }
                                            }
                                            RowLayout {
                                                Layout.fillWidth: true
                                                Tool { objectName: "markFreeze"; text: "连续标注 ›"; onClicked: page.notes.freeze() }
                                                Tool { objectName: "markList"; text: page.marks.todo > 0 ? "标注列表 " + page.marks.todo : "标注列表"; onClicked: history.open() }
                                            }
                                            RowLayout {
                                                Layout.fillWidth: true; spacing: 4
                                                WorkButton {
                                                    Layout.fillWidth: true; quiet: true; implicitHeight: 28
                                                    text: "项目：" + (page.marks.project || "自动识别") + " ✎"
                                                    onClicked: {
                                                        markPanel.parent.editingProject = !markPanel.parent.editingProject
                                                        if (markPanel.parent.editingProject) projectField.forceActiveFocus()
                                                    }
                                                }
                                                WorkButton {
                                                    objectName: "markCopyLatest"
                                                    visible: !!page.marks.latestKey
                                                    quiet: true; implicitHeight: 28
                                                    text: "复制图 " + page.marks.latestNumber
                                                    onClicked: page.notes.copyImage(page.marks.latestKey)
                                                }
                                            }
                                            Field {
                                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                                visible: markPanel.parent.editingProject
                                                id: projectField
                                                maximumLength: 80
                                                property string saved: page.marks.manualProject
                                                onSavedChanged: if (!activeFocus) text = saved
                                                Component.onCompleted: text = saved
                                                placeholderText: page.marks.projectHint; Accessible.name: "标注项目，留空自动识别"
                                                onEditingFinished: {
                                                    if (text.trim() !== saved) page.notes.setProject(text)
                                                    text = saved
                                                    markPanel.parent.editingProject = false
                                                }
                                                onAccepted: focus = false
                                            }
                                            Hint { font.pixelSize: 11; text: "右键点选或拖框，回车保存。" }
                                        }
                                        // Level 3: Batch annotation (frozen screen)
                                        ColumnLayout {
                                            visible: page.frozen; spacing: 8; Layout.fillWidth: true
                                            Tool {
                                                objectName: "markFinish"
                                                enabled: page.marks.drafts.length > 0
                                                primary: true
                                                text: "完成并复制给 AI · " + page.marks.drafts.length
                                                onClicked: page.notes.completeAndCopy()
                                            }
                                            Tool { objectName: "markList"; text: "标注列表"; onClicked: history.open() }
                                            RowLayout {
                                                Layout.fillWidth: true
                                                Tool { text: "撤销"; enabled: page.marks.canUndo; quiet: true; onClicked: page.notes.undo() }
                                                Tool { text: page.hideMarks ? "显示说明" : "仅看编号"; quiet: true; onClicked: page.hideMarks = !page.hideMarks }
                                            }
                                            RowLayout {
                                                visible: page.marks.drafts.length > 0
                                                Layout.fillWidth: true
                                                Tool { text: "复制图片"; quiet: true; onClicked: mirrorView.screenshot() }
                                                Tool { text: "导出图片"; quiet: true; onClicked: saveImage.open() }
                                            }
                                            Hint { font.pixelSize: 11; text: "右键点选或拖框，回车添加。\n双击标签编辑，拖动可移位。" }
                                        }
                                        Hint {
                                            font.pixelSize: 11
                                            visible: !!page.marks.message && page.marks.message !== "画面已冻结"
                                            text: page.marks.message; color: Theme.ink; maximumLineCount: 2; elide: Text.ElideRight
                                        }
                                    }
                                }
                            }
                            Tool {
                                visible: mirrorView.android && !page.marking && !page.managing
                                text: page.macro ? "收起回放" : "操作回放"
                                enabled: gestures.state === "idle"
                                onClicked: page.macro = !page.macro
                            }
                            ColumnLayout {
                                visible: page.macro
                                Hint { text: gestures.count ? "已记录 " + gestures.count + " 个手势" : "仅记录点击与滑动，断开后清空" }
                                Tool {
                                    text: gestures.state === "capture" ? "停止采集" : gestures.count ? "重新采集" : "采集手势"
                                    enabled: gestures.state !== "playing"
                                    onClicked: gestures.state === "capture" ? gestures.stop() : gestures.begin()
                                }
                                RowLayout {
                                    NumberBox { id: loops; from: 1; to: 10; value: 1; enabled: gestures.state === "idle" }
                                    Hint { text: "次" }
                                }
                                RowLayout {
                                    Tool {
                                        text: gestures.state === "playing" ? "停止回放" : "回放"
                                        enabled: gestures.count > 0 && gestures.state !== "capture"
                                        primary: true
                                        onClicked: gestures.state === "playing" ? gestures.stop() : replay.open()
                                    }
                                    Tool { text: "清空"; enabled: gestures.state === "idle" && gestures.count; onClicked: gestures.clear() }
                                }
                            }
                            ColumnLayout {
                                visible: !mirrorView.android && !page.marking
                                Layout.fillWidth: true
                                GroupTitle { text: "蓝牙反控" }
                                Hint { text: mirrorView.hidStatus }
                                RowLayout {
                                    Tool {
                                        visible: mirrorView.hidConnected && !mirrorView.controllable
                                        text: "确认控制"; primary: true
                                        onClicked: mirrorView.confirmHid()
                                    }
                                    Tool {
                                        text: mirrorView.hidConnected ? "断开反控" : "重新连接"
                                        onClicked: mirrorView.toggleHid()
                                    }
                                }
                            }
                            ColumnLayout {
                                visible: (mirrorView.android || mirrorView.controllable) && !page.managing && !page.marking
                                Layout.fillWidth: true; spacing: page.shortWindow ? 4 : 8
                                GroupTitle { text: "手机控制" }
                                RowLayout {
                                    Tool { visible: mirrorView.android; iconName: "left"; text: "返回"; onClicked: mirrorView.key(4) }
                                    Tool { iconName: "home"; text: "主页"; onClicked: mirrorView.key(3) }
                                }
                                RowLayout {
                                    visible: mirrorView.android
                                    Tool { iconName: "rows"; text: "任务"; onClicked: mirrorView.key(187) }
                                    Tool { iconName: "rotate"; text: "旋转"; onClicked: mirrorView.rotate() }
                                }
                                RowLayout {
                                    visible: mirrorView.android
                                    Tool { iconName: "minus"; Accessible.name: "降低音量"; onClicked: mirrorView.key(25) }
                                    Icon { name: "volume"; tint: Theme.muted; size: 16 }
                                    Tool { iconName: "plus"; Accessible.name: "提高音量"; onClicked: mirrorView.key(24) }
                                }
                            }
                            ColumnLayout {
                                visible: !page.marking
                                Layout.fillWidth: true; spacing: page.shortWindow ? 4 : 8
                                GroupTitle { text: "截图与录屏" }
                                Tool { iconName: "record"; danger: mirrorView.recording; text: mirrorView.recording ? "结束录屏" : "录屏"; onClicked: page.record() }
                                RowLayout {
                                    Tool { iconName: "camera"; text: "复制"; onClicked: mirrorView.screenshot() }
                                    Tool { iconName: "download"; text: "保存"; onClicked: saveImage.open() }
                                }
                            }
                            ColumnLayout {
                                visible: mirrorView.android && !page.managing && !page.marking
                                Layout.fillWidth: true; spacing: page.shortWindow ? 4 : 8
                                GroupTitle { text: "剪贴板与文件" }
                                RowLayout {
                                    Tool { iconName: "copy"; text: "到电脑"; onClicked: mirrorView.copyClipboard() }
                                    Tool { iconName: "paste"; text: "到手机"; onClicked: mirrorView.pasteClipboard() }
                                }
                                Tool { iconName: "file"; text: "发送文件"; enabled: !workbench.busy; onClicked: sendFile.open() }
                            }
                            Hint { text: mirrorView.android ? "右键返回 · 拖入文件发送到手机" : mirrorView.controllable ? "左键点击或拖动 · 滚轮滚动 · 支持英文粘贴" : "AirPlay 可标注，当前无法反控"; visible: !page.marking && !page.managing }
                        }
                    }
                }
                Hint { visible: !page.focused && mirrorView.status !== ""; text: mirrorView.status; color: Theme.accent; maximumLineCount: 3; elide: Text.ElideRight }
                RowLayout {
                    visible: !page.focused
                    Tool { visible: !page.managing; text: "专注"; enabled: !page.frozen && gestures.state === "idle"; onClicked: { page.macro = false; page.marking = false; page.focused = true } }
                    Tool { visible: !page.managing; text: "小窗"; enabled: gestures.state === "idle"; onClicked: { page.macro = false; page.detached = true } }
                    Tool { text: "断开"; enabled: !page.frozen; danger: true; onClicked: mirrorView.stop() }
                }
            }
        }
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
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                WorkButton { visible: page.detached; text: "收回小窗"; primary: true; onClicked: page.detached = false }
                WorkButton { visible: page.detached && mirrorView.recording; text: "停止录屏"; onClicked: mirrorView.finishRecording() }
                WorkButton { text: page.detached ? "断开" : "取消"; enabled: !page.frozen; danger: true; onClicked: mirrorView.stop() }
            }
        }
    }
}
