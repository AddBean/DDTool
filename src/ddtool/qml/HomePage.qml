import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

Basic.ScrollView {
    id: home
    signal runRequested(string key)
    signal navigate(string page)
    signal manageFavorites()
    property var tools: workbench.actionItems
    function find(key) { return tools.find(a => a.key === key) }
    readonly property var favorites: workbench.favorites.map(find).filter(Boolean)
    readonly property var recent: workbench.recent.filter(item => find(item.key)).slice(0, 6)
    Timer {
        running: home.visible && (workbench.sharing || workbench.mirroring)
        interval: 5000
        repeat: true
        onTriggered: workbench.checkPhone()
    }
    contentWidth: availableWidth
    clip: true
    component Heading: Text { color: Theme.ink; font.pixelSize: 18; font.weight: Font.DemiBold }
    ColumnLayout {
        width: home.availableWidth
        spacing: 16
        RowLayout {
            Heading { text: "常用工具" }
            Item { Layout.fillWidth: true }
            WorkButton { text: "管理收藏"; quiet: true; iconName: "arrow-right"; onClicked: home.manageFavorites() }
        }
        GridLayout {
            Layout.fillWidth: true
            columns: Math.max(1, Math.floor(home.availableWidth / 195))
            columnSpacing: 12
            rowSpacing: 12
            Repeater {
                model: home.favorites
                delegate: DropArea {
                    id: slot
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: 195
                    Layout.preferredHeight: 110
                    keys: ["favorite"]
                    onDropped: drop => {
                        const source = drop.source.toolKey
                        const target = modelData.key
                        Qt.callLater(() => workbench.reorderFavorite(source, target))
                    }
                    Rectangle {
                        id: card
                        property string toolKey: slot.modelData.key
                        width: slot.width
                        height: slot.height
                        radius: 13
                        color: mouse.containsMouse ? Theme.hover : Theme.panel
                        border.color: slot.containsDrag || mouse.drag.active ? Theme.accent : Theme.line
                        Drag.active: mouse.drag.active
                        Drag.keys: ["favorite"]
                        Drag.hotSpot.x: width / 2
                        Drag.hotSpot.y: height / 2
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 15
                            RowLayout {
                                Icon { name: slot.modelData.command === "ddtool:phone-screenshot" ? "smartphone" : slot.modelData.builtin ? "power" : "terminal"; size: 23; tint: Theme.accent }
                                Item { Layout.fillWidth: true }
                                Text { text: workbench.hotkeyLabel(slot.modelData.hotkey); color: Theme.muted; font.pixelSize: 12 }
                            }
                            Item { Layout.fillHeight: true }
                            Text { Layout.fillWidth: true; text: slot.modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.ink; font.pixelSize: 16; font.weight: Font.DemiBold }
                        }
                        MouseArea {
                            id: mouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            drag.target: card
                            onReleased: { if (drag.active) card.Drag.drop(); card.x = card.y = 0 }
                            onCanceled: { card.x = card.y = 0 }
                            onClicked: if (!workbench.busy) home.runRequested(card.toolKey)
                        }
                        activeFocusOnTab: true
                        Accessible.name: slot.modelData.name
                        Keys.onReturnPressed: if (!workbench.busy) home.runRequested(toolKey)
                    }
                }
            }
            Item { Layout.fillWidth: true; Layout.columnSpan: Math.max(1, parent.columns - home.favorites.length); visible: home.favorites.length < parent.columns }
        }
        Text { visible: !home.favorites.length; text: "在快捷操作中点击 ☆，将常用工具添加到这里。"; color: Theme.muted }
        RowLayout {
            visible: workbench.powerActive || workbench.sharing || workbench.mirroring
            Heading { text: "正在运行" }
            Item { Layout.fillWidth: true }
            Text { visible: workbench.powerActive; text: workbench.powerStatus; color: Theme.accent }
            WorkButton { visible: workbench.powerActive; text: "停止防睡眠"; onClicked: workbench.stopPower() }
            WorkButton { visible: workbench.mirroring; text: "停止镜像"; onClicked: workbench.runDevice("stop-mirror") }
            WorkButton { visible: workbench.sharing; text: "停止网络共享"; onClicked: workbench.runDevice("stop-network") }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        Heading { text: "最近使用" }
        Text { visible: !home.recent.length; text: "运行过的操作会出现在这里。"; color: Theme.muted; font.pixelSize: 13 }
        Repeater {
            model: home.recent
            RowLayout {
                required property var modelData
                Icon { name: "activity"; tint: Theme.muted }
                Text { Layout.fillWidth: true; text: home.find(modelData.key)?.name || ""; textFormat: Text.PlainText; color: Theme.ink; elide: Text.ElideRight; font.pixelSize: 14 }
                Text { text: (modelData.auto ? "自动运行  " : "") + modelData.time; color: Theme.muted; font.pixelSize: 12 }
                WorkButton { text: "运行"; enabled: !workbench.busy; onClicked: home.runRequested(modelData.key) }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        Heading { text: "工具入口" }
        RowLayout {
            WorkButton { text: "手机工具"; iconName: "smartphone"; onClicked: home.navigate("devices") }
            WorkButton { text: "自动化"; iconName: "activity"; onClicked: home.navigate("automation") }
            WorkButton { text: "所有操作"; iconName: "terminal"; onClicked: home.navigate("actions") }
        }
    }
}
