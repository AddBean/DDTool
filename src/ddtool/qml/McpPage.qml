import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

ColumnLayout {
    id: page
    property var info: ddMcp.state
    property int tab: 0
    property var expanded: []
    function toolRows() {
        const result = [], search = query.text.trim().toLowerCase()
        for (const m of info.modules) {
            const items = info.tools.filter(t => t.module === m.name &&
                (t.group + t.name + t.route + t.description).toLowerCase().includes(search))
            if (!items.length) continue
            const open = !!search || expanded.includes(m.name)
            result.push({header:true, name:m.name, group:items[0].group, enabled:m.enabled,
                open:open, description:items.filter(t => t.enabled).length + "/" + items.length + " 项启用 · " + m.description})
            if (open) result.push(...items)
        }
        return result
    }
    spacing: 12
    RowLayout {
        Section {
            Layout.fillWidth: true
            title: "MCP 服务  ·  " + page.info.status
            description: page.info.url + "  ·  仅限本机  ·  " + (page.info.confirmSensitive ? "敏感操作需确认" : "默认全部允许")
        }
        WorkButton {
            primary: !page.info.enabled
            text: page.info.enabled ? "关闭服务" : "开启服务"
            onClicked: ddMcp.enable(!page.info.enabled)
        }
    }
    Text {
        visible: page.info.connected.length > 0
        text: "通知连接 · " + page.info.connected.join("、")
        color: Theme.accent; font.pixelSize: 13
    }
    Text {
        color: Theme.muted; text: page.info.message
        visible: text.length > 0; font.pixelSize: 13
    }
    RowLayout {
        Repeater {
            model: ["工具管理","客户端配置","权限管理","调用记录"]
            WorkButton {
                required property int index
                required property string modelData
                text: modelData
                primary: page.tab === index
                onClicked: {
                    page.tab = index
                    if (index === 1) ddMcp.inspectClients()
                }
            }
        }
    }
    RowLayout {
        visible: page.tab === 1
        Section {
            Layout.fillWidth: true
            title: "CLI 与 Agent Skill  ·  ddtool list"
            description: page.info.cliStatus || "首次启动自动配置，可与 MCP 客户端同时使用"
        }
        WorkButton {
            text: page.info.cliEnabled ? "修复 CLI" : "安装 CLI"
            onClicked: ddMcp.configureCli(true)
        }
        WorkButton {
            visible: page.info.cliEnabled
            text: "移除 CLI"
            onClicked: ddMcp.configureCli(false)
        }
    }
    RowLayout {
        visible: !page.tab
        Field {
            id: query; Layout.fillWidth: true
            placeholderText: "搜索模块、子操作或描述"
        }
        Toggle {
            text: "旧版独立入口"; checked: page.info.legacy
            onClicked: ddMcp.setLegacy(checked)
        }
    }
    Toggle {
        visible: page.tab === 2
        text: "敏感操作需要确认"
        checked: page.info.confirmSensitive
        onClicked: ddMcp.setConfirmSensitive(checked)
    }
    Text {
        visible: page.tab > 0; color: Theme.muted; font.pixelSize: 13
        Layout.fillWidth: true; wrapMode: Text.Wrap
        text: ["","将本机地址与专属令牌写入客户端配置。移除会撤销该端授权并重启服务。",page.info.confirmSensitive ? "始终允许仅对相同客户端、参数和工具内容有效。" : "已认证客户端可直接调用全部已启用工具，包括执行脚本、删除数据和操作手机。","保留最近 200 次调用。仅记录参数名和结果状态。"][page.tab]
    }
    Rectangle {
        Layout.fillWidth: true; Layout.fillHeight: true
        color: Theme.inset; radius: 10; border.color: Theme.line
        ListView {
            id: list
            anchors.fill: parent; anchors.margins: 9
            clip: true; spacing: 5
            Basic.ScrollBar.vertical: Basic.ScrollBar {}
            model: page.tab === 0 ? page.toolRows()
                   : page.tab === 1 ? page.info.clients : page.tab === 2 ? (page.info.confirmSensitive ? page.info.grants : []) : page.info.logs
            delegate: Rectangle {
                id: entry
                required property var modelData
                width: list.width - 10; height: row.implicitHeight + 18
                color: Theme.panel; radius: 7
                RowLayout {
                    id: row
                    anchors.centerIn: parent; width: parent.width - 24
                    WorkButton {
                        visible: !!entry.modelData.header
                        quiet: true; enabled: !query.text.trim()
                        iconName: visible ? (entry.modelData.open ? "chevron-down" : "chevron-right") : ""
                        Accessible.name: entry.modelData.open ? "折叠" : "展开"
                        onClicked: {
                            const m = entry.modelData.name
                            page.expanded = entry.modelData.open ? page.expanded.filter(v => v !== m) : page.expanded.concat(m)
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight
                            text: entry.modelData.header ? entry.modelData.group + " · " + entry.modelData.name
                                : (!page.info.legacy && entry.modelData.route ? entry.modelData.route : entry.modelData.name)
                            color: Theme.ink
                            textFormat: Text.PlainText; font.pixelSize: 14; font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                            color: Theme.muted; font.pixelSize: 12; textFormat: Text.PlainText
                            property var d: entry.modelData
                            text: d.header ? d.description : d.group ? d.group + " · " + (page.info.confirmSensitive && d.sensitive ? "需授权" : "直接调用") + " · " + d.description
                                : d.note || (d.client + " · " + d.time + (d.result ? " · " + d.result + " · " + d.ms + " ms  " + d.params : ""))
                        }
                    }
                    WorkButton {
                        visible: page.tab !== 3
                        text: page.tab === 0 ? (entry.modelData.enabled ? "停用" : "启用")
                            : page.tab === 1 ? (entry.modelData.installed ? "移除配置" : "一键配置") : "撤销"
                        onClicked: {
                            let d = entry.modelData
                            if (!page.tab && d.header) ddMcp.enableModule(d.name,!d.enabled)
                            else if (!page.tab) ddMcp.enableTool(d.name,!d.enabled)
                            else if (page.tab === 1) ddMcp.configureClient(d.name,!d.installed)
                            else ddMcp.revoke(d.key)
                        }
                    }
                }
            }
        }
        Text {
            visible: !list.count; anchors.centerIn: parent; color: Theme.muted
            text: ["没有匹配的工具","暂无客户端",page.info.confirmSensitive ? "尚无持久授权" : "默认全部允许","暂无调用记录"][page.tab]
        }
    }
}
