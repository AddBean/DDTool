import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts
import QtQuick.Window

Basic.ApplicationWindow {
    id: window
    objectName: "ddtoolWorkbench"
    title: "豆荚工具"
    readonly property bool windowsFrame: Qt.platform.os === "windows"
    // Keep the native caption buttons without painting a second icon and title.
    flags: Qt.Window
           | (windowsFrame || Qt.platform.os === "osx" ? Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint : 0)
           | (windowsFrame ? Qt.CustomizeWindowHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint : 0)
    topPadding: 0
    minimumWidth: 800
    minimumHeight: 535
    width: Math.min(Math.max(minimumWidth, workbench.layoutValue("width")), Math.max(minimumWidth, Screen.desktopAvailableWidth))
    height: Math.min(Math.max(minimumHeight, workbench.layoutValue("height")), Math.max(minimumHeight, Screen.desktopAvailableHeight))
    color: Theme.canvas
    background: Rectangle { color: Theme.canvas; border.color: Theme.dark ? "#49515e" : "#cdd5df" }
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
        id: shellRunPrompt
        title: "在此文件夹运行操作？"
        confirmText: "运行"
        onAccepted: workbench.confirmShellRun(true)
        onRejected: workbench.confirmShellRun(false)
    }
    Connections {
        target: workbench
        function onHotkeyRecordingChanged(active) { window.recording = active }
        function onShellRunRequested(name, directory) {
            shellRunPrompt.message = name + "\n\n工作目录：" + directory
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
        title: "立即锁屏？"
        message: "当前会话将被锁定，解锁后可继续工作。"
        confirmText: "锁屏"
        onAccepted: workbench.runAction("preset-lock-now")
    }
    Connections {
        target: workbench
        function onLatestChanged() {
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
        anchors.margins: 1
        spacing: 0
        Rectangle {
            Layout.fillWidth: true
            objectName: "workspaceHeader"
            id: header
            readonly property bool macControls: workbench.mac && window.visibility !== Window.FullScreen
            readonly property bool winControls: window.windowsFrame && window.visibility !== Window.FullScreen
            readonly property int captionHeight: Math.max(32, window.SafeArea.margins.top)
            Layout.preferredHeight: macControls || winControls ? captionHeight : 40
            MouseArea {
                anchors.fill: parent
                onDoubleClicked: {
                    if (window.visibility === Window.Maximized) window.showNormal()
                    else if (window.visibility !== Window.FullScreen) window.showMaximized()
                }
                onPositionChanged: if (pressed) window.startSystemMove()
            }
            color: Theme.panel
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: header.macControls ? 84 : 12
                // Qt Windows reserves 1.5 caption heights for each of the three buttons.
                anchors.rightMargin: header.winControls ? Math.ceil(header.captionHeight * 4.5) + 18 : 14
                anchors.bottomMargin: 2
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
                    Layout.preferredHeight: 24
                    verticalPadding: 0
                    horizontalPadding: 9
                    hoverEnabled: true
                    Accessible.name: "打开命令面板"
                    onClicked: window.openPalette()
                    background: Rectangle {
                        radius: 6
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
                    PowerPage { width: parent.width; onRequestLock: lockPrompt.open() }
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

    Basic.Dialog {
        id: commandPalette
        objectName: "commandPalette"
        anchors.centerIn: Basic.Overlay.overlay
        width: Math.min(530, window.width - 70)
        modal: true
        padding: 13
        onOpened: paletteSearch.focusInput()
        background: FloatingPanel { radius: 10 }
        Basic.Overlay.modal: Rectangle { color: "#83090d0e" }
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
                placeholderText: "输入名称搜索，回车执行，Esc 关闭"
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
                Layout.preferredHeight: 245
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
                    height: 36
                    text: modelData.name
                    onClicked: { results.currentIndex = index; results.choose() }
                    contentItem: RowLayout {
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
