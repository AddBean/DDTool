import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

Window {
    id: dialog
    objectName: "updateWindow"
    transientParent: null
    modality: Qt.ApplicationModal
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
    title: "豆荚工具 · 应用更新"
    color: Theme.panel
    width: 454
    height: body.implicitHeight + 48
    minimumWidth: 454
    maximumWidth: 454
    minimumHeight: body.implicitHeight + 48
    maximumHeight: body.implicitHeight + 48
    readonly property var info: workbench.updateState
    readonly property bool offer: info.phase === "offer"
    readonly property bool failed: info.phase === "error"
    readonly property bool downloading: info.phase === "download"
    function mb(bytes) { return (bytes / 1048576).toFixed(1) + " MB" }
    onClosing: event => { event.accepted = !info.busy }
    Connections {
        target: workbench
        function onUpdatePrompt() {
            dialog.show()
            dialog.raise()
            dialog.requestActivate()
        }
    }
    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
        spacing: 16
        Text {
            Layout.fillWidth: true
            text: dialog.offer ? "发现新版本 " + info.tag : dialog.failed ? "更新失败"
                  : info.phase === "success" ? info.message : "正在更新至 " + info.tag
            font.pixelSize: 21
            font.weight: Font.DemiBold
            color: dialog.failed ? Theme.error : Theme.ink
            textFormat: Text.PlainText
        }
        Text {
            visible: dialog.offer
            text: "当前版本 " + workbench.appVersion + "    ·    " + (info.total ? dialog.mb(info.total) : "下载时显示大小")
            color: Theme.muted
        }
        Basic.ScrollView {
            visible: dialog.offer && info.notes.length > 0
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(160, notes.implicitHeight)
            clip: true
            contentWidth: availableWidth
            Text {
                id: notes
                width: dialog.width - 62
                text: info.notes
                textFormat: Text.PlainText
                color: Theme.ink
                wrapMode: Text.Wrap
                lineHeight: 1.3
            }
        }
        Basic.ProgressBar {
            visible: dialog.downloading || info.phase === "prepare" || info.phase === "install"
            Layout.fillWidth: true
            indeterminate: !dialog.downloading || !info.total
            value: info.total ? info.received / info.total : 0
            palette.highlight: Theme.accent
        }
        Text {
            visible: info.phase !== "success" && !dialog.failed
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.muted
            text: dialog.offer ? "安装时将中断投屏并自动重启豆荚工具，请先保存工作。"
                  : dialog.downloading ? (info.total ? Math.floor(100 * info.received / info.total) + "%    " : "")
                    + dialog.mb(info.received) + (info.total ? " / " + dialog.mb(info.total) : "")
                    + "    " + dialog.mb(info.speed) + "/s" : info.message
        }
        Basic.ScrollView {
            visible: dialog.failed
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(180, failure.implicitHeight)
            clip: true
            contentWidth: availableWidth
            Text {
                id: failure
                width: dialog.width - 62
                text: dialog.failed ? info.message : ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.muted
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !info.busy || dialog.downloading
            WorkButton {
                visible: dialog.failed && info.downloaded
                text: "手动安装"
                onClicked: workbench.revealUpdate()
            }
            Item { Layout.fillWidth: true }
            WorkButton {
                visible: dialog.offer || dialog.failed
                text: dialog.offer ? "稍后再说" : "关闭"
                onClicked: dialog.hide()
            }
            WorkButton {
                primary: !dialog.downloading
                text: dialog.downloading ? "取消下载" : dialog.failed ? "重试" : dialog.offer ? "立即更新" : "完成"
                onClicked: {
                    if (dialog.downloading) workbench.cancelUpdate()
                    else if (dialog.offer || dialog.failed) workbench.downloadUpdate()
                    else dialog.hide()
                }
            }
        }
    }
}
