import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    objectName: "mcpPublication"
    function load(key) {
        let config = ddMcp.state.published[key]
        publish.checked = !!config
        independent.checked = config ? config.independent !== false : false
        nameField.text = config ? config.name : ""
        desc.text = config ? config.description : ""
        params.clear()
        if (config) config.params.forEach(p => params.append({key:p.key,kind:p.kind,options:p.options || "",hint:p.hint || ""}))
    }
    function save(key) {
        let values = []
        for (let i=0;i<params.count;i++) {
            let p = params.get(i)
            values.push({key:p.key,kind:p.kind,options:p.options,hint:p.hint})
        }
        return ddMcp.setPublication(key,publish.checked ? {independent:independent.checked, name:nameField.text.trim(), description:desc.text.trim(),params:values} : {})
    }
    ListModel { id: params }
    Toggle { id: publish; text: "提供给 AI 使用（MCP）" }
    ColumnLayout {
        visible: publish.checked
        Layout.fillWidth: true
        Toggle { id: independent; text: "独立暴露给 AI（默认聚合到 custom）" }
        RowLayout {
            Text { text: independent.checked || ddMcp.state.legacy ? "user_" : "custom · "; color: Theme.muted }
            Field { id: nameField; Layout.fillWidth: true; placeholderText: "英文工具名，如 build_android" }
        }
        Field { id: desc; Layout.fillWidth: true; placeholderText: "告诉 AI 这个工具的用途" }
        Text {
            Layout.fillWidth: true; color: Theme.muted; font.pixelSize: 12; wrapMode: Text.Wrap
            text: "所有参数必填，通过环境变量读取。例如参数 MODE 对应 " + (workbench.mac ? '"$DDTOOL_MODE"' : '%DDTOOL_MODE% 或 $env:DDTOOL_MODE') + "。请勿将参数作为代码执行。"
        }
        Repeater {
            model: params
            ColumnLayout {
                id: param
                required property int index
                required property string key
                required property string kind
                required property string options
                required property string hint
                RowLayout {
                    Field { Layout.fillWidth: true; text: param.key; placeholderText: "大写参数名"; onTextEdited: params.setProperty(param.index,"key",text) }
                    Choice {
                        Layout.preferredWidth: 105
                        model: [{key:"string",label:"文本"},{key:"integer",label:"整数"},{key:"boolean",label:"布尔"},{key:"enum",label:"枚举"}]
                        currentIndex: ["string","integer","boolean","enum"].indexOf(param.kind)
                        onActivated: params.setProperty(param.index,"kind",currentValue)
                    }
                    WorkButton { text: "移除"; quiet: true; onClicked: params.remove(param.index) }
                }
                Field { Layout.fillWidth: true; text: param.hint; placeholderText: "参数说明"; onTextEdited: params.setProperty(param.index,"hint",text) }
                Field { Layout.fillWidth: true; visible: param.kind === "enum"; text: param.options; placeholderText: "选项用英文逗号分隔"; onTextEdited: params.setProperty(param.index,"options",text) }
            }
        }
        WorkButton { text: "添加参数"; onClicked: params.append({key:"",kind:"string",options:"",hint:""}) }
    }
}
