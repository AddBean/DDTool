import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic
import QtQuick.Dialogs

Basic.Popup {
    id: preview
    required property var store
    signal located(string memberKey)
    readonly property var marked: key ? store.markedPreview(key) : null
    property string key: ""
    property bool original: false
    property string message: ""

    function showImage(memberKey) {
        original = false
        key = memberKey
        message = ""
        view.zoom = 1
        open()
    }

    anchors.centerIn: parent
    width: Math.min(1100, parent.Window.width - 12)
    height: Math.min(900, parent.Window.height - 12)
    padding: width < 400 ? 8 : 14
    modal: true; focus: true
    onClosed: key = ""
    background: FloatingPanel { radius: 12 }

    FileDialog {
        id: saveImage
        objectName: "markExportImage"
        title: "保存标注图"
        fileMode: FileDialog.SaveFile
        nameFilters: ["PNG 图片 (*.png)"]
        defaultSuffix: "png"
        onAccepted: {
            preview.store.exportImage(preview.key, selectedFile)
            preview.message = preview.store.state.message
        }
    }

    contentItem: ColumnLayout {
        spacing: 6
        RowLayout {
            WorkButton {
                objectName: "markImageBack"
                text: "返回"; quiet: true
                onClicked: preview.close()
            }
            Item { Layout.fillWidth: true }
            WorkButton {
                text: "标注图"; primary: !preview.original
                onClicked: preview.original = false
            }
            WorkButton {
                objectName: "markOriginal"
                text: "原图"; primary: preview.original
                onClicked: preview.original = true
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true
            color: Theme.inset; radius: 8
            Flickable {
                id: view
                objectName: "markImageView"
                anchors.fill: parent; clip: true
                boundsBehavior: Flickable.StopAtBounds
                property real zoom: 1
                contentWidth: Math.max(width, picture.width)
                contentHeight: Math.max(height, picture.height)
                function scaleTo(value) {
                    const cx = (contentX + width / 2) / contentWidth
                    const cy = (contentY + height / 2) / contentHeight
                    zoom = Math.max(1, Math.min(16, value))
                    contentX = Math.min(contentWidth - width, Math.max(0, cx * contentWidth - width / 2))
                    contentY = Math.min(contentHeight - height, Math.max(0, cy * contentHeight - height / 2))
                }
                Image {
                    id: picture
                    objectName: "markPicture"
                    anchors.centerIn: parent
                    source: preview.original && preview.key ? preview.store.previewImage(preview.key, true) : (preview.marked?.url || "")
                    TapHandler {
                        enabled: !preview.original && picture.status === Image.Ready
                        onTapped: point => {
                            const x = point.position.x * picture.sourceSize.width / picture.width
                            const y = point.position.y * picture.sourceSize.height / picture.height
                            const hit = preview.marked.hotspots.find(r =>
                                x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h)
                            if (hit) {
                                preview.located(hit.key)
                                preview.close()
                            }
                        }
                    }
                    cache: false
                    readonly property real fit: status === Image.Ready ? Math.min(view.width / sourceSize.width, view.height / sourceSize.height) : 0
                    width: sourceSize.width * fit * view.zoom
                    height: sourceSize.height * fit * view.zoom
                }
                Basic.ScrollBar.vertical: Basic.ScrollBar {}
                Basic.ScrollBar.horizontal: Basic.ScrollBar {}
            }
            Text {
                anchors.centerIn: parent; visible: picture.status !== Image.Ready
                text: "无法加载截图"; color: Theme.muted; font.pixelSize: 13
            }
        }
        Text {
            Layout.fillWidth: true; visible: !!text; font.pixelSize: 12
            text: preview.message; textFormat: Text.PlainText; color: Theme.muted
            wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter
        }
        GridLayout {
            columns: preview.availableWidth < 410 ? 1 : 2
            RowLayout {
                Layout.alignment: parent.columns === 1 ? Qt.AlignHCenter : Qt.AlignLeft
                WorkButton {
                    text: "−"; Accessible.name: "缩小"; enabled: view.zoom > 1
                    onClicked: view.scaleTo(view.zoom / 1.5)
                }
                WorkButton {
                    text: view.zoom === 1 ? "适合窗口" : Math.round(view.zoom * 100) + "%"
                    Accessible.name: "适合窗口"; Layout.preferredWidth: 84
                    onClicked: view.scaleTo(1)
                }
                WorkButton {
                    objectName: "markZoomIn"
                    text: "+"; Accessible.name: "放大"; enabled: picture.status === Image.Ready && view.zoom < 16
                    onClicked: view.scaleTo(view.zoom * 1.5)
                }
            }
            RowLayout {
                Layout.alignment: parent.columns === 1 ? Qt.AlignHCenter : Qt.AlignRight
                WorkButton { text: "保存标注 PNG"; onClicked: saveImage.open() }
                WorkButton {
                    objectName: "markCopyImage"
                    text: "复制标注图"; primary: true
                    onClicked: {
                        preview.store.copyImage(preview.key)
                        preview.message = preview.store.state.message
                    }
                }
            }
        }
    }
}
