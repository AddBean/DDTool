import QtQuick
import QtQuick.Dialogs

Window {
    id: root
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | (searching ? 0 : Qt.WindowDoesNotAcceptFocus) | Qt.NoDropShadowWindowHint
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
    readonly property bool black: !light && !pine
    readonly property color accent: light ? "#00785c" : pine ? "#a9f6bf" : "#ffffff"
    readonly property color ink: light ? "#1a2632" : "#fafafa"
    readonly property color muted: light ? "#586777" : "#999999"
    readonly property color base: light ? "#f0f4f7" : pine ? "#09251f" : "#000000"
    readonly property color card: light ? "#ffffff" : pine ? "#14382e" : "transparent"
    readonly property color hover: light ? "#dcebe8" : pine ? "#285444" : "#171717"
    readonly property color wash: light ? "#dbf4ea" : pine ? "#285944" : "#202020"
    readonly property color line: light ? "#1706283e" : "#13ffffff"
    readonly property var tabs: windows ? [0,3,4,5] : [0,3,1,2,5]
    readonly property bool horizontal: !touch && !vertical
    readonly property int railWidth: 68
    readonly property int defaultPage: workbench.islandDefault === "commands" ? 3 : 0
    readonly property int horizontalWidth: 600
    property int triggerShift: 0
    readonly property int triggerOffset: 16 + rail.naturalStart + rail.pivot * rail.naturalStep
    property int safeTop: 0
    readonly property int topInset: edge === "top" ? safeTop : 0
    readonly property int headerY: edge === "top" ? topInset + rail.height : 0
    property real slide: 0
    NumberAnimation {
        id: reveal
        target: root; property: "slide"; from: 18; to: 0
        duration: 220; easing.type: Easing.OutCubic
    }
    onOpenedChanged: {
        if (opened && mode === "local") {
            if (edgeMenu) reveal.restart()
            page = defaultPage
            commands.positionViewAtBeginning()
        }
    }
    readonly property int bar: vertical ? 60 : touch ? 48 : opened && horizontal ? Math.max(52, cutHeight) : cutHeight
    property bool sorting: false
    property bool searching: false
    readonly property var sortKeys: ["smart", "recent", "name", "manual"]
    readonly property var sortNames: ["推荐", "最近", "名称", "手动"]
    readonly property int searchHeight: searching ? 46 : 0
    readonly property var glyphs: ({
        "phone-screenshot":"camera", "keep-awake":"shield", "postpone-lock":"clock",
        "lock-now":"lock", "finder":"folder", "downloads":"download", "applications":"library",
        "ipconfig":"wifi", "ifconfig":"wifi", "flushdns":"refresh", "netstat":"activity",
        "disk-space":"file", "battery":"power", "caffeinate":"shield", "display-sleep":"power",
        "restart-finder":"rotate", "network-settings":"wifi", "hosts":"file", "ncpa":"globe",
        "devmgmt":"wrench", "taskmgr":"activity", "env":"settings", "explorer":"refresh"
    })
    onSearchingChanged: {
        if (searching) {
            Qt.callLater(function() {
                if (!root.searching) return
                root.requestActivate()
                query.forceActiveFocus()
            })
        } else query.clear()
    }
    property bool expanded: false
    readonly property bool showingCommands: opened && page === 3
    readonly property int shadow: opened ? 16 : 0
    readonly property int normalHeight: vertical ? 446 : touch ? 298 : bar + 246 + topInset
    readonly property int commandSpace: showingCommands && !horizontal ? 40 + searchHeight : 0
    readonly property int extra: showingCommands && expanded && !searching
        ? Math.max(0, Math.min(Screen.desktopAvailableHeight - normalHeight - commandSpace - 48,
                              Math.ceil(commands.contentHeight - commands.baseHeight), 354)) : 0
    width: (vertical ? 366 : touch ? (opened ? 352 : 54) : (opened ? horizontalWidth : narrow)) + (vertical ? 1 : 2) * shadow
    height: opened ? normalHeight + commandSpace + extra + (vertical || touch ? 2 : 1) * shadow
                   : touch ? 64 : bar
    onPageChanged: { expanded = false; sorting = false; searching = false }

    NumberAnimation {
        id: retract
        target: root; property: "slide"; to: 18; duration: 120; easing.type: Easing.InCubic
        onFinished: root.dismiss()
    }
    function autoHide() {
        if (!retract.running) retract.start()
    }
    function cancelHide() {
        if (retract.running) {
            retract.stop()
            slide = 0
        }
    }
    function dismiss() {
        retract.stop()
        reveal.stop()
        slide = 0
        feedback.visible = false
        expanded = false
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
        appList.positionViewAtBeginning()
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
    Timer { id: leave; interval: 420; onTriggered: if (!root.pinned && !root.searching) root.dismiss() }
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
        readonly property bool wide: !root.touch && !compact
        signal clicked()
        radius: compact ? 11 : 18
        color: hit.containsMouse ? (headerButton && !root.edgeMenu && !root.touch ? "#303033" : root.hover) : compact ? "transparent" : root.card
        border.color: compact || root.black ? "transparent" : root.line
        Behavior on color { ColorAnimation { duration: 100 } }
        scale: hit.pressed ? 0.97 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        Row {
            visible: tile.wide
            x: root.vertical ? 3 : 16; anchors.verticalCenter: parent.verticalCenter; spacing: 13
            Item {
                anchors.verticalCenter: parent.verticalCenter
                width: tile.glyph === "smartphone" ? 40 : 26
                height: 54
                Icon {
                    anchors.centerIn: parent
                    name: tile.glyph === "smartphone" ? "island-phone" : tile.glyph
                    size: tile.glyph === "smartphone" ? 52 : 23
                    tint: tile.lit ? root.accent : root.ink
                }
                Rectangle {
                    visible: tile.glyph === "smartphone" && tile.lit
                    x: 28; y: 39; width: 13; height: 13; radius: 7
                    border.width: 2; border.color: root.base; color: "#b8e9cc"
                }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter; spacing: 5
                Text {
                    width: tile.width - (root.vertical ? 100 : 114); text: tile.title; textFormat: Text.PlainText
                    font.pixelSize: 14; font.weight: Font.Medium; color: root.ink; elide: Text.ElideRight
                }
                Text {
                    width: tile.width - (root.vertical ? 100 : 114); text: tile.detail; textFormat: Text.PlainText
                    font.pixelSize: 12; color: root.muted; elide: Text.ElideRight
                }
            }
        }
        Icon {
            visible: tile.wide && tile.glyph !== "shield"
            anchors.right: parent.right; anchors.rightMargin: 15; anchors.verticalCenter: parent.verticalCenter
            name: "chevron-right"; size: 15
            tint: tile.lit ? root.accent : root.muted; opacity: hit.containsMouse || tile.lit ? 1 : 0.55
        }
        Rectangle {
            visible: tile.wide && tile.glyph === "shield"
            anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
            width: 30; height: 18; radius: 9
            color: tile.lit ? root.accent : root.light ? "#cccccc" : "#303033"
            Behavior on color { ColorAnimation { duration: 160 } }
            Rectangle {
                x: tile.lit ? 15 : 3; y: 3; width: 12; height: 12; radius: 6
                color: tile.lit ? root.base : "#ababaf"
                Behavior on x { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
            }
        }
        Column {
            visible: !tile.wide
            anchors.centerIn: parent
            spacing: tile.compact ? 9 : 5
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: tile.compact ? 21 : 42
                height: width
                radius: width / 2
                color: tile.compact || root.black ? "transparent" : tile.lit ? root.wash : root.hover
                Icon {
                    anchors.centerIn: parent
                    name: tile.glyph
                    size: tile.headerButton ? 16 : 22
                    anchors.verticalCenterOffset: hit.containsMouse && !tile.headerButton ? -2 : 0
                    Behavior on anchors.verticalCenterOffset { NumberAnimation { duration: 140 } }
                    tint: tile.headerButton && !root.touch && !root.edgeMenu ? (tile.lit ? "white" : "#bcbcbc") : tile.lit ? root.accent : root.ink
                }
            }
            Text {
                visible: !!text
                anchors.horizontalCenter: parent.horizontalCenter
                width: tile.width - 8
                horizontalAlignment: Text.AlignHCenter
                text: tile.title
                textFormat: Text.PlainText
                color: root.black && tile.compact && !hit.containsMouse ? "#bbbbc1" : root.ink
                elide: Text.ElideRight
                font.pixelSize: tile.compact ? (root.horizontal ? 12 : 11) : root.touch ? 17 : 14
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
        title: root.confirmStop ? "确认停止？" : lit ? "守护中" : root.touch ? "开启守护" : "电源守护"
        detail: lit ? island.remaining : "8 小时 · 保持亮屏"
        onClicked: root.guard()
    }
    component Zoom: Tile {
        glyph: "maximize-2"
        title: "放大阅读"
        detail: "应用缩放  ⌘ +"
        onClicked: island.zoom(true)
    }
    // Draw inside transparent window margins so the shadow also works without a compositor effect.
    Repeater {
        model: root.opened ? 12 : 0
        Rectangle {
            required property int index
            readonly property int spread: index + 1
            x: shell.x - spread
            y: shell.y - spread + (root.edge === "bottom" ? -3 : 3)
            width: shell.width + 2 * spread
            height: shell.height + 2 * spread
            topLeftRadius: shell.topLeftRadius + spread
            topRightRadius: shell.topRightRadius + spread
            bottomLeftRadius: shell.bottomLeftRadius + spread
            bottomRightRadius: shell.bottomRightRadius + spread
            color: "black"
            opacity: (12 - index) * (root.light ? 0.0036 : 0.006)
        }
    }
    Rectangle {
        id: shell
        objectName: "islandShell"
        opacity: retract.running ? 1 - root.slide / 18 : 1
        transform: Translate {
            x: root.edge === "left" ? -root.slide : root.edge === "right" ? root.slide : 0
            y: root.edge === "top" ? -root.slide : root.edge === "bottom" ? root.slide : 0
        }
        x: root.edge === "left" ? 0 : root.shadow
        y: root.vertical || root.touch || root.edge === "bottom" ? root.shadow : 0
        width: root.vertical ? 366 : root.width - 2 * root.shadow
        height: root.height - (root.vertical || root.touch ? 2 : 1) * root.shadow
        color: root.touch || root.edgeMenu ? root.base : "black"
        // Edge and notch panels sit flush with the display, so a hairline would
        // separate them from the Mac cutout and the screen edge.
        border.width: root.touch ? 1 : 0
        border.color: root.touch ? root.line : "transparent"
        radius: root.opened ? 30 : root.touch ? 24 : 12
        topLeftRadius: root.touch || root.edge === "bottom" || root.edge === "right" ? radius : 0
        topRightRadius: root.touch || root.edge === "bottom" || root.edge === "left" ? radius : 0
        bottomLeftRadius: root.edge === "bottom" || root.edge === "left" ? 0 : radius
        bottomRightRadius: root.edge === "bottom" || root.edge === "right" ? 0 : radius
        Behavior on width { enabled: !root.edgeMenu && !root.showingCommands; NumberAnimation { duration: 280; easing.type: Easing.OutCubic } }
        Behavior on height { enabled: !root.edgeMenu && !root.showingCommands; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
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
            id: header
            x: root.edge === "left" ? root.railWidth : 0
            y: root.headerY
            width: parent.width - (root.vertical ? root.railWidth : 0)
            height: root.touch && !root.opened ? 64 : root.bar
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: { if (root.opened) root.dismiss(); else root.opened = true }
            }
            Icon {
                x: 16; anchors.verticalCenter: parent.verticalCenter
                visible: !root.opened && (root.touch || root.activeTask)
                name: root.touch || root.opened ? "panel-left" : workbench.powerActive ? "shield" : "smartphone"
                size: root.touch ? 22 : 16; tint: root.touch || root.edgeMenu ? root.accent : "#ffffff"
            }
            Text {
                id: heading
                x: root.page === 2 && root.choosingWindow ? 50 : 24; anchors.verticalCenter: parent.verticalCenter
                visible: root.opened
                color: root.touch || root.edgeMenu ? root.ink : "white"; font.pixelSize: 17
                font.weight: Font.Medium
                text: root.page === 2 ? (root.choosingWindow ? "选择窗口" : "切换应用")
                                      : ["常用工具", "远程控制", "", "快捷指令"][root.page]
            }
            Tile {
                visible: root.opened && root.page === 2 && root.choosingWindow
                x: 10; width: 36; height: parent.height
                compact: true; headerButton: true; glyph: "left"
                onClicked: root.listApps()
            }
            Text {
                visible: (root.showingCommands && !root.vertical) || (root.opened && root.page === 2)
                anchors.left: heading.right; anchors.leftMargin: 9
                anchors.verticalCenter: heading.verticalCenter
                text: root.page === 2 ? root.entries.length : commands.count
                font.pixelSize: 11; color: root.edgeMenu || root.touch ? root.muted : "#999999"
            }
            Text {
                anchors.right: parent.right; anchors.rightMargin: root.showingCommands ? parent.width - (root.vertical ? 110 : 164) : root.opened ? (root.edgeMenu ? 76 : 52) : 10
                anchors.verticalCenter: parent.verticalCenter
                visible: !root.touch && (mirrorView.recording || (!root.opened && root.activeTask))
                color: mirrorView.recording ? "#ff675d" : root.accent
                font.pixelSize: 11
                text: mirrorView.recording ? (root.showingCommands && root.vertical ? "●" : "● " + mirrorView.elapsed) : mirrorView.active ? "投屏中" : "守护中"
            }
            Tile {
                visible: root.opened && root.touch
                anchors.right: parent.right; anchors.rightMargin: 54
                width: 44; height: parent.height
                compact: true
                glyph: root.page === 3 ? "home" : "terminal"
                onClicked: root.page = root.page === 3 ? 1 : 3
            }
            Rectangle {
                id: sortButton
                objectName: "islandSort"
                visible: root.showingCommands
                anchors.right: parent.right; anchors.rightMargin: root.touch ? 100 : root.edgeMenu ? 104 : 86
                anchors.verticalCenter: parent.verticalCenter
                width: 80; height: Math.min(32, parent.height); radius: 9
                color: sortHit.containsMouse || root.sorting ? (root.edgeMenu || root.touch ? root.hover : "#191919") : "transparent"
                Row {
                    anchors.centerIn: parent; spacing: 5
                    Text {
                        text: root.sortNames[root.sortKeys.indexOf(workbench.islandSort)] + "排序"
                        color: root.edgeMenu || root.touch ? root.muted : "#bcbcbc"; font.pixelSize: 12
                    }
                    Icon { anchors.verticalCenter: parent.verticalCenter; name: "chevron-down"; size: 13; tint: root.edgeMenu || root.touch ? root.muted : "#bcbcbc" }
                }
                MouseArea {
                    id: sortHit
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: root.sorting = !root.sorting
                }
            }
            Tile {
                visible: root.showingCommands && !root.touch
                objectName: "islandSearch"
                anchors.right: parent.right; anchors.rightMargin: root.edgeMenu ? 72 : 48
                width: 34; height: Math.min(parent.height, 34); anchors.verticalCenter: parent.verticalCenter
                compact: true; headerButton: true; glyph: root.searching ? "x" : "search"
                onClicked: root.searching = !root.searching
            }
            Tile {
                visible: root.opened && root.edgeMenu
                anchors.right: parent.right; anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                width: 30; height: 30; compact: true; headerButton: true
                glyph: "x"
                onClicked: root.dismiss()
            }
            Tile {
                visible: root.opened
                anchors.right: parent.right; anchors.rightMargin: root.edgeMenu ? 38 : 8
                width: root.edgeMenu ? 32 : 40; height: Math.min(parent.height, root.touch ? 44 : 34); anchors.verticalCenter: parent.verticalCenter
                compact: true; lit: root.pinned
                headerButton: true
                glyph: root.touch ? "x" : root.pinned ? "pin-off" : "pin"
                onClicked: {
                    if (root.touch) root.dismiss()
                    else root.pinned = !root.pinned
                }
            }
        }
        Rectangle {
            id: searchField
            objectName: "islandSearchField"
            visible: root.searching
            x: body.x
            y: header.y + root.bar + 3
            width: body.width; height: 38; radius: 19
            color: query.activeFocus ? (root.light ? "#ffffff" : root.pine ? "#1b4639" : "#1c1c1e") : root.hover
            border.width: 1
            border.color: query.activeFocus ? root.accent : root.line
            Behavior on color { ColorAnimation { duration: 120 } }
            Behavior on border.color { ColorAnimation { duration: 120 } }
            Icon {
                x: 14; anchors.verticalCenter: parent.verticalCenter
                name: "search"; size: 16
                tint: query.activeFocus ? root.accent : root.muted
            }
            TextInput {
                id: query
                objectName: "islandQuery"
                x: 40
                width: parent.width - (query.text ? 76 : 54)
                height: parent.height
                verticalAlignment: TextInput.AlignVCenter
                clip: true
                color: root.ink
                font.pixelSize: 14
                selectByMouse: true
                selectionColor: root.wash
                selectedTextColor: root.ink
                Keys.onEscapePressed: root.searching = false
                Text {
                    visible: !query.text && !query.preeditText
                    anchors.verticalCenter: parent.verticalCenter
                    text: "搜索快捷指令…"
                    color: root.muted
                    font: query.font
                }
            }
            Tile {
                visible: !!query.text
                anchors.right: parent.right; anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                width: 30; height: 30
                compact: true; headerButton: true; glyph: "x"
                onClicked: query.clear()
            }
        }
        Item {
            id: body
            objectName: "topMenuBody"
            x: header.x + (root.vertical ? 22 : 12)
            y: header.y + root.bar + 4 + root.searchHeight
            width: root.vertical ? 254 : root.touch ? 328 : 576
            height: root.horizontal && !root.showingCommands ? 188 : commands.baseHeight + root.extra
            opacity: root.opened && shell.width >= width ? 1 : 0
            enabled: opacity > 0.9
            Behavior on opacity { NumberAnimation { duration: 135 } }
            Item {
                anchors.fill: parent
                readonly property int featureWidth: root.vertical ? body.width : 284
                readonly property int featureHeight: root.vertical ? 84 : 82
                visible: root.page < 2 && !root.touch
                Rectangle {
                    visible: root.horizontal
                    x: 16; y: 93; width: parent.width - 32; height: 1; color: root.line
                }
                Tile {
                    visible: root.page === 0
                    width: parent.featureWidth; height: parent.featureHeight
                    glyph: "smartphone"
                    lit: mirrorView.active || workbench.connected
                    title: mirrorView.active ? mirrorView.device : workbench.connected ? workbench.phoneStatus : "手机设备"
                    detail: mirrorView.active ? mirrorView.resolution : workbench.connected ? "已连接 · " + workbench.phoneTransport : "打开移动开发"
                    onClicked: root.tool("mirror")
                }
                Guard { visible: root.page === 1; width: parent.featureWidth; height: parent.featureHeight }
                Rectangle {
                    y: root.vertical ? 126 : 104
                    width: body.width; height: root.vertical ? 152 : 82; radius: 18; color: root.card; border.color: root.black ? "transparent" : root.line
                    Grid {
                        anchors.centerIn: parent
                        columns: root.page === 0 ? (root.vertical ? 4 : 7) : (root.vertical ? 3 : 6)
                        Repeater {
                            model: root.page === 0 ? [
                                ["panel-left","投屏","mirror"],["camera","截屏","screenshot"],
                                ["record",mirrorView.recording ? "停止" : mirrorView.ready ? "录屏" : "投屏录制","record"],
                                ["terminal","指令","commands"],["search","搜索","search"],
                                ["power","定时关机","shutdown"],
                                root.windows ? ["clock","防睡眠","power"] : ["maximize-2","放大","plus"]
                            ] : [
                                ["rows","切换窗口","windows"],["plus","放大","plus"],["minus","缩小","minus"],
                                ["smartphone","触控模式","touch"],["clock","守护设置","power"],["search","搜索","search"]
                            ]
                            Tile {
                                required property var modelData
                                width: root.page === 0 ? (root.vertical ? 65 : 81) : (root.vertical ? 84 : 94); height: root.vertical ? 76 : 78; compact: true
                                glyph: modelData[0]
                                lit: modelData[2] === "shutdown" && workbench.shutdownActive
                                title: lit ? workbench.shutdownCountdown : modelData[1]
                                onClicked: {
                                    let key = modelData[2]
                                    if (key === "plus" || key === "minus") island.zoom(key === "plus")
                                    else root.tool(key)
                                }
                            }
                        }
                    }
                }
                Text {
                    visible: root.vertical
                    y: 98; x: 3; text: "快捷操作"; color: root.muted; font.pixelSize: 11; font.letterSpacing: 1
                }
                Rectangle { visible: root.vertical; x: 66; y: 105; width: parent.width - 66; height: 1; color: root.line }
                Rectangle { visible: root.vertical; y: 290; width: parent.width; height: 1; color: root.line }
                Guard { x: root.vertical ? 0 : 292; y: root.vertical ? 292 : 0; visible: root.page === 0; width: parent.featureWidth; height: parent.featureHeight }
                Zoom { x: root.vertical ? 0 : 292; y: root.vertical ? 292 : 0; visible: root.page === 1; width: parent.featureWidth; height: parent.featureHeight }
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
                objectName: "islandCommands"
                readonly property int baseHeight: root.vertical ? 370 : root.touch ? 232 : 150
                property int dropIndex: -1
                property real pointerY: 0
                property real pointerX: 0
                property bool draggingCommand: false
                function updateDrop() {
                    dropIndex = indexAt(pointerX + contentX, pointerY + contentY)
                }
                function stopDrag() {
                    draggingCommand = false
                    dropIndex = -1
                }
                Timer {
                    interval: 35
                    repeat: true
                    running: commands.draggingCommand
                    onTriggered: {
                        let step = commands.pointerY < 14 ? -9 : commands.pointerY > commands.height - 14 ? 9 : 0
                        if (!step) return
                        commands.contentY = Math.max(0, Math.min(commands.contentHeight - commands.height, commands.contentY + step))
                        commands.updateDrop()
                    }
                }
                visible: root.page === 3
                anchors.fill: parent
                clip: true
                cellWidth: root.vertical ? body.width : body.width / 2
                cellHeight: root.touch ? 77 : root.vertical ? 52 : 50
                boundsBehavior: Flickable.StopAtBounds
                model: {
                    if (!visible) return []
                    const term = query.text.trim().toLowerCase()
                    return term ? workbench.islandActions.filter(a => (a.name + " " + a.group).toLowerCase().includes(term))
                                : workbench.islandActions
                }
                onModelChanged: stopDrag()
                delegate: Rectangle {
                    id: command
                    required property var modelData
                    required property int index
                    HoverHandler { id: rowHover }
                    readonly property bool highlighted: rowHover.hovered || commandMouse.containsMouse || pinHit.containsMouse
                    width: commands.cellWidth - 6; height: commands.cellHeight - 3; radius: 12
                    border.color: commands.dropIndex === index ? root.muted : "transparent"
                    opacity: commands.draggingCommand && commandMouse.pressed ? 0.56 : 1
                    color: commands.dropIndex === index ? root.wash : highlighted ? root.hover : "transparent"
                    Behavior on color { ColorAnimation { duration: 110 } }
                    Icon {
                        x: 14; anchors.verticalCenter: parent.verticalCenter
                        name: root.glyphs[modelData.key.replace(/^preset-/, "").replace(/-macos$/, "")] || "terminal"
                        size: 19; tint: highlighted ? root.ink : root.black ? "#bcbcbc" : root.muted
                    }
                    Text {
                        x: 45; anchors.verticalCenter: parent.verticalCenter
                        width: command.width - 83; text: modelData.name; color: root.ink
                        font.pixelSize: 13; elide: Text.ElideRight; textFormat: Text.PlainText
                    }
                    MouseArea {
                        id: commandMouse
                        width: parent.width - 34; height: parent.height
                        hoverEnabled: true
                        cursorShape: commands.draggingCommand ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                        property point start
                        preventStealing: !root.touch || start.x < 26
                        onPressed: mouse => start = Qt.point(mouse.x, mouse.y)
                        onPositionChanged: mouse => {
                            if (!pressed || (!commands.draggingCommand && Math.hypot(mouse.x-start.x, mouse.y-start.y) < 6)) return
                            let point = mapToItem(commands, mouse.x, mouse.y)
                            commands.pointerX = point.x
                            commands.pointerY = point.y
                            commands.draggingCommand = true
                            commands.updateDrop()
                        }
                        onCanceled: commands.stopDrag()
                        onReleased: mouse => {
                            if (commands.draggingCommand) {
                                let target = commands.model[commands.dropIndex]
                                commands.stopDrag()
                                if (target) workbench.moveIslandAction(modelData.key, target.key)
                            } else if (containsMouse) root.tool("action:" + modelData.key)
                        }
                    }
                    Rectangle {
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        width: 34; height: parent.height; radius: 9
                        visible: modelData.pinned || command.highlighted || root.touch
                        color: "transparent"
                        Icon { anchors.centerIn: parent; name: "pin"; size: 14; rotation: modelData.pinned ? 35 : 0; tint: modelData.pinned ? root.accent : root.muted }
                        MouseArea {
                            id: pinHit
                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            Accessible.name: modelData.pinned ? "取消置顶" : "置顶"
                            onClicked: {
                                commands.positionViewAtBeginning()
                                workbench.toggleIslandPin(modelData.key)
                            }
                        }
                    }
                }
                Rectangle {
                    visible: commands.visibleArea.heightRatio < 1 && commands.moving
                    x: commands.width - 3
                    width: 3; radius: 1.5
                    height: Math.max(12,commands.height * commands.visibleArea.heightRatio)
                    y: commands.visibleArea.yPosition * commands.height
                    color: root.muted
                }
                Text { visible: !commands.count; anchors.centerIn: parent; color: root.muted; text: root.searching ? "没有找到指令" : "在工作台添加快捷指令" }
            }
            Rectangle {
                objectName: "island-expand"
                anchors.horizontalCenter: parent.horizontalCenter
                visible: root.showingCommands && !root.searching && commands.contentHeight > commands.baseHeight
                y: parent.height + 3
                width: 108; height: 32; radius: 9
                color: more.containsMouse ? root.hover : "transparent"
                Row {
                    anchors.centerIn: parent; spacing: 6
                    Text { text: root.expanded ? "收起" : "展开全部"; font.pixelSize: 12; color: more.containsMouse ? root.ink : root.muted }
                    Icon { anchors.verticalCenter: parent.verticalCenter; rotation: root.expanded ? 180 : 0; name: "chevron-down"; size: 14; tint: root.muted }
                }
                MouseArea {
                    id: more
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: root.expanded = !root.expanded
                }
            }
            GridView {
                id: appList
                anchors.fill: parent
                visible: root.page === 2
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                cellWidth: root.vertical ? body.width : body.width / 2
                cellHeight: root.touch ? 77 : root.vertical ? 52 : 47
                model: root.entries
                Text {
                    visible: !appList.count; anchors.centerIn: parent
                    text: "暂无可切换的应用"; color: root.muted; font.pixelSize: 13
                }
                delegate: Rectangle {
                    required property string modelData
                    required property int index
                    width: GridView.view.cellWidth - 5
                    height: GridView.view.cellHeight - 5
                    radius: 12; color: target.containsMouse ? root.hover : "transparent"
                    Behavior on color { ColorAnimation { duration: 100 } }
                    Icon {
                        x: 14; anchors.verticalCenter: parent.verticalCenter
                        name: root.choosingWindow ? "rows" : "panel-left"; size: 18
                        tint: target.containsMouse ? root.ink : root.muted
                    }
                    Text {
                        x: 45; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 60
                        text: modelData; color: root.ink; textFormat: Text.PlainText
                        font.pixelSize: root.touch ? 15 : 13; elide: Text.ElideRight
                    }
                    MouseArea {
                        id: target
                        cursorShape: Qt.PointingHandCursor
                        anchors.fill: parent; hoverEnabled: true
                        onClicked: {
                            let next = island.activate(index)
                            if (next.length) {
                                root.choosingWindow = true
                                root.entries = next
                                appList.positionViewAtBeginning()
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
        Item {
            id: rail
            visible: !root.touch && root.opened
            width: root.vertical ? root.railWidth : parent.width
            height: root.vertical ? parent.height : 48
            x: root.edge === "right" ? parent.width - width : 0
            y: root.vertical || root.edge === "top" ? root.topInset : parent.height - height
            readonly property int selected: Math.max(0, root.tabs.indexOf(root.page))
            // On small displays the window may hit a corner. Compress the rail
            // just enough to keep the requested tab under the trigger point.
            readonly property int count: root.tabs.length - (root.vertical ? 1 : 0)
            readonly property real pivot: root.tabs.indexOf(root.defaultPage) + 0.5
            readonly property int naturalStep: root.vertical ? 62 : Math.floor((root.horizontalWidth - 24) / count)
            readonly property int naturalStart: root.vertical ? (root.normalHeight - count * naturalStep) / 2 : 12
            readonly property real target: naturalStart + naturalStep * pivot + root.triggerShift
            readonly property int limit: root.vertical ? root.normalHeight - 68 : width - 12
            readonly property int step: Math.max(root.vertical ? 46 : 60,
                Math.min(naturalStep, Math.floor((limit - target) / (count - pivot))))
            readonly property int start: Math.max(root.vertical ? 56 : 12,
                Math.min(limit - count * step, Math.round(target - pivot * step)))
            Rectangle {
                x: root.edge === "right" ? 0 : root.vertical ? parent.width - 1 : 16
                y: root.vertical ? 18 : root.edge === "top" ? parent.height - 1 : 0
                width: root.vertical ? 1 : parent.width - 32
                height: root.vertical ? parent.height - 36 : 1
                color: root.line
            }
            Icon {
                visible: root.vertical || (root.edgeMenu && rail.start >= 68)
                x: root.vertical ? (rail.width - width) / 2 : 23
                y: root.vertical ? 23 : 11; name: "island-dd"; size: 26; tint: root.ink
            }
            Repeater {
                model: root.tabs
                Item {
                    id: tab
                    required property int index
                    required property int modelData
                    objectName: "island-tab-" + modelData
                    readonly property bool current: root.page === modelData
                    readonly property string label: ["常用","远程","窗口","快捷","搜索","设置"][modelData]
                    Accessible.name: label
                    width: root.vertical ? rail.width : rail.step
                    height: root.vertical ? rail.step : rail.height
                    x: root.vertical ? 0 : rail.start + index * rail.step
                    y: !root.vertical ? 0 : modelData === 5 ? rail.height - height - 6 : rail.start + index * rail.step
                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: root.vertical ? 8 : 5
                        radius: 13
                        color: nav.containsMouse && !tab.current ? root.hover : "transparent"
                        Behavior on color { ColorAnimation { duration: 140 } }
                    }
                    Grid {
                        anchors.centerIn: parent
                        columns: root.vertical ? 1 : 2
                        horizontalItemAlignment: Grid.AlignHCenter
                        verticalItemAlignment: Grid.AlignVCenter
                        spacing: 6
                        scale: nav.pressed ? 0.94 : 1
                        Behavior on scale { NumberAnimation { duration: 100 } }
                        Icon {
                            name: ["home","panel-left","rows","bolt","search","settings"][tab.modelData]
                            size: root.vertical ? 20 : 16
                            tint: tab.current ? root.accent : nav.containsMouse ? root.ink : root.muted
                            Behavior on tint { ColorAnimation { duration: 140 } }
                        }
                        Text {
                            visible: !root.vertical || tab.modelData !== 5
                            text: tab.label
                            color: tab.current ? root.accent : nav.containsMouse ? root.ink : root.muted
                            font.pixelSize: root.vertical ? 11 : 12
                        }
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
            Rectangle {
                width: root.vertical ? 3 : 24
                height: root.vertical ? 22 : 3
                radius: 2; color: root.accent
                property real centerPosition: rail.start + (rail.selected + 0.5) * rail.step
                Behavior on centerPosition {
                    enabled: root.opened && !reveal.running
                    NumberAnimation { duration: 180; easing.type: Easing.OutCubic }
                }
                x: root.vertical ? (root.edge === "left" ? 0 : rail.width - width) : centerPosition - width / 2
                y: root.vertical ? centerPosition - height / 2 : root.edge === "top" ? 0 : rail.height - height
                Repeater {
                    model: 4
                    Rectangle {
                        required property int index
                        anchors.fill: parent; anchors.margins: -2 * (index + 1)
                        radius: 10; color: root.accent; opacity: 0.035
                    }
                }
            }
        }
        MouseArea {
            anchors.fill: parent
            visible: root.sorting
            Rectangle {
                anchors.fill: parent; color: root.base; opacity: 0.48
                topLeftRadius: shell.topLeftRadius; topRightRadius: shell.topRightRadius
                bottomLeftRadius: shell.bottomLeftRadius; bottomRightRadius: shell.bottomRightRadius
            }
            onClicked: root.sorting = false
            onWheel: wheel => wheel.accepted = true
        }
        Rectangle {
            visible: root.sorting
            x: header.x + sortButton.x - 28; y: header.y + root.bar - 2
            width: 116; height: 144; radius: 14; color: root.black ? "#141414" : root.card; border.color: root.line
            Column {
                anchors.centerIn: parent
                Repeater {
                    model: root.sortKeys
                    Rectangle {
                        required property string modelData
                        required property int index
                        objectName: "island-" + modelData
                        width: 106; height: 33; radius: 9
                        color: choice.containsMouse ? root.wash : "transparent"
                        Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: root.sortNames[index] + "排序"; color: root.ink; font.pixelSize: 12 }
                        Icon { x: 80; anchors.verticalCenter: parent.verticalCenter; name: "check"; size: 15; tint: root.accent; visible: workbench.islandSort === modelData }
                        MouseArea {
                            id: choice
                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                commands.positionViewAtBeginning()
                                root.sorting = false
                                workbench.setIslandSort(modelData)
                            }
                        }
                    }
                }
            }
        }
    }
}
