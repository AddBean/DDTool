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
    spacing: 10
    onSectionChanged: {
        search.clear()
        if (section) mobile.load(section)
        else {
            upload.close()
            save.close()
            confirm.close()
        }
    }
    FileDialog {
        id: upload
        nameFilters: panel.apps ? ["Android 安装包 (*.apk)"] : ["所有文件 (*)"]
        title: panel.apps ? "选择安装包" : "选择要发送的文件"
        onAccepted: {
            confirm.packageName = ""
            confirm.title = panel.apps ? "安装应用？" : "发送文件？"
            confirm.confirmText = panel.apps ? "安装" : "发送"
            confirm.message = workbench.pathOf(selectedFile) + "\n目标设备 " + mirrorView.device +
                (panel.files ? "\n" + mobile.folder + "，同名文件将被覆盖。" : "\n已安装的同名应用可能会更新。")
            confirm.open()
        }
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
        danger: packageName !== ""
        onAccepted: {
            if (packageName) mobile.application(packageName, true)
            else mobile.upload(upload.selectedFile)
        }
    }
    RowLayout {
        enabled: !workbench.busy
        WorkButton {
            visible: panel.files
            enabled: mobile.folder !== "/sdcard"
            iconName: "left"; text: "上级"
            onClicked: { search.clear(); mobile.enter("..") }
        }
        Field {
            id: search
            visible: !panel.info
            placeholderText: panel.apps ? "搜索第三方应用包名" : "搜索当前目录"
            Layout.fillWidth: true
        }
        Text {
            visible: panel.info; Layout.fillWidth: true
            text: "当前设备"; color: Theme.ink; font.pixelSize: 16; font.weight: Font.DemiBold
        }
        WorkButton { iconName: "refresh"; text: "刷新"; onClicked: mobile.load(panel.section) }
        WorkButton {
            visible: !panel.info; primary: true; iconName: "plus"
            text: panel.apps ? "安装 APK" : "上传文件"
            onClicked: upload.open()
        }
    }
    Text {
        visible: panel.files
        text: mobile.folder; textFormat: Text.PlainText
        Layout.fillWidth: true; elide: Text.ElideMiddle; color: Theme.muted
    }
    Rectangle {
        Layout.fillWidth: true; Layout.fillHeight: true
        color: Theme.panel; border.color: Theme.line; radius: 10
        ListView {
            id: list
            anchors.fill: parent; anchors.margins: 7
            clip: true
            Basic.ScrollBar.vertical: Basic.ScrollBar {}
            model: mobile.rows.filter(row => row.label.toLowerCase().includes(search.text.trim().toLowerCase()))
            onModelChanged: positionViewAtBeginning()
            delegate: Rectangle {
                id: entry
                required property var modelData
                required property int index
                width: list.width; height: 49; radius: 6
                color: index % 2 ? Theme.inset : "transparent"
                RowLayout {
                    anchors.fill: parent; anchors.margins: 7; spacing: 10
                    enabled: !workbench.busy
                    Icon {
                        visible: !panel.info
                        name: panel.apps ? "library" : entry.modelData.directory ? "folder" : "file"
                        tint: Theme.accent; size: 18
                    }
                    Text {
                        Layout.fillWidth: !panel.info; Layout.preferredWidth: panel.info ? 110 : 1
                        text: entry.modelData.label; textFormat: Text.PlainText; elide: Text.ElideMiddle
                        color: panel.info ? Theme.muted : Theme.ink; font.pixelSize: 13
                    }
                    Text {
                        visible: panel.info; Layout.fillWidth: true
                        text: entry.modelData.value || ""; textFormat: Text.PlainText
                        elide: Text.ElideRight; color: Theme.ink; font.pixelSize: 14
                    }
                    WorkButton {
                        visible: !panel.info
                        text: panel.apps ? "启动" : entry.modelData.directory ? "打开" : "下载"
                        onClicked: {
                            const name = entry.modelData.label
                            if (panel.apps) mobile.application(name, false)
                            else if (entry.modelData.directory) { search.clear(); mobile.enter(name) }
                            else {
                                save.filename = name
                                save.selectedFile = save.currentFolder + "/" + encodeURIComponent(name)
                                save.open()
                            }
                        }
                    }
                    WorkButton {
                        visible: panel.apps; text: "卸载"; danger: true; quiet: true
                        onClicked: {
                            confirm.packageName = entry.modelData.label
                            confirm.title = "卸载应用？"
                            confirm.confirmText = "卸载"
                            confirm.message = "从 " + mirrorView.device + " 的主用户卸载 " + confirm.packageName + "，应用数据也会删除。"
                            confirm.open()
                        }
                    }
                }
            }
        }
        Text {
            anchors.centerIn: parent; color: Theme.muted
            visible: !list.count
            text: workbench.busy ? "正在读取…" : search.text ? "没有匹配项" : panel.apps ? "未找到第三方应用" : "暂无内容"
        }
    }
    Text {
        Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
        color: Theme.muted; font.pixelSize: 12
        text: mobile.note || (panel.info ? "点击刷新获取最新设备信息" : "共 " + list.count + " 项")
    }
}
