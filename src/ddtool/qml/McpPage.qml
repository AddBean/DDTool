import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

ColumnLayout {
    id: page
    property var info: ddMcp.state
    property int tab: 0
    objectName: "mcpManager"
    property var expanded: ["device", "device.phone"]
    readonly property var names: ({"phone_session":"连接与能力","phone_snapshot":"查看页面","phone_act":"执行操作"})
    readonly property var descriptions: ({"phone_session":"连接、选择设备，查看可用操作和镜像状态","phone_snapshot":"读取控件、查看变化或按需截取局部画面","phone_act":"点击、滑动、输入、启动应用，批量执行并验证结果"})
    function toolRows() {
        const result = [], search = query.text.trim().toLowerCase()
        const sections = info.deviceGroups
        function matches(t, title) {
            return [title,t.group,t.name,t.route,names[t.name],descriptions[t.name],t.description].join(" ").toLowerCase().includes(search)
        }
        function header(m, title, items, depth, parentOn) {
            const open = !!search || expanded.includes(m.name)
            const count = items.filter(t => t.enabled && !t.blocked).length
            result.push({header:true, name:m.name, group:title, enabled:m.enabled,
                depth:depth, blocked:!parentOn, open:open,
                description: !parentOn ? "上级已停用" : !m.enabled ? "已停用 · 保留单项配置" :
                    count+"/"+items.length+(search ? " 项匹配中启用" : " 项启用")})
            return open
        }
        for (const m of info.modules.slice().sort((a,b)=>Number(b.name==="device")-Number(a.name==="device"))) {
            const items = []
            for (const t of info.tools) {
                if (t.module !== m.name) continue
                const section = sections.find(g=>g.name === t.section)
                if (!matches(t,section ? section.title : "")) continue
                items.push(Object.assign({},t,{depth:section ? 2 : 1,blocked:!m.enabled || (!!section && !section.enabled)}))
            }
            if (!items.length || !header(m,items[0].group,items,0,true)) continue
            if (m.name !== "device") { result.push(...items); continue }
            for (const section of sections) {
                const group = items.filter(t=>t.section===section.name)
                if (group.length && header(section,section.title,group,1,m.enabled)) result.push(...group)
            }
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
            placeholderText: "搜索分组、命令或功能"
        }
        WorkButton {
            text: "手机控制"; quiet: true
            onClicked: query.text = query.text === "手机控制" ? "" : "手机控制"
        }
        WorkButton {
            text: page.expanded.length ? "收起全部" : "展开全部"
            enabled: !query.text.trim()
            onClicked: page.expanded = page.expanded.length ? [] : page.info.modules.concat(page.info.deviceGroups).map(m=>m.name)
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
                readonly property int depth: modelData.depth || 0
                color: modelData.header && !depth ? Theme.accentWash : Theme.panel
                radius: 7
                opacity: modelData.blocked ? 0.65 : 1
                RowLayout {
                    id: row
                    anchors.verticalCenter: parent.verticalCenter
                    x: 10 + entry.depth*18 + (entry.depth===2 ? 28 : 0); width: parent.width - x - 10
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
                        TapHandler {
                            enabled: !!entry.modelData.header && !query.text.trim()
                            onTapped: {
                                const key=entry.modelData.name
                                page.expanded=entry.modelData.open ? page.expanded.filter(v=>v!==key) : page.expanded.concat(key)
                            }
                        }
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight
                            text: entry.modelData.header ? entry.modelData.group + (entry.depth ? "" : " · " + entry.modelData.name)
                                : (page.names[entry.modelData.name] ? page.names[entry.modelData.name]+" · " : "") + (!page.info.legacy && entry.modelData.route ? entry.modelData.route : entry.modelData.name)
                            color: entry.modelData.header && !entry.depth ? Theme.accent : Theme.ink
                            textFormat: Text.PlainText; font.pixelSize: 14; font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                            color: Theme.muted; font.pixelSize: 12; textFormat: Text.PlainText
                            property var d: entry.modelData
                            visible: !d.header
                            text: d.header ? d.description : d.group ? (d.blocked ? "上级已停用" : !d.enabled ? "已停用" : page.info.confirmSensitive && d.sensitive ? "需授权" : "直接调用") + " · " + (page.descriptions[d.name] || d.description)
                                : d.note || (d.client + " · " + d.time + (d.result ? " · " + d.result + " · " + d.ms + " ms  " + d.params : ""))
                        }
                    }
                    Text {
                        visible: !!entry.modelData.header
                        text: visible ? entry.modelData.description : ""
                        font.pixelSize: 12; color: Theme.muted
                        Layout.maximumWidth: list.width * .32; elide: Text.ElideRight
                    }
                    WorkButton {
                        visible: page.tab !== 3
                        enabled: !entry.modelData.blocked
                        quiet: page.tab === 0 && entry.modelData.enabled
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
