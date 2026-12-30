import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Dialogs
import QtQuick.Layouts

Item {
    signal navigate(string key)

    component SettingChoice: Basic.Button {
        id: choice
        required property bool selected
        property color swatch: "transparent"
        readonly property bool hasSwatch: swatch.a > 0
        Accessible.checked: selected
        Accessible.role: Accessible.RadioButton
        hoverEnabled: true
        implicitWidth: Math.max(72, label.implicitWidth + 46)
        implicitHeight: Theme.compact ? 30 : 34
        padding: 0
        opacity: enabled ? 1 : 0.48
        background: Rectangle {
            radius: 8
            color: choice.selected ? Theme.accentWash : choice.hovered || choice.down ? Theme.hover : Theme.inset
            border.color: choice.visualFocus ? Theme.accent : choice.selected
                ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.58) : Theme.line
            border.width: choice.visualFocus ? 2 : 1
            Behavior on color { ColorAnimation { duration: 100 } }
        }
        contentItem: Item {
            Row {
                anchors.centerIn: parent; spacing: 6
                Rectangle {
                    visible: choice.hasSwatch
                    anchors.verticalCenter: parent.verticalCenter
                    width: 10; height: 10; radius: 5; color: choice.swatch
                }
                Icon {
                    visible: choice.selected && !choice.hasSwatch
                    anchors.verticalCenter: parent.verticalCenter
                    name: "check"; size: 14; tint: Theme.accent
                }
                Text {
                    id: label
                    anchors.verticalCenter: parent.verticalCenter
                    text: choice.text; font.pixelSize: 13
                    color: choice.selected ? Theme.accent : Theme.ink
                }
            }
        }
    }

    Section {
        id: heading
        objectName: "settingsHeading"
        width: parent.width
        title: "工作台设置"
        description: "外观和布局仅在本机保存，与快捷操作配置分开。"
    }
    Basic.ScrollView {
        id: settings
        anchors.top: heading.bottom
        anchors.topMargin: 15
        anchors.bottom: parent.bottom
        width: parent.width
        contentWidth: availableWidth
        clip: true
        Basic.ScrollBar.horizontal.policy: Basic.ScrollBar.AlwaysOff
        ColumnLayout {
            width: settings.availableWidth
            spacing: 15
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: appearance.implicitHeight + 34
                color: Theme.panel
                border.color: Theme.line
                radius: 10
                ColumnLayout {
                    id: appearance
                    anchors.fill: parent
                    anchors.margins: 17
                    spacing: 10
                    Text { text: "外观"; color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold }
                    RowLayout {
                        Text { Layout.preferredWidth: 70; text: "主题"; color: Theme.muted }
                        SettingChoice { text: "跟随系统"; selected: workbench.theme === "system"; onClicked: workbench.setAppearance("system", workbench.accent, workbench.compact) }
                        SettingChoice { text: "深色"; selected: workbench.theme === "dark"; onClicked: workbench.setAppearance("dark", workbench.accent, workbench.compact) }
                        SettingChoice { text: "浅色"; selected: workbench.theme === "light"; onClicked: workbench.setAppearance("light", workbench.accent, workbench.compact) }
                    }
                    RowLayout {
                        Text { Layout.preferredWidth: 70; text: "强调色"; color: Theme.muted }
                        Repeater {
                            model: [{"key": "mint", "label": "豆绿"}, {"key": "blue", "label": "雾蓝"}, {"key": "amber", "label": "琥珀"}]
                            SettingChoice {
                                required property var modelData
                                text: modelData.label
                                swatch: ({"mint": "#49be96", "blue": "#78acf0", "amber": "#e9ad58"})[modelData.key]
                                selected: workbench.accent === modelData.key
                                onClicked: workbench.setAppearance(workbench.theme, modelData.key, workbench.compact)
                            }
                        }
                    }
                    Toggle { text: "使用紧凑列表"; checked: workbench.compact; onToggled: workbench.setAppearance(workbench.theme, workbench.accent, checked) }
                }
            }
            Rectangle {
                visible: Qt.platform.os === "osx" || Qt.platform.os === "windows"
                Layout.fillWidth: true
                Layout.preferredHeight: topMenu.implicitHeight + 34
                color: Theme.panel
                border.color: Theme.line
                radius: 10
                ColumnLayout {
                    id: topMenu
                    anchors.fill: parent
                    anchors.margins: 17
                    spacing: 10
                    Text { text: "边缘菜单"; color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold }
                    Toggle {
                        text: "启用边缘菜单"
                        checked: workbench.islandMode !== "off"
                        onToggled: workbench.configureIsland(checked ? "local" : "off", workbench.islandStyle)
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        color: Theme.muted; font.pixelSize: 12
                        text: workbench.islandMode === "remote" || workbench.islandMode === "touch"
                              ? "当前为远程模式，选择触发位置将切回本机菜单。"
                              : workbench.islandEdge === "notch" ? "悬停刘海展开，远程模式可从菜单栏切换。"
                              : "鼠标在所选边缘中央短暂停留即可展开，移开自动隐藏。上下横排，左右竖排。"
                    }
                    RowLayout {
                        enabled: workbench.islandMode !== "off"
                        Text { Layout.preferredWidth: 70; text: "触发位置"; color: Theme.muted }
                        Repeater {
                            model: (Qt.platform.os === "osx" ? ["notch"] : []).concat(["top","bottom","left","right"])
                            SettingChoice {
                                required property string modelData
                                text: ({notch:"刘海", top:"上方", bottom:"下方", left:"左侧", right:"右侧"})[modelData]
                                selected: workbench.islandEdge === modelData
                                onClicked: workbench.setIslandEdge(modelData)
                            }
                        }
                    }
                    RowLayout {
                        enabled: workbench.islandMode !== "off"
                        Text { Layout.preferredWidth: 70; text: "默认停留"; color: Theme.muted }
                        SettingChoice {
                            text: "常用"
                            selected: workbench.islandDefault === "home"
                            onClicked: workbench.setIslandDefault("home")
                        }
                        SettingChoice {
                            text: "快捷"
                            selected: workbench.islandDefault === "commands"
                            onClicked: workbench.setIslandDefault("commands")
                        }
                    }
                    RowLayout {
                        enabled: workbench.islandMode !== "off"
                        Text { Layout.preferredWidth: 70; text: "菜单样式"; color: Theme.muted }
                        Repeater {
                            model: [{key:"ink", label:"墨曜"}, {key:"pine", label:"松绿"}, {key:"pearl", label:"珍珠白"}]
                            SettingChoice {
                                required property var modelData
                                text: modelData.label
                                selected: workbench.islandStyle === modelData.key
                                onClicked: workbench.configureIsland(workbench.islandMode, modelData.key)
                            }
                        }
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: storage.implicitHeight + 34
                color: Theme.panel
                border.color: Theme.line
                radius: 10
                ColumnLayout {
                    id: storage
                    anchors.fill: parent
                    anchors.margins: 17
                    spacing: 10
                    Text { text: "启动与配置"; color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold }
                    Toggle { text: "登录后启动并驻留托盘"; checked: workbench.autostartEnabled; onToggled: workbench.setAutostart(checked) }
                    Text { text: workbench.autostartStatus; color: Theme.muted; font.pixelSize: 12 }
                    RowLayout {
                        WorkButton { text: "打开配置目录"; onClicked: workbench.openConfigDirectory() }
                        WorkButton { text: "导出 JSON"; onClicked: exportFile.open() }
                        WorkButton { text: "导入 JSON"; enabled: !workbench.busy; onClicked: importFile.open() }
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: updateBox.implicitHeight + 34
                color: Theme.panel; border.color: Theme.line; radius: 10
                ColumnLayout {
                    id: updateBox
                    anchors.fill: parent
                    anchors.margins: 17
                    spacing: 10
                    Text { text: "应用更新 · " + workbench.appVersion; color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold }
                    Toggle { text: "启动后自动检查 GitHub 正式版"; checked: workbench.autoUpdates; onToggled: workbench.setAutoUpdates(checked) }
                    Text { Layout.fillWidth: true; text: workbench.updateState.message; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.muted }
                    RowLayout {
                        WorkButton { text: "检查更新"; enabled: !workbench.updateState.busy; onClicked: workbench.checkUpdates() }
                        WorkButton { text: "打开发布页"; onClicked: workbench.openReleasePage() }
                        WorkButton { text: "下载并安装"; visible: workbench.updateState.available && !workbench.updateState.downloaded; enabled: !workbench.updateState.busy; onClicked: workbench.downloadUpdate() }
                        WorkButton { text: "打开安装器"; visible: workbench.updateState.downloaded; onClicked: workbench.revealUpdate() }
                    }
                }
            }
            }
    }
    FileDialog {
        id: exportFile
        title: "导出豆荚工具配置"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["JSON (*.json)"]
        onAccepted: workbench.exportConfig(selectedFile)
    }
    FileDialog {
        id: importFile
        title: "导入豆荚工具配置"
        nameFilters: ["JSON (*.json)"]
        onAccepted: importPrompt.open()
    }
    Prompt {
        id: importPrompt
        title: "导入配置？"
        message: "导入会覆盖文件中包含的配置或快捷操作。导入不会执行命令，请在运行前检查命令内容。"
        confirmText: "导入"
        onAccepted: workbench.importConfig(importFile.selectedFile)
    }
}
