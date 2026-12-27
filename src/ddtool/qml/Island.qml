import QtQuick
import QtQuick.Dialogs

Window {
    id: root
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    color: "transparent"
    property string mode: "local"
    property int cutWidth: 190
    property int cutHeight: 32
    property bool opened: false
    property bool pinned: false
    property bool confirmStop: false
    property int page: 0
    property bool choosingWindow: false
    property var entries: []
    readonly property bool touch: mode === "touch"
    readonly property bool activeTask: workbench.powerActive || mirrorView.active || mirrorView.recording
    readonly property int narrow: cutWidth + (activeTask ? 124 : 0)
    readonly property color mint: "#76ebaa"
    readonly property int bar: touch ? 48 : cutHeight
    width: touch ? (opened ? 352 : 54) : (opened ? 620 : narrow)
    height: touch ? (opened ? 298 : 64) : bar + (opened ? 178 : 0)

    function dismiss() {
        feedback.visible = false
        opened = false
        pinned = false
        confirmStop = false
        enter.stop()
        leave.stop()
        if (page === 2) page = mode === "local" ? 0 : 1
        entries = []
    }
    function listApps() {
        choosingWindow = false
        entries = island.items()
        page = 2
    }
    function guard() {
        if (workbench.powerActive && !confirmStop) {
            confirmStop = true
            reset.restart()
        } else {
            confirmStop = false
            island.run("guard")
        }
    }
    function tool(key) {
        if (key === "windows") return listApps()
        if (key === "touch") return island.select("touch")
        if (key === "record") {
            if (mirrorView.recording) mirrorView.finishRecording()
            else if (mirrorView.ready) video.open()
            else island.run("mirror")
        } else island.run(key)
        if (key !== "screenshot" && !pinned) dismiss()
    }
    FileDialog {
        id: video
        title: "保存无声录屏"
        fileMode: FileDialog.SaveFile
        nameFilters: ["MP4 视频 (*.mp4)"]
        defaultSuffix: "mp4"
        onAccepted: mirrorView.record(selectedFile)
    }
    Connections {
        target: island
        function onOutside() { root.dismiss() }
        function onMessage(text) {
            feedback.text = text
            feedback.visible = true
            hideFeedback.restart()
        }
    }
    Timer { id: reset; interval: 3500; onTriggered: root.confirmStop = false }
    Timer { id: hideFeedback; interval: 2600; onTriggered: feedback.visible = false }
    Timer { id: enter; interval: 150; onTriggered: root.opened = true }
    Timer { id: leave; interval: 420; onTriggered: if (!root.pinned) root.dismiss() }
    HoverHandler {
        onHoveredChanged: {
            if (root.mode !== "local") return
            if (hovered) {
                leave.stop()
                if (!root.opened) enter.restart()
            } else {
                enter.stop()
                if (root.opened && !root.pinned) leave.restart()
            }
        }
    }
    component Tile: Rectangle {
        id: tile
        property string glyph
        property string title
        property string detail
        property bool lit: false
        property bool compact: false
        signal clicked()
        radius: compact ? 11 : 18
        color: hit.containsMouse ? "#303033" : compact ? "transparent" : "#19191b"
        scale: hit.pressed ? 0.95 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        Column {
            anchors.centerIn: parent
            spacing: tile.compact ? 3 : 5
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: tile.compact ? 21 : 42
                height: width
                radius: width / 2
                color: tile.compact ? "transparent" : tile.lit ? "#19372a" : "#2e2e31"
                Icon {
                    anchors.centerIn: parent
                    name: tile.glyph
                    size: tile.compact ? 19 : 22
                    tint: tile.lit ? root.mint : "white"
                }
            }
            Text {
                visible: !!text
                anchors.horizontalCenter: parent.horizontalCenter
                width: tile.width - 8
                horizontalAlignment: Text.AlignHCenter
                text: tile.title
                textFormat: Text.PlainText
                color: "white"
                elide: Text.ElideRight
                font.pixelSize: tile.compact ? 11 : root.touch ? 17 : 14
                font.weight: Font.Medium
            }
            Text {
                visible: !!text
                width: tile.width - 12
                anchors.horizontalCenter: parent.horizontalCenter
                horizontalAlignment: Text.AlignHCenter
                text: tile.detail
                textFormat: Text.PlainText
                color: "#b5b5bc"
                elide: Text.ElideRight
                font.pixelSize: root.touch ? 13 : 11
            }
        }
        MouseArea {
            id: hit
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: tile.clicked()
        }
    }
    component Guard: Tile {
        glyph: "shield"
        lit: workbench.powerActive
        title: root.confirmStop ? "确认停止？" : lit ? "守护中" : "开启守护"
        detail: lit ? island.remaining : "8 小时 · 允许息屏"
        onClicked: root.guard()
    }
    component Zoom: Tile {
        glyph: "maximize-2"
        title: "放大阅读"
        detail: "应用缩放  ⌘ +"
        onClicked: island.zoom(true)
    }
    Rectangle {
        id: shell
        anchors.horizontalCenter: parent.horizontalCenter
        width: root.opened ? (root.touch ? 352 : 600) : root.width
        height: root.touch ? root.height : root.bar + (root.opened ? 134 : 0)
        color: "black"
        radius: root.opened ? 26 : root.touch ? 24 : 12
        topLeftRadius: root.touch ? radius : 0
        topRightRadius: topLeftRadius
        Behavior on width { NumberAnimation { duration: 280; easing.type: Easing.OutCubic } }
        Behavior on height { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        Repeater {
            model: root.touch || !root.opened ? 0 : 2
            Canvas {
                required property int index
                width: 10; height: 10
                x: index ? shell.width : -10
                onPaint: {
                    let c = getContext("2d")
                    c.fillStyle = "black"
                    c.beginPath()
                    c.moveTo(0,0)
                    c.lineTo(10,0)
                    c.lineTo(index ? 0 : 10,10)
                    c.quadraticCurveTo(index ? 0 : 10,0,index ? 10 : 0,0)
                    c.fill()
                }
            }
        }
        Item {
            width: parent.width
            height: root.touch && !root.opened ? 64 : root.bar
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: { if (root.opened) root.dismiss(); else root.opened = true }
            }
            Icon {
                x: 16; anchors.verticalCenter: parent.verticalCenter
                visible: root.touch || root.opened || root.activeTask
                name: root.touch ? "panel-left" : workbench.powerActive ? "shield" : "smartphone"
                size: root.touch ? 22 : 16; tint: root.mint
            }
            Text {
                x: root.touch ? 47 : 40; anchors.verticalCenter: parent.verticalCenter
                visible: root.opened
                color: "white"; font.pixelSize: root.touch ? 15 : 12
                text: root.page === 2 ? (root.choosingWindow ? "选择窗口" : "切换应用") : "豆荚"
            }
            Text {
                anchors.right: parent.right; anchors.rightMargin: root.opened ? 52 : 10
                anchors.verticalCenter: parent.verticalCenter
                visible: !root.touch && (mirrorView.recording || (!root.opened && root.activeTask))
                color: mirrorView.recording ? "#ff675d" : root.mint
                font.pixelSize: 11
                text: mirrorView.recording ? "● " + mirrorView.elapsed : mirrorView.active ? "投屏中" : "守护中"
            }
            Tile {
                visible: root.opened
                anchors.right: parent.right; anchors.rightMargin: 8
                width: 40; height: parent.height
                compact: true; lit: root.pinned
                glyph: root.touch ? "x" : root.pinned ? "pin-off" : "pin"
                onClicked: {
                    if (root.touch) root.dismiss()
                    else root.pinned = !root.pinned
                }
            }
        }
        Item {
            id: body
            anchors.horizontalCenter: parent.horizontalCenter
            y: root.bar + 4
            width: root.touch ? 328 : 576
            height: root.touch ? 232 : 118
            opacity: root.opened && shell.width >= width ? 1 : 0
            enabled: opacity > 0.9
            Behavior on opacity { NumberAnimation { duration: 135 } }
            Row {
                visible: root.page !== 2 && !root.touch
                spacing: 8
                Tile {
                    visible: root.page === 0
                    width: 158; height: body.height
                    glyph: "smartphone"
                    lit: mirrorView.active || workbench.connected
                    title: mirrorView.active ? mirrorView.device : workbench.connected ? workbench.phoneStatus : "手机设备"
                    detail: mirrorView.active ? mirrorView.resolution : "打开移动开发"
                    onClicked: root.tool("mirror")
                }
                Guard { visible: root.page === 1; width: 158; height: body.height }
                Rectangle {
                    width: 244; height: body.height; radius: 18; color: "#19191b"
                    Grid {
                        anchors.centerIn: parent
                        columns: 3
                        Repeater {
                            model: root.page === 0 ? [
                                ["panel-left","投屏","mirror"],["camera","截屏","screenshot"],
                                ["record",mirrorView.recording ? "停止" : mirrorView.ready ? "录屏" : "投屏录制","record"],
                                ["rows","窗口","windows"],["search","搜索","search"],["maximize-2","放大","plus"]
                            ] : [
                                ["rows","切换窗口","windows"],["plus","放大","plus"],["minus","缩小","minus"],
                                ["smartphone","触控模式","touch"],["clock","守护设置","power"],["search","搜索","search"]
                            ]
                            Tile {
                                required property var modelData
                                width: 78; height: 54; compact: true
                                glyph: modelData[0]; title: modelData[1]
                                onClicked: {
                                    let key = modelData[2]
                                    if (key === "plus" || key === "minus") island.zoom(key === "plus")
                                    else root.tool(key)
                                }
                            }
                        }
                    }
                }
                Guard { visible: root.page === 0; width: 158; height: body.height }
                Zoom { visible: root.page === 1; width: 158; height: body.height }
            }
            Grid {
                visible: root.touch && root.page !== 2
                columns: 2; spacing: 8
                Tile { width: 160; height: 112; glyph: "rows"; title: "切换窗口"; onClicked: root.listApps() }
                Zoom { width: 160; height: 112 }
                Guard { width: 160; height: 112 }
                Tile { width: 160; height: 112; glyph: "minimize-2"; title: "缩小阅读"; onClicked: island.zoom(false) }
            }
            GridView {
                anchors.fill: parent
                visible: root.page === 2
                clip: true
                cellWidth: root.touch ? 164 : 144
                cellHeight: root.touch ? 77 : 59
                model: root.entries
                delegate: Rectangle {
                    required property string modelData
                    required property int index
                    width: GridView.view.cellWidth - 5
                    height: GridView.view.cellHeight - 5
                    radius: 14; color: target.containsMouse ? "#333336" : "#1d1d20"
                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 12
                        text: modelData; color: "white"; textFormat: Text.PlainText
                        font.pixelSize: root.touch ? 16 : 13
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WrapAnywhere
                        maximumLineCount: 2; elide: Text.ElideRight
                    }
                    MouseArea {
                        id: target
                        anchors.fill: parent; hoverEnabled: true
                        onClicked: {
                            let next = island.activate(index)
                            if (next.length) {
                                root.choosingWindow = true
                                root.entries = next
                            } else root.dismiss()
                        }
                    }
                }
            }
            Rectangle {
                visible: feedback.visible
                anchors.centerIn: parent
                width: parent.width; height: feedback.height + 20
                color: "#f0242426"; radius: 14
                Text {
                    id: feedback
                    anchors.centerIn: parent
                    width: parent.width - 12
                    visible: false; color: "white"; wrapMode: Text.Wrap
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
    }
    Rectangle {
        visible: !root.touch && root.opened
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        color: "black"; radius: 19; width: 254; height: 38
        Row {
            anchors.centerIn: parent
            Repeater {
                model: ["常用","远程","窗口"]
                Rectangle {
                    required property string modelData
                    required property int index
                    width: 82; height: 30; radius: 15
                    color: root.page === index ? "#353537" : nav.containsMouse ? "#212123" : "transparent"
                    Text { anchors.centerIn: parent; text: modelData; color: "white"; font.pixelSize: 13 }
                    MouseArea {
                        id: nav
                        anchors.fill: parent; hoverEnabled: true
                        onClicked: {
                            if (index === 2) root.listApps()
                            else root.page = index
                        }
                    }
                }
            }
        }
    }
}
