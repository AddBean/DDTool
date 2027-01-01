import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Dialogs

Window {
    id: win
    objectName: "mirrorPopup"
    required property var controller
    transientParent: null
    title: "豆荚工具 · " + mirrorView.device
    color: "transparent"
    flags: Qt.Window | Qt.FramelessWindowHint | (pinned ? Qt.WindowStaysOnTopHint : 0)
    property bool pinned: true
    property bool autoHide: true
    property bool suppressed: false
    property bool showing: true
    property int length: 680
    readonly property real ratio: controller.displayRatio
    readonly property rect bounds: mirrorView.desktopBounds(x + width / 2, y + height / 2)
    readonly property bool hover: phoneHover.hovered || barHover.hovered || grip.pressed
    function fit(px, py, size, left, top) {
        const b = mirrorView.desktopBounds(px, py)
        const rw = Math.min(ratio, 1), rh = Math.min(1 / ratio, 1)
        const span = Math.min(Math.max(size, 320), (b.width - 56) / rw, b.height / rh)
        const w = Math.round(span * rw), h = Math.round(span * rh)
        let nx = Math.max(b.x, Math.min(px - (left ? w : 0), b.x + b.width - w))
        // A nearly full-width landscape window still needs room for its toolbar.
        if (nx - b.x < 54 && b.x + b.width - nx - w < 54) nx = b.x
        const ny = Math.max(b.y, Math.min(py - (top ? h : 0), b.y + b.height - h))
        width = w; height = h; x = nx; y = ny
    }
    function open() {
        const state = mirrorView.floatingState()
        pinned = state.pinned
        autoHide = state.autoHide
        length = state.length
        suppressed = false
        fit(state.x, state.y, length, false, false)
        show()
        reveal()
    }
    function remember() { mirrorView.saveFloatingState(x, y, length, pinned, autoHide) }
    function reveal() { showing = true; hideDelay.restart() }
    onRatioChanged: if (visible && mirrorView.ready) fit(x, y, length, false, false)
    onClosing: event => { event.accepted = false; controller.detached = false }
    onHoverChanged: if (hover) reveal(); else hideDelay.restart()
    Timer {
        id: hideDelay
        interval: 1100
        onTriggered: if (!win.hover) win.showing = false
    }
    Timer {
        id: persist
        interval: 350
        onTriggered: if (win.visible) win.remember()
    }
    onXChanged: if (visible) persist.restart()
    onYChanged: if (visible) persist.restart()
    onLengthChanged: if (visible) persist.restart()
    onPinnedChanged: if (visible) persist.restart()
    onAutoHideChanged: if (visible) persist.restart()
    HoverHandler {
        id: phoneHover
        onPointChanged: if (point.position.x < 5 || point.position.x > win.width - 5) win.suppressed = false
    }
    Shortcut {
        sequence: "Ctrl+Shift+H"
        enabled: win.active || bar.active
        onActivated: { win.suppressed = !bar.visible; win.reveal() }
    }
    FileDialog {
        id: video
        title: "保存无声录屏"
        fileMode: FileDialog.SaveFile
        nameFilters: ["MP4 视频 (*.mp4)"]
        defaultSuffix: "mp4"
        onAccepted: mirrorView.record(selectedFile)
    }
    readonly property bool editingProject: projectDialog.visible
    function askDiscard() { cancelGroup.open() }
    Prompt {
        id: cancelGroup; title: "放弃本组标注？"; danger: true
        width: Math.min(360, win.width - 10); message: "尚未完成的标注会被删除。"; confirmText: "放弃"
        onAccepted: win.controller.finishDiscard()
    }
    WorkPopup {
        id: projectDialog; anchors.centerIn: parent;
        width: Math.min(320, win.width - 8)
        onOpened: { project.text = win.controller.marks.manualProject; project.forceActiveFocus() }
        contentItem: Column {
            spacing: 10
            DialogHeading { width: parent.width; label: "标注项目"; symbol: "folder"; compact: true }
            Field { id: project; width: parent.width; placeholderText: win.controller.marks.projectHint; maximumLength: 80; onAccepted: saveProject.click() }
            WorkButton { id: saveProject; text: "保存项目"; primary: true; width: parent.width; onClicked: { win.controller.notes.setProject(project.text); projectDialog.close() } }
        }
    }
    AnnotationList { id: history; store: win.controller.notes }
    Rectangle {
        z: 2; x: 10; y: 10; radius: 10; color: "#cd17191f"
        visible: mirrorView.recording
        width: timerText.implicitWidth + 18; height: 22
        Text { id: timerText; anchors.centerIn: parent; color: "#ffaaaa"; font.pixelSize: 11; text: "●  " + mirrorView.elapsed }
    }
    Repeater {
        model: 4
        MouseArea {
            required property int index
            readonly property bool leftSide: index % 2 === 0
            readonly property bool topSide: index < 2
            property point fixed
            width: 12; height: 12; z: 3
            x: leftSide ? 0 : win.width - width
            y: topSide ? 0 : win.height - height
            cursorShape: leftSide === topSide ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor
            onPressed: fixed = Qt.point(win.x + (leftSide ? win.width - 1 : 0), win.y + (topSide ? win.height - 1 : 0))
            onPositionChanged: m => {
                if (!pressed) return
                const pos = mapToGlobal(m.x, m.y)
                const dx = (pos.x - fixed.x) * (leftSide ? -1 : 1)
                const dy = (pos.y - fixed.y) * (topSide ? -1 : 1)
                const rw = Math.min(win.ratio, 1), rh = Math.min(1 / win.ratio, 1)
                win.fit(fixed.x, fixed.y, (dx * rw + dy * rh) / (rw * rw + rh * rh), leftSide, topSide)
                win.length = Math.max(win.width, win.height)
            }
        }
    }
    Window {
        id: bar
        objectName: "mirrorFloatingTools"
        transientParent: win
        color: "transparent"
        flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus | (win.pinned ? Qt.WindowStaysOnTopHint : 0)
        visible: win.visible && !win.suppressed && (!win.autoHide || win.showing)
        width: 46
        height: Math.min(actions.height + 42, win.bounds.height)
        x: win.x + win.width + width + 8 <= win.bounds.x + win.bounds.width ? win.x + win.width + 8 : win.x - width - 8
        y: Math.max(win.bounds.y, Math.min(win.y + (win.height - height) / 2, win.bounds.y + win.bounds.height - height))
        HoverHandler { id: barHover }
        Rectangle {
            anchors.fill: parent; radius: 15
            color: Qt.alpha(Theme.panel, .97); border.color: Theme.line
            MouseArea {
                id: grip
                objectName: "mirrorMove"
                width: parent.width; height: 34
                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                property point delta
                onPressed: m => {
                    const p = mapToGlobal(m.x, m.y)
                    delta = Qt.point(p.x - win.x, p.y - win.y)
                }
                onPositionChanged: m => {
                    if (!pressed) return
                    const p = mapToGlobal(m.x, m.y)
                    win.x = p.x - delta.x; win.y = p.y - delta.y
                }
                onReleased: win.fit(win.x, win.y, win.length, false, false)
                onDoubleClicked: win.suppressed = true
                Icon { anchors.centerIn: parent; name: "grip-vertical"; tint: Theme.muted }
            }
            Flickable {
                anchors { top: grip.bottom; bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 6 }
                width: 36; contentHeight: actions.height; clip: true
                Column {
                    id: actions
                    spacing: 3
                    ActionIcon { iconName: "pin"; primary: win.pinned; tip: win.pinned ? "取消置顶" : "置顶"; onClicked: win.pinned = !win.pinned }
                    ActionIcon { iconName: "panel-left"; primary: !win.autoHide; tip: win.autoHide ? "常显工具栏" : "自动隐藏工具栏"; onClicked: { win.autoHide = !win.autoHide; win.reveal() } }
                    Separator { visible: (mirrorView.android || mirrorView.controllable) && !win.controller.frozen }
                    ActionIcon { visible: mirrorView.android && !win.controller.frozen; iconName: "left"; tip: "返回"; onClicked: mirrorView.key(4) }
                    ActionIcon { visible: (mirrorView.android || mirrorView.controllable) && !win.controller.frozen; iconName: "home"; tip: "主页"; onClicked: mirrorView.key(3) }
                    ActionIcon { visible: mirrorView.android && !win.controller.frozen; iconName: "rows"; tip: "多任务"; onClicked: mirrorView.key(187) }
                    ActionIcon { visible: mirrorView.android && !win.controller.frozen; iconName: "rotate"; tip: "旋转"; onClicked: mirrorView.rotate() }
                    ActionIcon { visible: mirrorView.android && !win.controller.frozen; iconName: "plus"; tip: "提高音量"; onClicked: mirrorView.key(24) }
                    ActionIcon { visible: mirrorView.android && !win.controller.frozen; iconName: "minus"; tip: "降低音量"; onClicked: mirrorView.key(25) }
                    Separator {}
                    ActionIcon { iconName: "camera"; tip: "复制截图"; onClicked: mirrorView.screenshot() }
                    ActionIcon { iconName: "record"; tip: mirrorView.recording ? "停止录屏" : "开始录屏"; danger: mirrorView.recording; onClicked: mirrorView.recording ? mirrorView.finishRecording() : video.open() }
                    Separator {}
                    Rectangle {
                        width: 36; height: markTools.implicitHeight + 6; radius: 9
                        color: win.controller.marking ? Theme.accentWash : Theme.inset
                        border.color: win.controller.marking ? Theme.accent : Theme.line
                        Column {
                            id: markTools; y: 3; spacing: 2
                            Text {
                                width: 36; horizontalAlignment: Text.AlignHCenter
                                text: win.controller.frozen ? "冻结" : win.controller.marking ? "快速" : "标注"
                                color: Theme.accent; font.pixelSize: 11; font.weight: Font.DemiBold
                            }
                            ActionIcon { objectName: "markToggle"; iconName: "mouse-pointer-2"; tip: win.controller.marking ? "退出标注" : "右键标注"; onClicked: win.controller.toggleMarks() }
                            ActionIcon { visible: win.controller.marking && !win.controller.frozen; iconName: "folder"; tip: "关联项目"; onClicked: projectDialog.open() }
                            ActionIcon { visible: win.controller.marking && !win.controller.frozen; iconName: "maximize-2"; tip: "连续标注 · 冻结画面"; onClicked: win.controller.notes.freeze() }
                            ActionIcon { visible: win.controller.frozen; iconName: "check"; primary: true; enabled: win.controller.marks.drafts.length > 0; tip: "完成并复制给 AI · " + win.controller.marks.drafts.length; onClicked: win.controller.notes.completeAndCopy() }
                            ActionIcon { visible: win.controller.frozen; iconName: "refresh"; tip: "撤销"; enabled: win.controller.marks.canUndo; onClicked: win.controller.notes.undo() }
                            ActionIcon { visible: win.controller.frozen; iconName: "rows"; tip: win.controller.hideMarks ? "显示说明" : "仅看编号"; onClicked: win.controller.hideMarks = !win.controller.hideMarks }
                            ActionIcon { visible: win.controller.frozen; iconName: "left"; tip: "返回上一页"; onClicked: win.controller.cancelBatch(false) }
                            ActionIcon { visible: win.controller.marking; objectName: "markList"; iconName: "library"; tip: "标注列表"; onClicked: history.open() }
                            ActionIcon { visible: win.controller.marking && !win.controller.frozen && !!win.controller.marks.latestKey; iconName: "download"; tip: "复制标注图 · " + win.controller.marks.latestNumber; onClicked: win.controller.notes.copyImage(win.controller.marks.latestKey) }
                            ActionIcon { visible: win.controller.marking; iconName: "copy"; tip: "复制给 AI"; enabled: !win.controller.frozen && win.controller.marks.todo > 0 && !win.controller.marks.busy; onClicked: win.controller.notes.copy() }
                        }
                    }
                    Separator {}
                    ActionIcon { objectName: "mirrorReturn"; iconName: "minimize-2"; tip: "收回主窗口"; onClicked: win.controller.detached = false }
                }
            }
        }
    }
    component Separator: Rectangle { width: 24; x: 6; height: 1; color: Theme.line }
    component ActionIcon: WorkButton {
        required property string tip
        width: 36; height: 32; quiet: true
        Accessible.name: tip
        Basic.ToolTip.text: tip
        Basic.ToolTip.visible: hovered
        Basic.ToolTip.delay: 400
    }
}
