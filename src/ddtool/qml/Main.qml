import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts
import QtQuick.Window

Basic.ApplicationWindow {
    id: window
    UpdateWindow {}
    ToolResultWindow {}
    objectName: "ddtoolWorkbench"
    title: "豆荚工具"
    readonly property bool windowsFrame: Qt.platform.os === "windows"
    readonly property bool maximized: visibility === Window.Maximized
    readonly property bool resizeFrame: windowsFrame && visibility === Window.Windowed
    // Qt's expanded Windows caption paints its own hover surface over the QML title bar.
    flags: Qt.Window | (windowsFrame ? Qt.FramelessWindowHint
                        : Qt.platform.os === "osx" ? Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint : 0)
    function toggleMaximized() {
        if (maximized) showNormal()
        else if (visibility !== Window.FullScreen) showMaximized()
    }
    topPadding: 0
    minimumWidth: 800
    minimumHeight: 535
    width: Math.min(Math.max(minimumWidth, workbench.layoutValue("width")), Math.max(minimumWidth, Screen.desktopAvailableWidth))
    height: Math.min(Math.max(minimumHeight, workbench.layoutValue("height")), Math.max(minimumHeight, Screen.desktopAvailableHeight))
    color: Theme.canvas
    readonly property int frameInset: Theme.dark || (windowsFrame && !resizeFrame) ? 0 : 1
    background: Rectangle { color: Theme.canvas; border.color: Theme.line; border.width: window.frameInset }
    property bool recording: false
    property bool canHide: false
    property string page: "actions"
    property var history: ["actions"]
    property int position: 0
    onPageChanged: {
        if (history[position] !== page) {
            history = history.slice(0, position + 1).concat(page).slice(-40)
            position = history.length - 1
        }
    }
    function browse(step) {
        position += step
        page = history[position]
    }
    property bool collapsed: workbench.layoutValue("collapsed") !== 0
    property bool narrowExpanded: false
    readonly property bool narrow: width < 910
    readonly property bool mini: collapsed || (narrow && !narrowExpanded)
    onNarrowChanged: narrowExpanded = false
    function toggleRail() {
        const expand = mini
        narrowExpanded = narrow && expand
        collapsed = !expand
        persist()
    }
    readonly property var pages: [
        {"key": "actions", "label": "工具库", "icon": "library"},
        {"key": "devices", "label": "手机工具", "icon": "wrench"},
        {"key": "mirror", "label": "移动开发", "icon": "smartphone"},
        {"key": "hotspot", "label": "移动热点", "icon": "wifi"},
        {"key": "power", "label": "电源与锁屏", "icon": "power"},
        {"key": "automation", "label": "自动化", "icon": "clock"},
        {"key": "activity", "label": "运行动态", "icon": "activity"},
        {"key": "context", "label": "系统右键", "icon": "mouse-pointer-2"},
        {"key": "shortcuts", "label": "全局快捷键", "icon": "keyboard"},
        {"key": "mcp", "label": "MCP", "icon": "terminal"},
        {"key": "settings", "label": "设置", "icon": "settings"},
        {"key": "tray", "label": "托盘菜单", "icon": "pin"}
    ]
    component NavButton: Basic.ItemDelegate {
        id: nav
        required property string pageKey
        readonly property var modelData: window.pages.find(item => item.key === pageKey)
        objectName: "nav-" + pageKey
        Layout.fillWidth: true
        implicitHeight: window.height < 640 ? 31 : 37
        padding: 0
        leftPadding: window.mini ? 0 : 12
        rightPadding: window.mini ? 0 : 10
        text: modelData.label
        Accessible.name: modelData.label
        hoverEnabled: true
        activeFocusOnTab: true
        onClicked: { if (modelData.key === "actions") actionPage.resetFilter(); window.page = modelData.key }
        background: Rectangle {
            radius: 9
            color: window.page === nav.modelData.key ? Theme.accentWash : nav.hovered ? Theme.hover : "transparent"
            border.color: nav.visualFocus ? Theme.accent : "transparent"
            Behavior on color { ColorAnimation { duration: 110 } }
            Rectangle {
                visible: window.page === nav.pageKey
                x: 2; anchors.verticalCenter: parent.verticalCenter
                width: 3; height: 16; radius: 1.5; color: Theme.accent
            }
        }
        contentItem: Item {
            Icon {
                anchors.centerIn: parent
                visible: window.mini
                name: nav.modelData.icon
                tint: window.page === nav.modelData.key ? Theme.accent : Theme.muted
                size: 17
            }
            Row {
                visible: !window.mini
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 11
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    name: nav.modelData.icon
                    tint: window.page === nav.modelData.key ? Theme.accent : Theme.muted
                    size: 17
                }
                Text {
                    width: parent.width - 28
                    anchors.verticalCenter: parent.verticalCenter
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    font.weight: window.page === nav.pageKey ? Font.DemiBold : Font.Normal
                    text: nav.modelData.label
                    color: window.page === nav.pageKey ? Theme.accent : Theme.ink
                    font.pixelSize: 13
                }
            }
        }
        Basic.ToolTip.visible: hovered && window.mini
        Basic.ToolTip.delay: 500
        Basic.ToolTip.text: modelData.label
    }

    component NavSection: ColumnLayout {
        id: section
        required property string heading
        required property var entries
        readonly property bool compact: window.mini || window.height < 640
        Layout.fillWidth: true
        spacing: 2
        Text {
            visible: !section.compact
            text: section.heading; color: Theme.muted; font.pixelSize: 11
            font.weight: Font.DemiBold; leftPadding: 10; topPadding: 5; bottomPadding: 2
        }
        Rectangle {
            visible: section.compact && section.entries[0] !== "actions"
            Layout.fillWidth: true; Layout.margins: 3; height: 1; color: Theme.line
        }
        Repeater {
            model: section.entries
            delegate: NavButton {
                required property int index
                pageKey: section.entries[index]
            }
        }
    }

    signal quitRequested()

    Prompt {
        id: menuTrustPrompt
        title: "启用 Windows 11 右键菜单？"
        message: "继续后，Windows 会请求管理员授权，将 AddBean 自签名测试证书加入本机的“受信任的人”。这会影响所有用户对该证书签名的其他软件的信任。仅在信任 AddBean 的测试电脑上继续。授权并注册成功后，软件会自动重启资源管理器。取消后仍可通过“显示更多选项”使用经典菜单。"
        confirmText: "信任并启用"
        onAccepted: workbench.confirmMenuTrust()
    }
    Prompt {
        id: shellRunPrompt
        symbol: "terminal"
        title: "确认运行操作？"
        confirmText: "运行"
        onAccepted: workbench.confirmShellRun(true)
        onRejected: workbench.confirmShellRun(false)
    }
    Connections {
        target: workbench
        function onHotkeyRecordingChanged(active) { window.recording = active }
        function onMenuTrustRequested() { menuTrustPrompt.open() }
        function onShellRunRequested(name, directory) {
            shellRunPrompt.message = name + "\n\n所选路径：" + directory
            shellRunPrompt.open()
        }
    }

    function run(key) {
        const item = workbench.actionItems.find(a => a.key === key)
        if (item?.command === "ddtool:lock-now") lockPrompt.open()
        else workbench.runAction(key)
    }
    Prompt {
        id: lockPrompt
        symbol: "lock"
        title: "立即锁屏？"
        message: "当前会话将被锁定，解锁后可继续工作。"
        confirmText: "锁屏"
        onAccepted: workbench.runAction("preset-lock-now")
    }
    Connections {
        target: workbench
        function onToastRequested() {
            if (window.visible) { toast.open(); dismiss.restart() }
        }
    }
    Timer { id: dismiss; interval: workbench.latestError ? 6000 : 2600; onTriggered: toast.close() }
    Basic.Popup {
        id: toast
        x: (window.width - width) / 2
        y: window.height - height - 45
        padding: 12
        background: FloatingPanel { radius: 10; outline: workbench.latestError ? Theme.error : Theme.accent }
        contentItem: RowLayout {
            Icon { name: workbench.latestError ? "shield" : "check"; tint: workbench.latestError ? Theme.error : Theme.accent }
            Text { Layout.maximumWidth: 420; elide: Text.ElideRight; text: workbench.latest; textFormat: Text.PlainText; color: workbench.latestError ? Theme.error : Theme.ink }
            WorkButton { visible: workbench.latestError; text: "查看详情"; onClicked: { toast.close(); window.page = "activity" } }
        }
    }
    function persist() {
        if (visibility === Window.Windowed) {
            workbench.saveLayoutValue("width", width)
            workbench.saveLayoutValue("height", height)
        }
        workbench.saveLayoutValue("collapsed", collapsed ? 1 : 0)
    }
    function openPalette() {
        paletteSearch.reset()
        commandPalette.open()
    }
    function quickSearch() {
        if (launcher.visible) { launcher.hide(); return }
        launcherSearch.reset()
        launcher.show()
        launcher.raise()
        launcher.requestActivate()
        launcherSearch.focusInput()
    }
    onWidthChanged: if (visible && visibility === Window.Windowed) saveTimer.restart()
    onHeightChanged: if (visible && visibility === Window.Windowed) saveTimer.restart()
    onClosing: close => {
        workbench.setHotkeyRecording(false)
        workbench.endTest()
        persist()
        if (canHide) {
            close.accepted = false
            hide()
        } else {
            quitRequested()
        }
    }

    Binding { target: Theme; property: "dark"; value: workbench.theme === "dark" || (workbench.theme === "system" && Application.styleHints.colorScheme === Qt.Dark) }
    Binding { target: Theme; property: "accentName"; value: workbench.accent }
    Binding { target: Theme; property: "compact"; value: workbench.compact }
    Timer { id: saveTimer; interval: 350; onTriggered: window.persist() }
    Shortcut { enabled: !window.recording; sequence: "Ctrl+K"; onActivated: window.openPalette() }
    Shortcut { enabled: !window.recording; sequences: [StandardKey.Close]; onActivated: window.close() }
    Shortcut { enabled: !window.recording; sequences: [StandardKey.Quit]; onActivated: { window.persist(); window.quitRequested() } }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: window.frameInset
        spacing: 0
        Rectangle {
            Layout.fillWidth: true
            objectName: "workspaceHeader"
            id: header
            readonly property bool macControls: workbench.mac && window.visibility !== Window.FullScreen
            readonly property bool winControls: window.windowsFrame && window.visibility !== Window.FullScreen
            readonly property int captionHeight: Math.max(32, window.SafeArea.margins.top)
            Layout.preferredHeight: macControls ? captionHeight : 46
            Layout.minimumHeight: Layout.preferredHeight
            MouseArea {
                anchors.fill: parent
                onDoubleClicked: window.toggleMaximized()
                onPositionChanged: if (pressed) window.startSystemMove()
            }
            color: Theme.panel
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: header.macControls ? 84 : 12
                anchors.rightMargin: header.winControls ? captionButtons.width + 21 : 14
                anchors.bottomMargin: header.macControls ? 2 : 0
                spacing: 6
                WorkButton {
                    objectName: "headerBack"
                    iconName: "left"; quiet: true; implicitHeight: 26; implicitWidth: 26
                    Accessible.name: "后退"; enabled: window.position > 0
                    onClicked: window.browse(-1)
                }
                WorkButton {
                    iconName: "chevron-right"; quiet: true; implicitHeight: 26; implicitWidth: 26
                    Accessible.name: "前进"; enabled: window.position + 1 < window.history.length
                    onClicked: window.browse(1)
                }
                Text {
                    text: window.pages.find(p => p.key === window.page)?.label || "豆荚工具"
                    color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold
                    elide: Text.ElideRight
                    Layout.maximumWidth: Math.max(72, window.width * 0.22)
                }
                Item { Layout.fillWidth: true }
                Basic.Button {
                    id: paletteButton
                    objectName: "headerSearch"
                    Layout.preferredWidth: Math.min(280, Math.max(148, window.width * 0.24))
                    Layout.minimumWidth: 132
                    Layout.preferredHeight: header.macControls ? 24 : 30
                    verticalPadding: 0
                    horizontalPadding: 9
                    hoverEnabled: true
                    Accessible.name: "打开命令面板"
                    onClicked: window.openPalette()
                    background: Rectangle {
                        radius: header.macControls ? 6 : 9
                        color: paletteButton.hovered ? Theme.accentWash : Theme.inset
                        border.color: paletteButton.visualFocus ? Theme.accent : Theme.line
                    }
                    contentItem: RowLayout {
                        spacing: 7
                        Icon { name: "search"; tint: Theme.muted; size: 14 }
                        Text { Layout.fillWidth: true; text: window.width < 920 ? "搜索" : "搜索工具或页面"; color: Theme.muted; font.pixelSize: 12; elide: Text.ElideRight }
                        Text { visible: window.width >= 920; text: workbench.mac ? "⌘ K" : "Ctrl K"; color: Theme.muted; font.pixelSize: 11 }
                    }
                }
            }
            Row {
                id: captionButtons
                objectName: "captionButtons"
                visible: header.winControls
                anchors.right: parent.right
                anchors.rightMargin: 7
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3
                Repeater {
                    model: header.winControls ? ["minimize", "maximize", "close"] : []
                    Basic.Button {
                        id: caption
                        required property string modelData
                        readonly property bool closing: modelData === "close"
                        objectName: "caption-" + modelData
                        width: 38; height: 32; padding: 0
                        hoverEnabled: true
                        Accessible.name: closing ? "关闭" : modelData === "minimize" ? "最小化" : window.maximized ? "还原" : "最大化"
                        Basic.ToolTip.text: Accessible.name
                        Basic.ToolTip.delay: 500
                        Basic.ToolTip.visible: hovered && !down
                        background: Rectangle {
                            radius: 8
                            color: caption.down ? (caption.closing ? "#b52d37" : Theme.accentWash)
                                 : caption.hovered ? (caption.closing ? "#d93642" : Theme.hover) : "transparent"
                            border.color: caption.visualFocus ? Theme.accent : "transparent"
                            Behavior on color { ColorAnimation { duration: 90 } }
                        }
                        contentItem: Item {
                            Icon {
                                anchors.centerIn: parent
                                name: caption.closing ? "x" : caption.modelData === "minimize" ? "minus"
                                      : window.maximized ? "window-restore" : "window-maximize"
                                size: caption.closing ? 20 : 18
                                tint: caption.closing && (caption.hovered || caption.down) ? "white" : Theme.ink
                            }
                        }
                        onClicked: {
                            if (closing) window.close()
                            else if (modelData === "minimize") window.showMinimized()
                            else window.toggleMaximized()
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0
            Rectangle {
                id: sidebar
                objectName: "workspaceRail"
                property real railWidth: window.mini ? 60 : 176
                Behavior on railWidth { NumberAnimation { duration: 145; easing.type: Easing.OutCubic } }
                Layout.preferredWidth: railWidth
                Layout.minimumWidth: railWidth
                Layout.maximumWidth: railWidth
                clip: true
                Layout.fillHeight: true
                color: Theme.rail
                Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.line }
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 9
                    spacing: 4
                    WorkButton {
                        objectName: "toggleRail"
                        Layout.fillWidth: true
                        implicitHeight: window.height < 640 ? 28 : 33
                        iconName: window.mini ? "chevron-right" : "panel-left"
                        text: window.mini ? "" : "收起侧栏"
                        leftPadding: window.mini ? 0 : 12
                        rightPadding: window.mini ? 0 : 12
                        Accessible.name: window.mini ? "展开侧栏" : "收起侧栏"
                        Basic.ToolTip.text: Accessible.name
                        Basic.ToolTip.visible: hovered
                        onClicked: window.toggleRail()
                    }
                    NavSection { heading: "工作台"; entries: ["actions", "automation", "shortcuts"] }
                    NavSection { heading: "设备与网络"; entries: hotspot.supported ? ["mirror", "devices", "hotspot"] : ["mirror", "devices"] }
                    NavSection { heading: "系统与集成"; entries: ["power", "mcp", "context", "tray"] }
                    Item { Layout.fillHeight: true }
                    Basic.Button {
                        id: phoneLink
                        visible: !window.mini
                        Layout.fillWidth: true
                        implicitHeight: 38
                        horizontalPadding: 9
                        hoverEnabled: true
                        Accessible.name: workbench.phoneStatus
                        onClicked: window.page = "devices"
                        Basic.ToolTip.visible: hovered
                        Basic.ToolTip.text: workbench.phoneStatus
                        background: Rectangle { color: phoneLink.hovered ? Theme.hover : Theme.panel; radius: 9 }
                        contentItem: RowLayout {
                            Rectangle { width: 7; height: 7; radius: 4; color: workbench.connected ? Theme.accent : Theme.muted }
                            Text { Layout.fillWidth: true; text: workbench.connected ? workbench.phoneStatus : "Android 未就绪"; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.ink; font.pixelSize: 12 }
                        }
                    }
                    NavButton { pageKey: "settings" }
                }
            }
            StackLayout {
                Layout.minimumHeight: 0
                clip: true
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.margins: window.page === "mirror" ? 10 : 19
                currentIndex: Math.max(0, window.pages.findIndex(item => item.key === window.page))
                ActionsPage {
                    id: actionPage
                    objectName: "library"
                    onRunRequested: key => window.run(key)
                    onBindRequested: item => shortcuts.configure(item)
                }
                Basic.ScrollView {
                    contentWidth: availableWidth
                    clip: true
                    DevicesPage { onShowMirror: window.page = "mirror"; width: parent.width; onShowActivity: window.page = "activity" }
                }
                MirrorPage { }
                HotspotPage { }
                Basic.ScrollView {
                    contentWidth: availableWidth
                    clip: true
                    id: powerScroll
                    PowerPage { scroll: powerScroll; width: parent.width; onRequestLock: lockPrompt.open() }
                }
                SchedulesPage { }
                ActivityPage { }
                ContextPage { }
                ShortcutsPage { id: shortcuts }
                McpPage { }
                SettingsPage { onNavigate: key => window.page = key }
                TrayPage { }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 35
            color: Theme.panel
            Rectangle { width: parent.width; height: 1; color: Theme.line }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                spacing: 8
                Rectangle { width: 6; height: 6; radius: 3; color: workbench.latestError ? Theme.error : workbench.busy ? "#edbb75" : Theme.accent }
                Text {
                    Layout.fillWidth: true
                    text: workbench.latest
                    textFormat: Text.PlainText
                    color: workbench.latestError ? Theme.error : Theme.muted
                    elide: Text.ElideRight
                    font.pixelSize: 12
                }
                WorkButton { visible: workbench.canUndo; text: "撤销删除"; quiet: true; onClicked: workbench.undoDelete() }
                WorkButton { text: "运行动态"; iconName: "arrow-up-right"; quiet: true; implicitHeight: 28; onClicked: window.page = "activity" }
            }
        }
    }

    // Leave the interior to the controls and let the OS run the resize operation.
    Repeater {
        model: window.resizeFrame ? [Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge,
            Qt.TopEdge | Qt.LeftEdge, Qt.TopEdge | Qt.RightEdge,
            Qt.BottomEdge | Qt.LeftEdge, Qt.BottomEdge | Qt.RightEdge] : []
        MouseArea {
            required property int modelData
            readonly property bool side: !!(modelData & (Qt.LeftEdge | Qt.RightEdge))
            readonly property bool end: !!(modelData & (Qt.TopEdge | Qt.BottomEdge))
            readonly property bool diagonal: side && end
            z: 5
            width: diagonal ? 9 : side ? 5 : parent.width
            height: diagonal ? 9 : end ? 5 : parent.height
            x: modelData & Qt.RightEdge ? parent.width - width : 0
            y: modelData & Qt.BottomEdge ? parent.height - height : 0
            cursorShape: diagonal ? ((modelData === (Qt.TopEdge | Qt.LeftEdge) || modelData === (Qt.BottomEdge | Qt.RightEdge))
                                     ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor)
                                  : side ? Qt.SizeHorCursor : Qt.SizeVerCursor
            onPressed: window.startSystemResize(modelData)
        }
    }

    WorkDialog {
        id: commandPalette
        objectName: "commandPalette"
        anchors.centerIn: Basic.Overlay.overlay
        width: Math.min(530, window.width - 70)
        modal: true
        padding: 13
        onOpened: paletteSearch.focusInput()
        contentItem: SearchBox {
            id: paletteSearch
            onDismiss: commandPalette.close()
        }
    }
    Window {
        id: launcher
        title: "快速搜索"
        transientParent: null
        width: 580
        height: 398
        flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        color: "transparent"
        FloatingPanel { anchors.fill: parent; anchors.margins: 20; radius: 14 }
        onActiveChanged: if (!active && visible) hide()
        SearchBox {
            id: launcherSearch
            anchors.fill: parent
            anchors.margins: 36
            onDismiss: launcher.hide()
        }
    }
    component SearchBox: ColumnLayout {
        id: box
        signal dismiss()
        function reveal() {
            if (window.visibility === Window.Minimized) window.showNormal()
            else window.show()
            window.raise()
            window.requestActivate()
        }
        function reset() { commandSearch.text = ""; results.currentIndex = 0 }
        function focusInput() { commandSearch.forceActiveFocus() }
        spacing: 8
            Field {
                id: commandSearch
                Layout.fillWidth: true
                leftPadding: 36
                Icon { name: "search"; x: 12; anchors.verticalCenter: parent.verticalCenter; tint: Theme.muted }
                placeholderText: "搜索工具、操作或页面"
                Accessible.name: "命令面板搜索"
                onTextChanged: results.currentIndex = 0
                onAccepted: results.choose()
                Keys.onEscapePressed: box.dismiss()
                Keys.onTabPressed: {
                    const item = results.model[results.currentIndex]
                    if (item && !item.page) {
                        box.dismiss()
                        box.reveal()
                        window.page = "actions"
                        actionPage.edit(item.key)
                    }
                }
                Keys.onDownPressed: results.incrementCurrentIndex()
                Keys.onUpPressed: results.decrementCurrentIndex()
            }
            ListView {
                id: results
                Layout.fillWidth: true
                Layout.preferredHeight: 268
                clip: true
                model: {
                    const recent = workbench.recent.map(a => a.key)
                    const query = commandSearch.text.trim().toLowerCase()
                    const tools = workbench.actionItems.slice().sort((a,b) =>
                        (recent.includes(a.key) ? recent.indexOf(a.key) : 100) - (recent.includes(b.key) ? recent.indexOf(b.key) : 100))
                    return tools.concat(window.pages.filter(p => p.key !== "hotspot" || hotspot.supported).map(p => ({name:p.label,group:"前往页面",key:p.key,page:true})))
                         .filter(item => {
                            if (!query) return true
                            const terms = workbench.searchTerms(item.name, item.group)
                            let cursor = 0
                            for (const letter of query) {
                                cursor = terms.indexOf(letter, cursor)
                                if (cursor < 0) return false
                                cursor++
                            }
                            return true
                        })
                }
                function choose() {
                    const item = model[currentIndex]
                    if (!item) return
                    box.dismiss()
                    if (item.page || !item.direct || item.command === "ddtool:keep-awake")
                        box.reveal()
                    if (item.page) window.page = item.key
                    else actionPage.requestRun(item)
                }
                delegate: Basic.ItemDelegate {
                    id: result
                    required property int index
                    required property var modelData
                    width: results.width
                    height: 42
                    text: modelData.name
                    onClicked: { results.currentIndex = index; results.choose() }
                    contentItem: RowLayout {
                        spacing: 10
                        LetterMark {
                            visible: !result.modelData.page
                            size: 28
                            name: result.modelData.name
                            toneKey: result.modelData.key
                        }
                        Icon {
                            visible: !!result.modelData.page
                            name: window.pages.find(page => page.key === result.modelData.key)?.icon || "arrow-right"
                            size: 16
                            tint: Theme.muted
                        }
                        Text { Layout.fillWidth: true; text: result.modelData.name; textFormat: Text.PlainText; color: Theme.ink; elide: Text.ElideRight }
                        Text {
                            text: result.modelData.page ? "前往" : result.modelData.direct ? "直接执行" : "需确认"
                            color: result.modelData.direct ? Theme.accent : Theme.muted
                            font.pixelSize: 11
                            visible: results.currentIndex === result.index
                        }
                        Text { Layout.maximumWidth: 140; elide: Text.ElideRight; text: result.modelData.group; textFormat: Text.PlainText; color: Theme.muted; font.pixelSize: 12 }
                    }
                    background: Rectangle { color: results.currentIndex === result.index ? Theme.accentWash : result.hovered ? Theme.hover : "transparent"; radius: 5 }
                }
                Text { anchors.centerIn: parent; visible: results.count === 0; text: "没有匹配结果"; color: Theme.muted }
            }
        Text { text: "↑↓ 选择    ↵ 运行    Tab 编辑    Esc 关闭"; color: Theme.muted; font.pixelSize: 12 }
    }
}
