import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic as Basic

ColumnLayout {
    id: panel
    property string section: ""
    readonly property bool files: section === "files"
    readonly property bool apps: section === "apps"
    readonly property bool info: section === "info"
    property bool grid: true
    property bool systemApps: false
    property var selected: null
    property var marked: []
    property string kind: "全部"
    property string sortBy: "名称"
    property bool hiddenFiles: false
    readonly property var current: selected || ({})
    readonly property var names: marked.length ? marked : selected ? [selected.label] : []
    function selectFile(row, multi) {
        if (multi && selected && !marked.length && selected.label !== row.label) marked = [selected.label]
        selected = row
        if (!multi) marked = []
        else {
            marked = marked.includes(row.label) ? marked.filter(x => x !== row.label) : marked.concat([row.label])
            if (!marked.includes(row.label)) selected = matches.find(x => marked.includes(x.label)) || null
        }
    }
    function requestName(op) {
        naming.op = op
        input.text = op === "rename" ? selected.label : ""
        naming.open()
        input.forceActiveFocus()
        input.selectAll()
    }
    function process(key) {
        tools.close()
        if (key === "apk" || key === "trash") {
            approval.op = key
            approval.items = key === "apk" ? [selected.label] : names.slice()
            approval.open()
        } else mobile.processFiles(panel.names, key)
    }
    Prompt {
        id: approval
        property string op
        property var items: []
        title: op === "apk" ? "安装到当前设备？" : "移入手机回收站？"
        danger: true
        message: mirrorView.device + " · " + items.length + " 项\n" + items.slice(0,4).join("\n") +
            (op === "apk" ? "\n仅安装可信应用，已有版本可能被更新。" : "\n可在 .DDToolTrash 中剪切还原。")
        onAccepted: {
            if (op === "apk") mobile.processFiles(items, op)
            else mobile.manage(op, items, "")
        }
    }
    Basic.Dialog {
        id: naming
        property string op
        parent: Basic.Overlay.overlay; anchors.centerIn: parent
        width: Math.min(390, parent.width - 40); modal: true; padding: 16
        background: FloatingPanel {}
        contentItem: ColumnLayout {
            Text { text: naming.op === "rename" ? "重命名" : naming.op === "mkdir" ? "新建文件夹" : "新建空文件"; color: Theme.ink }
            Field { id: input; Layout.fillWidth: true; placeholderText: "输入名称"; onAccepted: if (text.trim()) naming.accept() }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WorkButton { text: "取消"; onClicked: naming.reject() }
                WorkButton { text: "确定"; primary: true; enabled: !!input.text.trim(); onClicked: naming.accept() }
            }
        }
        onAccepted: mobile.manage(op, op === "rename" ? [panel.current.label] : [], input.text)
    }
    Basic.Popup {
        id: tools
        objectName: "phoneFileTools"
        parent: Basic.Overlay.overlay; anchors.centerIn: parent
        width: Math.min(570, parent.width - 40); height: Math.min(500, parent.height - 60)
        modal: true; focus: true; padding: 16
        background: FloatingPanel {}
        contentItem: ColumnLayout {
            RowLayout {
                Text { text: panel.current.label || ""; textFormat: Text.PlainText; color: Theme.ink; font.pixelSize: 16; elide: Text.ElideMiddle; Layout.fillWidth: true }
                WorkButton { text: "关闭"; quiet: true; onClicked: tools.close() }
            }
            Basic.ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; contentWidth: availableWidth
                Column {
                    width: parent.width; spacing: 10
                    Text { text: (panel.current.kind || "") + "   " + panel.sizeText(panel.current.bytes) + "   " + (panel.current.date || ""); color: Theme.muted }
                    Flow {
                        width: parent.width; spacing: 6
                        WorkButton { text: "打开"; primary: true; onClicked: { tools.close(); panel.openFile(panel.current) } }
                        WorkButton { visible: !!panel.current.external; text: "电脑默认应用"; onClicked: { tools.close(); mobile.inspectFile(panel.current.label,"external") } }
                        WorkButton { visible: !panel.current.directory; text: "按文本查看"; onClicked: { tools.close(); mobile.inspectFile(panel.current.label,"text") } }
                        WorkButton { visible: !panel.current.directory; text: "十六进制"; onClicked: { tools.close(); mobile.inspectFile(panel.current.label,"hex") } }
                        WorkButton { visible: !panel.current.directory; text: "另存为"; onClicked: { tools.close(); panel.saveFile(panel.current) } }
                        WorkButton { text: "重命名"; onClicked: { tools.close(); panel.requestName("rename") } }
                        WorkButton { text: "复制路径"; onClicked: { workbench.copy(mobile.folder+"/"+panel.current.label); tools.close() } }
                        WorkButton { text: "复制名称"; onClicked: { workbench.copy(panel.current.label); tools.close() } }
                    }
                    Text { text: "已选 " + panel.names.length + " 项 · Ctrl / ⌘ 点击可多选"; color: Theme.muted }
                    Flow {
                        width: parent.width; spacing: 6
                        WorkButton { text: "复制"; onClicked: { tools.close(); mobile.manage("copy",panel.names,"") } }
                        WorkButton { text: "剪切"; onClicked: { tools.close(); mobile.manage("cut",panel.names,"") } }
                        WorkButton { text: "移入回收站"; danger: true; onClicked: panel.process("trash") }
                    }
                    Text { visible: !panel.current.directory; text: "处理 " + panel.names.length + " 项 · 结果另存到手机原目录"; color: Theme.muted }
                    Flow {
                        width: parent.width; spacing: 6
                        Repeater {
                            model: panel.current.label ? mobile.toolsFor(panel.names) : []
                            WorkButton {
                                required property var modelData
                                objectName: "phoneTool-" + modelData.key
                                text: modelData.label
                                onClicked: panel.process(modelData.key)
                            }
                        }
                    }
                }
            }
        }
    }
    readonly property var matches: mobile.rows.filter(row => {
        const query = search.text.trim().toLowerCase()
        if (files && ((!hiddenFiles && row.label.startsWith(".")) || (kind !== "全部" && row.kind !== kind))) return false
        return (!apps || !running.checked || row.running) &&
            [row.label, row.title, row.value].join(" ").toLowerCase().includes(query)
    }).sort((a,b) => {
        if (!files || sortBy === "名称") return 0
        if (a.directory !== b.directory) return a.directory ? -1 : 1
        if (sortBy === "最大") return (b.bytes || 0) - (a.bytes || 0)
        if (sortBy === "最新") return (b.date || "").localeCompare(a.date || "")
        return (a.kind || "").localeCompare(b.kind || "")
    })
    spacing: 8
    onSectionChanged: {
        selected = null
        search.clear()
        upload.close()
        save.close()
        confirm.close()
        preview.close()
        if (section) mobile.load(section)
    }
    onMatchesChanged: {
        selected = null; marked = []
        tools.close(); naming.close(); approval.close()
    }
    onVisibleChanged: if (!visible) { preview.close(); confirm.close() }
    function receive(urls) {
        if (!urls.length || workbench.busy) return
        confirm.packageName = ""
        confirm.urls = Array.from(urls)
        confirm.title = apps ? "安装应用？" : "导入到当前文件夹？"
        confirm.confirmText = apps ? "安装" : "导入"
        confirm.message = (urls.length === 1 ? workbench.pathOf(urls[0]) : urls.length + " 个项目") +
            "\n目标设备 " + mirrorView.device + (files ? "\n" + mobile.folder + "，同名文件将被覆盖。" : "\n已安装的同名应用可能会更新。")
        confirm.open()
    }
    function openFile(row) {
        if (row.directory) search.clear()
        mobile.prepare(row.label, false)
    }
    function saveFile(row) {
        save.filename = row.label
        save.selectedFile = save.currentFolder + "/" + encodeURIComponent(row.label)
        save.open()
    }
    function sizeText(bytes) {
        if (bytes === undefined) return ""
        return bytes < 1024 ? bytes + " B" : bytes < 1048576 ? (bytes/1024).toFixed(1) + " KB" :
            bytes < 1073741824 ? (bytes/1048576).toFixed(1) + " MB" : (bytes/1073741824).toFixed(1) + " GB"
    }
    FileDialog {
        id: upload
        fileMode: FileDialog.OpenFiles
        nameFilters: panel.apps ? ["Android 安装包 (*.apk)"] : ["所有文件 (*)"]
        onAccepted: panel.receive(selectedFiles)
    }
    FileDialog {
        id: save
        property string filename
        fileMode: FileDialog.SaveFile
        title: "另存为"
        onAccepted: mobile.download(filename, selectedFile)
    }
    Prompt {
        id: confirm
        property string packageName
        property var urls: []
        danger: packageName !== ""
        onAccepted: {
            if (packageName) mobile.application(packageName, true)
            else mobile.uploadMany(urls)
        }
    }
    Connections {
        target: mobile
        function onPreviewReady(name, text, url) {
            if (!panel.visible) return
            preview.title = name
            body.text = text
            photo.source = url
            preview.open()
        }
    }
    Basic.Popup {
        id: preview
        property string title
        closePolicy: Basic.Popup.CloseOnEscape | Basic.Popup.CloseOnPressOutside
        parent: Basic.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(760, parent.width - 60)
        height: Math.min(590, parent.height - 70)
        modal: true; focus: true; padding: 16
        background: FloatingPanel { radius: 12 }
        onOpened: forceActiveFocus()
        onClosed: { photo.source = ""; body.text = "" }
        contentItem: ColumnLayout {
            RowLayout {
                Text { Layout.fillWidth: true; text: preview.title; textFormat: Text.PlainText; elide: Text.ElideMiddle; color: Theme.ink; font.pixelSize: 15 }
                WorkButton { visible: panel.files && panel.current.label === preview.title && !!panel.current.external; text: "默认应用"; onClicked: { preview.close(); mobile.inspectFile(panel.current.label, "external") } }
                WorkButton { visible: panel.files && panel.current.label === preview.title; text: "另存为"; onClicked: { preview.close(); panel.saveFile(panel.current) } }
                WorkButton { iconName: "x"; quiet: true; Accessible.name: "关闭预览"; onClicked: preview.close() }
            }
            Image {
                id: photo
                visible: source.toString() !== ""
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0; Layout.minimumWidth: 0
                fillMode: Image.PreserveAspectFit; asynchronous: true; sourceSize.width: 1600
                Text { visible: photo.status === Image.Error; anchors.centerIn: parent; color: Theme.muted; text: "图片读取失败" }
            }
            Basic.ScrollView {
                visible: !photo.visible
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                Basic.TextArea {
                    id: body; readOnly: true; selectByMouse: true; color: Theme.ink
                    wrapMode: TextEdit.WrapAnywhere; textFormat: TextEdit.PlainText; font.family: Theme.mono
                }
            }
        }
    }
    RowLayout {
        enabled: !workbench.busy
        WorkButton {
            visible: panel.files; enabled: mobile.folder !== "/sdcard"
            iconName: "left"; Accessible.name: "上级目录"
            onClicked: { search.clear(); mobile.enter("..") }
        }
        WorkButton {
            visible: panel.apps
            text: panel.systemApps ? "系统应用" : "用户应用"
            onClicked: { panel.systemApps = !panel.systemApps; mobile.showSystem(panel.systemApps) }
        }
        Toggle { id: running; visible: panel.apps; text: "运行中" }
        Field {
            id: search
            placeholderText: panel.apps ? "搜索名称或包名" : panel.files ? "搜索当前目录" : "搜索设备信息"
            Layout.fillWidth: true; Layout.minimumWidth: 64
        }
        WorkButton {
            visible: panel.files; iconName: panel.grid ? "rows" : "library"
            text: panel.grid ? "列表" : "宫格"
            onClicked: panel.grid = !panel.grid
        }
        WorkButton { iconName: "refresh"; Accessible.name: "刷新"; onClicked: mobile.load(panel.section) }
        WorkButton {
            visible: !panel.info; primary: true; iconName: "plus"
            text: panel.apps ? "安装 APK" : "导入"
            onClicked: upload.open()
        }
    }
    RowLayout {
        visible: panel.files
        Basic.ScrollView {
            Layout.fillWidth: true; Layout.preferredHeight: 36; clip: true
            Basic.ScrollBar.horizontal.policy: Basic.ScrollBar.AlwaysOff
            contentWidth: crumbs.width
            onContentWidthChanged: contentItem.contentX = Math.max(0, contentWidth - availableWidth)
            Row {
                id: crumbs
                Repeater {
                    model: mobile.folder.split("/").slice(1)
                    WorkButton {
                        required property string modelData
                        required property int index
                        text: index ? "›  " + modelData : "内部存储"
                        quiet: true; enabled: !workbench.busy
                        onClicked: { search.clear(); mobile.ancestor(index+1) }
                    }
                }
            }
        }
        WorkButton {
            visible: panel.selected !== null && !panel.selected.directory
            iconName: "download"; text: "另存为"
            onClicked: panel.saveFile(panel.selected)
        }
    }
    RowLayout {
        visible: panel.files
        enabled: !workbench.busy
        WorkButton {
            text: "常用"
            onClicked: locations.popup()
            Basic.Menu {
                id: locations
                Repeater {
                    model: ["Download","DCIM","Pictures","Movies","Music","Documents",".DDToolTrash"]
                    Basic.MenuItem {
                        required property string modelData
                        text: modelData === ".DDToolTrash" ? "回收站" : modelData
                        onTriggered: { search.clear(); panel.kind = "全部"; mobile.jump(modelData) }
                    }
                }
            }
        }
        WorkButton {
            text: panel.kind
            onClicked: types.popup()
            Basic.Menu {
                id: types
                Repeater {
                    model: ["全部","文件夹","图片","视频","音频","文档","文本","安装包","压缩包","数据","其他"]
                    Basic.MenuItem { required property string modelData; text: modelData; onTriggered: panel.kind = modelData }
                }
            }
        }
        WorkButton {
            text: panel.sortBy
            onClicked: sorting.popup()
            Basic.Menu {
                id: sorting
                Repeater {
                    model: ["名称","最新","最大","类型"]
                    Basic.MenuItem { required property string modelData; text: modelData; onTriggered: panel.sortBy = modelData }
                }
                Basic.MenuItem { text: panel.hiddenFiles ? "隐藏点文件" : "显示隐藏文件"; onTriggered: panel.hiddenFiles = !panel.hiddenFiles }
            }
        }
        WorkButton {
            text: "新建"
            onClicked: createMenu.popup()
            Basic.Menu {
                id: createMenu
                Basic.MenuItem { text: "文件夹"; onTriggered: panel.requestName("mkdir") }
                Basic.MenuItem { text: "空文件"; onTriggered: panel.requestName("new") }
            }
        }
        WorkButton { visible: mobile.stagedCount > 0; text: "粘贴 " + mobile.stagedCount; onClicked: mobile.manage("paste",[],"") }
        WorkButton { visible: mobile.stagedCount > 0; text: "×"; Accessible.name: "取消粘贴"; onClicked: mobile.manage("cancel",[],"") }
        Item { Layout.fillWidth: true }
        WorkButton { text: panel.marked.length ? "取消 " + panel.marked.length : "全选"; enabled: panel.matches.length > 0
            onClicked: { panel.selected = panel.matches[0]; panel.marked = panel.marked.length ? [] : panel.matches.map(x=>x.label) } }
        WorkButton { text: "操作"; enabled: !!panel.selected; primary: true; onClicked: tools.open() }
    }
    Rectangle {
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
        color: Theme.panel; border.color: Theme.line; radius: 12
        GridView {
            id: filesView
            objectName: "deviceFiles"
            visible: panel.files
            anchors.fill: parent; anchors.margins: 9
            clip: true; boundsBehavior: Flickable.StopAtBounds
            cellWidth: panel.grid ? Math.floor(width / Math.max(1, Math.floor(width / 122))) : width
            cellHeight: panel.grid ? 112 : 46
            model: visible ? panel.matches : []
            onModelChanged: positionViewAtBeginning()
            Basic.ScrollBar.vertical: Basic.ScrollBar {}
            Keys.onSpacePressed: if (panel.selected) panel.openFile(panel.selected)
            Keys.onReturnPressed: if (panel.selected) panel.openFile(panel.selected)
            delegate: Rectangle {
                id: file
                required property var modelData
                required property int index
                objectName: "deviceFile:" + modelData.label
                width: filesView.cellWidth - 4; height: filesView.cellHeight - 4; radius: 9
                readonly property bool folder: !!modelData.directory
                readonly property string ext: modelData.label.split(".").pop().toLowerCase()
                readonly property color tint: folder ? "#499ee7" : ["jpg","png","jpeg","gif","webp"].includes(ext) ?
                    "#a178db" : ext === "apk" ? "#36a47b" : ["mp4","mp3","mov"].includes(ext) ? "#dc8654" : "#8398af"
                color: (panel.marked.length ? panel.marked.includes(modelData.label) : panel.selected?.label === modelData.label) ? Theme.accentWash : pointer.containsMouse ? Theme.hover : "transparent"
                Icon {
                    id: symbol
                    name: file.folder ? "folder" : file.ext === "apk" ? "library" : "file"
                    tint: file.tint; size: panel.grid ? 42 : 22
                    x: panel.grid ? (parent.width-width)/2 : 10; y: panel.grid ? 12 : 10
                }
                Text {
                    x: panel.grid ? 6 : 44; y: panel.grid ? 61 : 12
                    width: Math.max(8, parent.width - (panel.grid ? 12 : 290))
                    horizontalAlignment: panel.grid ? Text.AlignHCenter : Text.AlignLeft
                    text: file.modelData.label; textFormat: Text.PlainText; color: Theme.ink
                    font.pixelSize: 13; elide: Text.ElideMiddle
                }
                Text {
                    x: panel.grid ? 5 : parent.width - 235; y: panel.grid ? 82 : 13
                    width: panel.grid ? parent.width - 10 : 220
                    horizontalAlignment: panel.grid ? Text.AlignHCenter : Text.AlignRight
                    text: (file.folder ? "文件夹" : panel.sizeText(file.modelData.bytes)) +
                        (!panel.grid && file.modelData.date ? "      " + file.modelData.date : "")
                    color: Theme.muted; font.pixelSize: 11
                }
                MouseArea {
                    id: pointer
                    anchors.fill: parent; hoverEnabled: true; preventStealing: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    property point origin
                    property bool dragging
                    onPressed: m => {
                        origin = Qt.point(m.x,m.y); dragging = false
                        filesView.forceActiveFocus(); filesView.currentIndex = file.index
                        if (m.button === Qt.RightButton && panel.marked.includes(file.modelData.label)) panel.selected = file.modelData
                        else panel.selectFile(file.modelData, !!(m.modifiers & (Qt.ControlModifier | Qt.MetaModifier)))
                    }
                    onClicked: m => { if (m.button === Qt.RightButton && !workbench.busy) tools.open() }
                    onDoubleClicked: m => { if (m.button === Qt.LeftButton) panel.openFile(file.modelData) }
                    onPositionChanged: m => {
                        if ((pressedButtons & Qt.LeftButton) && !dragging && Math.hypot(m.x-origin.x,m.y-origin.y) > 10) {
                            dragging = true
                            mobile.prepare(file.modelData.label, true)
                        }
                    }
                    Basic.ToolTip.visible: containsMouse && !pressed
                    Basic.ToolTip.delay: 650
                    Basic.ToolTip.text: file.modelData.label
                }
            }
        }
        ListView {
            id: list
            visible: !panel.files
            anchors.fill: parent; anchors.margins: 8
            clip: true; spacing: 3
            Basic.ScrollBar.vertical: Basic.ScrollBar {}
            model: visible ? panel.matches : []
            onModelChanged: positionViewAtBeginning()
            delegate: Rectangle {
                id: entry
                required property var modelData
                required property int index
                width: list.width; height: panel.apps ? 64 : 40; radius: 7
                color: index % 2 ? Theme.inset : "transparent"
                RowLayout {
                    anchors.fill: parent; anchors.margins: 6; spacing: 6
                    enabled: !workbench.busy
                    Icon { visible: panel.apps; name: "library"; tint: entry.modelData.running ? Theme.accent : "#6999d4"; size: 22 }
                    ColumnLayout {
                        Layout.fillWidth: panel.apps; Layout.preferredWidth: panel.info ? 112 : 1; spacing: 4
                        Text {
                            Layout.fillWidth: true; text: entry.modelData.title || entry.modelData.label
                            textFormat: Text.PlainText; elide: Text.ElideMiddle
                            color: panel.info ? Theme.muted : Theme.ink; font.pixelSize: 13
                        }
                        Text {
                            visible: panel.apps; Layout.fillWidth: true
                            text: (entry.modelData.running ? "运行中 · " : "") + entry.modelData.label +
                                (entry.modelData.versionCode ? "  ·  " + entry.modelData.versionCode : "")
                            textFormat: Text.PlainText; elide: Text.ElideMiddle; color: Theme.muted; font.pixelSize: 11
                        }
                    }
                    Basic.TextField {
                        visible: panel.info; Layout.fillWidth: true; readOnly: true; selectByMouse: true
                        text: entry.modelData.value || ""; color: Theme.ink; background: null
                    }
                    WorkButton { visible: panel.apps; text: "详情"; quiet: true; onClicked: mobile.appTool(entry.modelData.label,"details") }
                    WorkButton { visible: panel.apps; text: "启动"; onClicked: mobile.application(entry.modelData.label, false) }
                    WorkButton {
                        visible: panel.apps; iconName: "more"; quiet: true; Accessible.name: "更多应用操作"
                        onClicked: appMenu.popup()
                        Basic.Menu {
                            id: appMenu
                            Basic.MenuItem { text: "手机应用设置"; onTriggered: mobile.appTool(entry.modelData.label,"settings") }
                            Basic.MenuItem { text: "停止运行"; enabled: !entry.modelData.system; onTriggered: mobile.appTool(entry.modelData.label,"stop") }
                            Basic.MenuItem {
                                text: "卸载"; enabled: !entry.modelData.system
                                onTriggered: {
                                    confirm.packageName = entry.modelData.label
                                    confirm.title = "卸载应用？"; confirm.confirmText = "卸载"
                                    confirm.message = "从 " + mirrorView.device + " 的主用户卸载 " + confirm.packageName + "，应用数据也会删除。"
                                    confirm.open()
                                }
                            }
                        }
                    }
                }
            }
        }
        Text {
            anchors.centerIn: parent; color: Theme.muted
            visible: !panel.matches.length
            text: workbench.busy ? "正在读取…" : search.text ? "没有匹配项" : "暂无内容"
        }
        DropArea {
            anchors.fill: parent
            enabled: !panel.info && !workbench.busy
            onDropped: drop => { if (drop.hasUrls) panel.receive(drop.urls) }
            Rectangle {
                anchors.fill: parent; visible: parent.containsDrag; radius: 12
                color: Theme.accentWash; border.color: Theme.accent
                Text { anchors.centerIn: parent; color: Theme.ink; text: panel.apps ? "松开安装 APK" : "松开导入当前目录" }
            }
        }
    }
    Text {
        Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
        color: Theme.muted; font.pixelSize: 12
        text: mobile.note || ("共 " + panel.matches.length + " 项" + (panel.files ? "   ·   双击打开 · 右键处理 · Ctrl / ⌘ 多选" : ""))
    }
}
