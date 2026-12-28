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
    property string edge: ""
    readonly property bool edgeMenu: edge !== ""
    readonly property bool vertical: edge === "left" || edge === "right"
    property bool windows: Qt.platform.os === "windows"
    readonly property bool light: workbench.islandStyle === "pearl"
    readonly property bool pine: workbench.islandStyle === "pine"
    readonly property color mint: light ? "#00785c" : pine ? "#a9f6bf" : "#76ebaa"
    readonly property color ink: light ? "#1a2632" : "#fafafa"
    readonly property color muted: light ? "#586777" : "#b5bfc6"
    readonly property color base: light ? "#f0f4f7" : pine ? "#09251f" : "#070709"
    readonly property color card: light ? "#ffffff" : pine ? "#14382e" : "#1b1b1e"
    readonly property color hover: light ? "#dcebe8" : pine ? "#285444" : "#333338"
    readonly property color wash: light ? "#dbf4ea" : pine ? "#285944" : "#19372a"
    readonly property color line: light ? "#1706283e" : "#13ffffff"
    readonly property var tabs: windows ? [0,3,4,5] : [0,3,1,2,5]
    readonly property int bar: touch ? 48 : cutHeight
    width: vertical ? 362 : touch ? (opened ? 352 : 54) : (opened ? 620 : narrow)
    height: vertical ? 422 : touch ? (opened ? 298 : 64) : bar + (opened ? 178 : 0)

    function dismiss() {
        feedback.visible = false
        opened = false
        pinned = false
        confirmStop = false
        enter.stop()
        leave.stop()
        if (page >= 2) page = mode === "local" ? 0 : 1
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
        if (key === "commands") { page = 3; return }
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
            if (root.edgeMenu || root.mode !== "local") return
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
        property bool headerButton: false
        property bool lit: false
        property bool compact: false
        signal clicked()
        radius: compact ? 11 : 18
        color: hit.containsMouse ? (headerButton && !root.edgeMenu && !root.touch ? "#303033" : root.hover) : compact ? "transparent" : root.card
        border.color: compact ? "transparent" : root.line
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
                color: tile.compact ? "transparent" : tile.lit ? root.wash : root.hover
                Icon {
                    anchors.centerIn: parent
                    name: tile.glyph
                    size: tile.compact ? 19 : 22
                    tint: tile.headerButton && !root.touch && !root.edgeMenu ? (tile.lit ? "#76ebaa" : "white") : tile.lit ? root.mint : root.ink
                }
            }
            Text {
                visible: !!text
                anchors.horizontalCenter: parent.horizontalCenter
                width: tile.width - 8
                horizontalAlignment: Text.AlignHCenter
                text: tile.title
                textFormat: Text.PlainText
                color: root.ink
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
                color: root.muted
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
        x: root.vertical ? (root.edge === "left" ? 0 : root.width - width) : (root.width - width) / 2
        y: root.edge === "bottom" ? root.height - height : 0
        width: root.vertical ? 268 : root.opened ? (root.touch ? 352 : 600) : root.width
        height: root.vertical || root.touch ? root.height : root.bar + (root.opened ? 134 : 0)
        color: root.touch || root.edgeMenu ? root.base : "black"
        border.color: root.edgeMenu || root.touch ? root.line : "transparent"
        radius: root.opened ? 26 : root.touch ? 24 : 12
        topLeftRadius: root.touch || root.edge === "bottom" || root.edge === "right" ? radius : 0
        topRightRadius: root.touch || root.edge === "bottom" || root.edge === "left" ? radius : 0
        bottomLeftRadius: root.edge === "bottom" || root.edge === "left" ? 0 : radius
        bottomRightRadius: root.edge === "bottom" || root.edge === "right" ? 0 : radius
        Behavior on width { enabled: !root.edgeMenu; NumberAnimation { duration: 280; easing.type: Easing.OutCubic } }
        Behavior on height { enabled: !root.edgeMenu; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        Rectangle {
            visible: !root.edgeMenu && !root.touch && root.opened && (root.light || root.pine)
            y: root.bar
            width: parent.width
            height: Math.max(0,parent.height - y)
            color: root.base
            bottomLeftRadius: 25; bottomRightRadius: 25
        }
        Repeater {
            model: root.edgeMenu || root.touch || !root.opened ? 0 : 2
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
                name: root.touch || root.opened ? "panel-left" : workbench.powerActive ? "shield" : "smartphone"
                size: root.touch ? 22 : 16; tint: root.touch || root.edgeMenu ? root.mint : "#76ebaa"
            }
            Text {
                x: root.touch ? 47 : 40; anchors.verticalCenter: parent.verticalCenter
                visible: root.opened
                color: root.touch || root.edgeMenu ? root.ink : "white"; font.pixelSize: root.touch ? 15 : 12
                text: root.page === 3 ? "快捷指令" : root.page === 2 ? (root.choosingWindow ? "选择窗口" : "切换应用") : "豆荚"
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
                visible: root.opened && root.touch
                anchors.right: parent.right; anchors.rightMargin: 54
                width: 44; height: parent.height
                compact: true
                glyph: root.page === 3 ? "home" : "terminal"
                onClicked: root.page = root.page === 3 ? 1 : 3
            }
            Tile {
                visible: root.opened && root.page === 3 && !root.touch
                anchors.left: parent.left; anchors.leftMargin: 112
                width: 36; height: parent.height
                compact: true; headerButton: true; glyph: "search"
                onClicked: root.tool("search")
            }
            Tile {
                visible: root.opened
                anchors.right: parent.right; anchors.rightMargin: 8
                width: 40; height: parent.height
                compact: true; lit: root.pinned
                headerButton: true
                glyph: root.touch ? "x" : root.pinned ? "pin-off" : "pin"
                onClicked: {
                    if (root.touch) root.dismiss()
                    else root.pinned = !root.pinned
                }
            }
        }
        Item {
            id: body
            objectName: "topMenuBody"
            anchors.horizontalCenter: parent.horizontalCenter
            y: root.bar + 4
            width: root.vertical ? 244 : root.touch ? 328 : 576
            height: root.vertical ? 370 : root.touch ? 232 : 118
            opacity: root.opened && shell.width >= width ? 1 : 0
            enabled: opacity > 0.9
            Behavior on opacity { NumberAnimation { duration: 135 } }
            Grid {
                columns: root.vertical ? 1 : 3
                visible: root.page < 2 && !root.touch
                spacing: 8
                Tile {
                    visible: root.page === 0
                    width: root.vertical ? body.width : 158; height: 118
                    glyph: "smartphone"
                    lit: mirrorView.active || workbench.connected
                    title: mirrorView.active ? mirrorView.device : workbench.connected ? workbench.phoneStatus : "手机设备"
                    detail: mirrorView.active ? mirrorView.resolution : "打开移动开发"
                    onClicked: root.tool("mirror")
                }
                Guard { visible: root.page === 1; width: root.vertical ? body.width : 158; height: 118 }
                Rectangle {
                    width: 244; height: 118; radius: 18; color: root.card; border.color: root.line
                    Grid {
                        anchors.centerIn: parent
                        columns: 3
                        Repeater {
                            model: root.page === 0 ? [
                                ["panel-left","投屏","mirror"],["camera","截屏","screenshot"],
                                ["record",mirrorView.recording ? "停止" : mirrorView.ready ? "录屏" : "投屏录制","record"],
                                ["terminal","指令","commands"],["search","搜索","search"],
                                root.windows ? ["clock","防睡眠","power"] : ["maximize-2","放大","plus"]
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
                Guard { visible: root.page === 0; width: root.vertical ? body.width : 158; height: 118 }
                Zoom { visible: root.page === 1; width: root.vertical ? body.width : 158; height: 118 }
            }
            Grid {
                visible: root.touch && root.page < 2
                columns: 2; spacing: 8
                Tile { width: 160; height: 112; glyph: "rows"; title: "切换窗口"; onClicked: root.listApps() }
                Zoom { width: 160; height: 112 }
                Guard { width: 160; height: 112 }
                Tile { width: 160; height: 112; glyph: "minimize-2"; title: "缩小阅读"; onClicked: island.zoom(false) }
            }
            GridView {
                id: commands
                visible: root.page === 3
                anchors.fill: parent
                clip: true
                cellWidth: root.vertical ? body.width : root.touch ? 164 : 192
                cellHeight: root.touch ? 77 : 59
                boundsBehavior: Flickable.StopAtBounds
                model: visible ? workbench.islandActions : []
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: commands.cellWidth - 5; height: commands.cellHeight - 5; radius: 14
                    color: commandMouse.containsMouse ? root.hover : root.card
                    border.color: root.line
                    Rectangle {
                        x: 10; anchors.verticalCenter: parent.verticalCenter
                        width: 32; height: 32; radius: 10; color: root.wash
                        Icon {
                            anchors.centerIn: parent
                            name: workbench.favorites.includes(modelData.key) ? "pin" : "terminal"
                            size: 16; tint: root.mint
                        }
                    }
                    Column {
                        x: 51; anchors.verticalCenter: parent.verticalCenter; spacing: 2
                        Text { width: commands.cellWidth - 65; text: modelData.name; color: root.ink; font.pixelSize: 13; font.weight: Font.Medium; elide: Text.ElideRight; textFormat: Text.PlainText }
                        Text { width: commands.cellWidth - 65; text: modelData.group; color: root.muted; font.pixelSize: 11; elide: Text.ElideRight; textFormat: Text.PlainText }
                    }
                    MouseArea {
                        id: commandMouse
                        anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.tool("action:" + modelData.key)
                    }
                }
                Rectangle {
                    visible: commands.visibleArea.heightRatio < 1
                    x: commands.width - 3
                    width: 3; radius: 1.5
                    height: Math.max(12,commands.height * commands.visibleArea.heightRatio)
                    y: commands.visibleArea.yPosition * commands.height
                    color: root.mint
                }
                Text { visible: !commands.count; anchors.centerIn: parent; color: root.muted; text: "在工作台添加快捷指令" }
            }
            GridView {
                anchors.fill: parent
                visible: root.page === 2
                clip: true
                cellWidth: root.vertical ? body.width : root.touch ? 164 : 144
                cellHeight: root.touch ? 77 : 59
                model: root.entries
                delegate: Rectangle {
                    required property string modelData
                    required property int index
                    width: GridView.view.cellWidth - 5
                    height: GridView.view.cellHeight - 5
                    radius: 14; color: target.containsMouse ? root.hover : root.card
                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 12
                        text: modelData; color: root.ink; textFormat: Text.PlainText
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
                color: root.hover; radius: 14
                Text {
                    id: feedback
                    anchors.centerIn: parent
                    width: parent.width - 12
                    visible: false; color: root.ink; wrapMode: Text.Wrap
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
    }
    Rectangle {
        visible: !root.touch && root.opened
        x: root.vertical ? (root.edge === "left" ? root.width - width : 0) : (root.width - width) / 2
        y: root.vertical ? (root.height - height) / 2 : root.edge === "bottom" ? 0 : root.height - height
        color: root.base; radius: 19
        width: root.vertical ? 88 : root.tabs.length * 80 + 8
        height: root.vertical ? root.tabs.length * 42 + 8 : 38
        border.color: root.line
        Grid {
            columns: root.vertical ? 1 : root.tabs.length
            anchors.centerIn: parent
            Repeater {
                model: root.tabs
                Rectangle {
                    required property int modelData
                    readonly property bool current: root.page === modelData
                    width: 80; height: root.vertical ? 42 : 30; radius: 15
                    color: current ? root.wash : nav.containsMouse ? root.hover : "transparent"
                    Behavior on color { ColorAnimation { duration: 125 } }
                    Row {
                        anchors.centerIn: parent; spacing: 5
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            name: ["home","panel-left","rows","terminal","search","settings"][modelData]
                            size: 15; tint: current ? root.mint : root.muted
                        }
                        Text { text: ["常用","远程","窗口","指令","搜索","设置"][modelData]; color: current ? root.mint : root.ink; font.pixelSize: 12 }
                    }
                    MouseArea {
                        id: nav
                        anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (modelData === 2) root.listApps()
                            else if (modelData === 4) root.tool("search")
                            else if (modelData === 5) root.tool("settings")
                            else root.page = modelData
                        }
                    }
                }
            }
        }
    }
}
