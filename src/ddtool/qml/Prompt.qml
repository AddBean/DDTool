import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

WorkDialog {
    id: prompt
    property string message: ""
    property string confirmText: "确认"
    symbol: "shield"
    width: Math.min(448, (Basic.Overlay.overlay?.width || 480) - 32)
    onOpened: { details.reset(); cancel.forceActiveFocus() }
    contentItem: ColumnLayout {
        spacing: 16
        DialogText {
            id: details
            visible: !!text
            text: prompt.message
            limit: Math.max(48, Math.min(300, (Basic.Overlay.overlay?.height || 500) - 190))
        }
        RowLayout {
            spacing: 9
            Layout.alignment: Qt.AlignRight
            WorkButton { id: cancel; text: "取消"; onClicked: prompt.reject() }
            WorkButton {
                text: prompt.confirmText
                primary: !prompt.danger
                danger: prompt.danger
                onClicked: prompt.accept()
            }
        }
    }
}
