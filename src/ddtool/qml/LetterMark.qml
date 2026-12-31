import QtQuick

Item {
    id: mark
    property string name: ""
    property string toneKey: name
    property int size: 32
    property bool dark: Theme.dark
    implicitWidth: size
    implicitHeight: size
    width: size
    height: size

    readonly property var lightTones: [
        { bg: "#E7F0FA", fg: "#2B5F8A" },
        { bg: "#E5F4EE", fg: "#1F6A50" },
        { bg: "#F6EEE6", fg: "#8A5530" },
        { bg: "#EEE8F7", fg: "#5A4788" },
        { bg: "#F7E8EE", fg: "#8A3D5A" },
        { bg: "#E7F1F4", fg: "#2F5C6A" },
        { bg: "#F4F0E3", fg: "#6B5A24" },
        { bg: "#E9EDF6", fg: "#3C4E78" }
    ]
    readonly property var darkTones: [
        { bg: "#24384A", fg: "#A9D0F0" },
        { bg: "#1E3A32", fg: "#8FDCBE" },
        { bg: "#3A2E24", fg: "#E4C09A" },
        { bg: "#322A44", fg: "#C9B8EE" },
        { bg: "#3C2832", fg: "#E8B0C4" },
        { bg: "#24363C", fg: "#A8D0DA" },
        { bg: "#383424", fg: "#E0D4A0" },
        { bg: "#2A3144", fg: "#B8C4E4" }
    ]
    readonly property var tones: dark ? darkTones : lightTones
    readonly property int toneIndex: {
        const text = String(toneKey || name || "")
        let value = 0
        for (let i = 0; i < text.length; i++)
            value = (value * 31 + text.charCodeAt(i)) >>> 0
        return value % tones.length
    }
    readonly property var tone: tones[toneIndex]
    readonly property string label: initials(name)
    readonly property bool compactLabel: label.length > 1

    function initials(value) {
        const text = String(value || "").trim()
        if (!text) return "?"
        const chars = Array.from(text)
        const first = chars[0]
        if (/[A-Za-z0-9]/.test(first)) {
            const latin = chars.filter(ch => /[A-Za-z0-9]/.test(ch)).join("")
            return latin.slice(0, Math.min(2, latin.length)).toUpperCase()
        }
        return first
    }

    Rectangle {
        anchors.fill: parent
        radius: Math.round(size * 0.3)
        color: mark.tone.bg
        border.width: 1
        border.color: Qt.rgba(Qt.color(mark.tone.fg).r, Qt.color(mark.tone.fg).g, Qt.color(mark.tone.fg).b, mark.dark ? 0.18 : 0.1)
        Text {
            anchors.centerIn: parent
            text: mark.label
            color: mark.tone.fg
            font.pixelSize: Math.round(mark.size * (mark.compactLabel ? 0.36 : 0.46))
            font.weight: Font.DemiBold
            font.letterSpacing: mark.compactLabel ? -0.4 : 0
        }
    }
}
