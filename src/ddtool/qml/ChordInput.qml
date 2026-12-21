import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: box
    property string ownerKey
    property string value: ""
    property bool recording: false
    property bool manual: false
    property string progress: ""
    property string issue: ""
    property string prefix: ""
    signal changed(string sequence)
    spacing: 8

    function reset(sequence) {
        value = sequence || ""
        issue = ""
        manual = false
        progress = ""
    }
    function accept(sequence) {
        issue = workbench.keyIssue(ownerKey, sequence)
        value = sequence
        changed(sequence)
    }
    function toggleManual() {
        workbench.setHotkeyRecording(false)
        const parts = value.split("+")
        ctrl.checked = parts.includes("Ctrl")
        alt.checked = parts.includes("Alt")
        shift.checked = parts.includes("Shift")
        meta.checked = parts.includes("Meta")
        main.currentIndex = Math.max(0, main.indexOfValue(parts[parts.length - 1]))
        manual = !manual
    }
    function compose() {
        const parts = []
        if (meta.checked) parts.push("Meta")
        if (ctrl.checked) parts.push("Ctrl")
        if (alt.checked) parts.push("Alt")
        if (shift.checked) parts.push("Shift")
        parts.push(main.currentValue)
        accept(parts.join("+"))
    }
    Connections {
        target: workbench
        function onCaptured(sequence) {
            if (!box.visible || !box.ownsSession) return
            box.ownsSession = false
            box.accept(sequence)
        }
        function onInvalidChord(message) { if (box.recording) box.issue = message }
        function onChordProgress(keys) { if (box.recording) box.progress = keys.replace("Meta", workbench.mac ? "⌘" : "Win") }
        function onHotkeyRecordingChanged(active) {
            if (active && !box.recording) box.ownsSession = false
            if (!active) box.recording = false
        }
    }
    property bool ownsSession: false
    function stop() {
        if (recording) workbench.setHotkeyRecording(false)
        ownsSession = false
    }
    onVisibleChanged: if (!visible) stop()
    RowLayout {
        WorkButton {
            objectName: box.prefix + "recordChord"
            Layout.fillWidth: true
            primary: box.recording
            text: box.recording ? (box.progress || "按下组合键") + "  ·  Esc 取消" : box.value ? workbench.hotkeyLabel(box.value) || box.value : "点击录制"
            onClicked: {
                if (box.recording) { box.stop(); return }
                box.manual = false
                box.progress = box.issue = ""
                box.ownsSession = box.recording = true
                forceActiveFocus()
                workbench.setHotkeyRecording(true)
            }
        }
        WorkButton { text: box.manual ? "收起" : "手动设置"; objectName: box.prefix + "manualChord"; onClicked: box.toggleManual() }
        WorkButton { text: "清除"; quiet: true; enabled: !!box.value; onClicked: { box.stop(); box.manual = false; box.accept("") } }
    }
    RowLayout {
        visible: box.manual
        spacing: 12
        Toggle { id: ctrl; objectName: box.prefix + "ctrl"; text: "Ctrl"; onToggled: box.compose() }
        Toggle { id: alt; objectName: box.prefix + "alt"; text: workbench.mac ? "⌥" : "Alt"; onToggled: box.compose() }
        Toggle { id: shift; objectName: box.prefix + "shift"; text: "Shift"; onToggled: box.compose() }
        Toggle { id: meta; text: workbench.mac ? "⌘" : "Win"; onToggled: box.compose() }
        Choice {
            id: main
            objectName: box.prefix + "mainKey"
            Layout.fillWidth: true
            model: "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789".split("").concat(
                Array.from({length: 12}, (_, i) => "F" + (i + 1)),
                ["Space","Left","Right","Up","Down","Home","End","Insert","Delete","Tab","Return","Backspace"]
            ).map(k => ({label: k, key: k}))
            onActivated: box.compose()
        }
    }
    Text {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        visible: !!text
        text: box.issue || (box.manual && !box.value ? "先勾选修饰键，再选择主键" : "")
        color: box.issue ? Theme.error : Theme.muted
        font.pixelSize: 12
    }
}
