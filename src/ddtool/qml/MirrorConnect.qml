import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Basic

Basic.ScrollView {
    id: root
    readonly property bool wired: apple && mirrorView.usb && usbMode.checked
    objectName: "mirrorConnect"
    property bool wireless: false
    readonly property bool chosen: mirrorView.selected >= 0
    property bool apple: false
    onAppleChanged: root.apple ? workbench.checkIPhone() : workbench.checkPhone()
    readonly property bool available: !workbench.busy && !workbench.mirroring && !mirrorView.recording
    clip: true
    contentWidth: availableWidth
    Timer {
        interval: 5000; repeat: true; triggeredOnStart: true
        running: root.visible && root.Window.window && root.Window.window.visible
        onTriggered: root.apple ? workbench.checkIPhone() : workbench.checkPhone()
    }
    Prompt {
        id: remove
        title: "移除下载的组件？"
        danger: true
        symbol: "download"
        message: "删除缓存的解码器、ADB 和投屏组件。下次连接时会自动解压或下载。"
        confirmText: "移除"
        onAccepted: mirrorView.uninstall()
    }
    component Note: Text {
        Layout.fillWidth: true
        color: Theme.muted; font.pixelSize: 13; wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }
    component Heading: Note {
        color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold
    }
    ColumnLayout {
        width: root.availableWidth
        spacing: 14
        RowLayout {
            visible: !root.apple
            Heading { text: "Agent 控制" }
            Choice {
                Layout.preferredWidth: 126
                model: [{label:"自动镜像", key:0},{label:"手动镜像",key:1},{label:"禁用镜像",key:2}]
                currentIndex: mirrorView.phone.mirror
                onActivated: i => mirrorView.phone.configure("mirror",i)
            }
            Choice {
                Layout.preferredWidth: 126
                model: [{label:"均衡",key:0},{label:"极速",key:1},{label:"随机测试",key:2}]
                currentIndex: mirrorView.phone.profile
                onActivated: i => mirrorView.phone.configure("profile",i)
            }
        }
        RowLayout {
            spacing: 6
            Repeater {
                model: ["安卓", "iPhone"]
                WorkButton {
                    required property int index
                    required property string modelData
                    text: modelData
                    iconName: "smartphone"
                    primary: root.apple === (index === 1)
                    quiet: !primary
                    onClicked: root.apple = index === 1
                }
            }
        }
        RowLayout {
            spacing: 6
            Repeater {
                model: root.apple ? [] : ["USB 连接", "无线连接"]
                WorkButton {
                    required property int index
                    required property string modelData
                    text: modelData
                    iconName: index ? "wifi" : "usb"
                    quiet: root.wireless !== (index === 1)
                    onClicked: root.wireless = index === 1
                }
            }
            Item { Layout.fillWidth: true }
            WorkButton {
                iconName: "refresh"; text: "刷新设备"; quiet: true
                onClicked: root.apple ? workbench.checkIPhone() : workbench.checkPhone()
            }
        }
        Choice {
            visible: !root.apple && mirrorView.devices.length > 1
            Layout.fillWidth: true
            model: mirrorView.devices
            currentIndex: mirrorView.selected
            displayText: currentIndex < 0 ? "请选择要镜像的手机" : currentText
            onActivated: i => mirrorView.selectDevice(i)
        }
        Choice {
            visible: root.apple && workbench.iphoneDevices.length > 1
            Layout.fillWidth: true
            model: workbench.iphoneDevices
            currentIndex: 0
            displayText: "请只连接一台 iPhone 或 iPad"
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Math.max(178, info.implicitHeight + 42)
            radius: 14; color: Theme.accentWash; clip: true
            Item {
                width: 210; height: parent.height; anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                Repeater {
                    model: 4
                    Rectangle {
                        required property int index
                        anchors.centerIn: parent
                        width: 112 + index * 46; height: width; radius: width / 2
                        color: "transparent"; border.color: Theme.accent; opacity: .26 - index * .05
                    }
                }
                Rectangle {
                    width: 134; height: 88; radius: 9
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: 6
                    color: Theme.surface; border.color: Theme.accent; border.width: 2
                    Rectangle {
                        anchors.fill: parent; anchors.margins: 7
                        radius: 5; color: Theme.accentWash
                        Icon { anchors.centerIn: parent; name: (root.apple && !root.wired) || (!root.apple && root.wireless) ? "wifi" : "usb"; size: 28; tint: Theme.accent }
                    }
                    Rectangle { y: parent.height + 5; anchors.horizontalCenter: parent.horizontalCenter; width: 62; height: 4; radius: 2; color: Theme.accent }
                }
                Rectangle {
                    width: 48; height: 89; radius: 10
                    x: 24; y: parent.height / 2 - 21
                    color: Theme.accent; border.width: 3; border.color: Theme.panel
                    Rectangle { anchors.centerIn: parent; width: 14; height: 3; radius: 2; color: Theme.accentInk; anchors.verticalCenterOffset: -35 }
                    Icon { anchors.centerIn: parent; size: 21; tint: Theme.accentInk; name: !root.apple && root.chosen ? "check" : "arrow-up-right" }
                }
            }
            ColumnLayout {
                id: info
                anchors.left: parent.left; anchors.leftMargin: 22
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 246; spacing: 10
                RowLayout {
                    Rectangle {
                        width: 8; height: 8; radius: 4
                        color: (root.apple ? workbench.iphoneConnected : root.chosen) ? Theme.accent : Theme.muted
                    }
                    Text {
                        objectName: "iphoneConnectStatus"
                        color: Theme.accent; font.pixelSize: 12; font.weight: Font.DemiBold
                        text: root.wired ? (workbench.iphoneConnected ? "USB  ·  已连接" : "USB  ·  等待连接")
                              : root.apple ? "AirPlay  ·  测试版"
                              : root.chosen ? "Android  ·  " + workbench.phoneTransport + "已连接" : "Android  ·  等待连接"
                    }
                }
                Heading {
                    font.pixelSize: 22; maximumLineCount: 2; elide: Text.ElideRight
                    text: root.apple ? (workbench.iphoneDevices.length === 1 ? workbench.iphoneDevices[0].model : "iPhone 屏幕镜像")
                          : root.chosen ? mirrorView.devices[mirrorView.selected]?.model || "Android" : root.wireless ? "无线连接手机" : "通过 USB 连接手机"
                }
                Note {
                    objectName: "iphoneConnectDetail"
                    text: root.wired ? workbench.iphoneStatus : root.apple ? "AirPlay 支持观看、标注和点击反控。" + mirrorView.airplayDescription :
                          root.chosen ? "支持鼠标操作、键盘输入和文件传输。" :
                          root.wireless ? "在同一网络下，使用手机的无线调试功能。" : mirrorView.devices.length > 1 ? "请在上方选择目标手机。" : workbench.phoneStatus
                }
                Toggle {
                    id: usbMode
                    visible: root.apple && mirrorView.usb
                    checked: true
                    text: "使用 USB 数据线"
                }
                Toggle {
                    id: requirePin
                    visible: root.apple && !root.wired
                    enabled: root.available
                    text: "要求输入配对码"
                }
                RowLayout {
                    Layout.topMargin: 5
                    enabled: root.available
                    WorkButton {
                        primary: true; iconName: "arrow-right"
                        enabled: root.apple || mirrorView.devices.length < 2 || root.chosen
                        text: root.wired ? "启动 USB 投屏" : root.apple ? "启动 AirPlay" : "启动镜像"
                        onClicked: root.wired ? mirrorView.iphoneUsb() : root.apple ? mirrorView.airplay(requirePin.checked) : mirrorView.start()
                    }
                    WorkButton {
                        visible: root.apple ? mirrorView.mac : mirrorView.devices.length < 2
                        text: root.apple ? "系统镜像" : "备用窗口"
                        onClicked: root.apple ? mirrorView.iphone() : workbench.runDevice("mirror")
                    }
                }
            }
        }
        RowLayout {
            visible: mirrorView.status !== "" || workbench.mirroring
            Note { color: Theme.ink; text: workbench.mirroring ? "备用窗口正在运行" : mirrorView.status }
            WorkButton { visible: workbench.mirroring; text: "关闭备用窗口"; onClicked: workbench.runDevice("stop-mirror") }
        }
        ColumnLayout {
            visible: (!root.apple && root.wireless)
            spacing: 8
            Heading { text: "无线调试" }
            Note { text: "首次使用填配对地址和六位配对码。配对成功后改填无线调试主页的连接地址，留空配对码再连接。" }
            RowLayout {
                Field { id: endpoint; text: mirrorView.lastAddress; Layout.fillWidth: true; placeholderText: "IP 地址:端口" }
                Field { id: pin; Layout.preferredWidth: 106; maximumLength: 6; placeholderText: "配对码"; echoMode: TextInput.Password }
                WorkButton {
                    text: pin.text ? "配对" : "连接"
                    enabled: root.available && endpoint.text !== "" && (!pin.text || pin.length === 6)
                    onClicked: { mirrorView.wireless(endpoint.text, pin.text); pin.clear() }
                }
            }
        }
        RowLayout {
            visible: !root.apple
            Heading { text: "画面质量" }
            Text { text: "最长边 · 帧率上限"; color: Theme.muted; font.pixelSize: 12 }
        }
        RowLayout {
            visible: !root.apple; spacing: 10
            Repeater {
                model: ["流畅", "均衡", "高清"]
                Basic.Button {
                    id: option
                    required property int index
                    required property string modelData
                    readonly property bool selected: mirrorView.profile === index
                    Layout.fillWidth: true; Layout.preferredWidth: 1
                    implicitHeight: 74; padding: 13
                    Accessible.name: modelData + mirrorView.profiles[index]
                    onClicked: mirrorView.profile = index
                    background: Rectangle {
                        radius: 10; color: option.hovered ? Theme.hover : Theme.panel
                        border.width: option.selected ? 2 : 1
                        border.color: option.selected || option.visualFocus ? Theme.accent : Theme.line
                    }
                    contentItem: ColumnLayout {
                        RowLayout {
                            Heading { text: option.modelData; color: option.selected ? Theme.accent : Theme.ink }
                            Icon { name: "check"; visible: option.selected; tint: Theme.accent; size: 16 }
                        }
                        Note { text: mirrorView.profiles[option.index]; font.pixelSize: 12 }
                    }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true; radius: 11; color: Theme.panel; border.color: Theme.line
            implicitHeight: tips.implicitHeight + 32
            ColumnLayout {
                id: tips
                anchors.fill: parent; anchors.margins: 16; spacing: 11
                Heading { text: root.apple ? "如何投屏" : "连接提示" }
                Repeater {
                    model: root.wired ? (mirrorView.mac ? ["连接一台 iPhone，解锁并选择信任此电脑。首次采集请允许系统相机权限。",
                        "在 iPhone 的辅助功能 → 触控里打开辅助触控，蓝牙配对「豆荚工具」。",
                        "画面出现后，点击左侧设置，核对设备再确认控制。受保护内容可能无法显示。",
                        "未检测到画面时，可关闭 USB 选项改用 AirPlay。"] : ["用数据线连接一台 iPhone，解锁并选择信任此电脑。",
                        "首次使用请安装 Microsoft Store 的「Apple Devices」并打开一次，或安装 Apple 官网 iTunes，然后允许下载采集组件和管理员驱动确认。",
                        "操控请打开辅助触控，并在蓝牙中配对这台电脑的蓝牙名称。",
                        "未检测到画面时，可关闭 USB 选项改用 AirPlay。"]) : root.apple ? [requirePin.checked ? "让 iPhone 和电脑接入同一网络，启动 AirPlay。" : "免码时同一网络的其他设备也能投屏，请仅在可信网络启动 AirPlay。", "打开 iPhone 控制中心，在「屏幕镜像」中选择「豆荚助手」" + (requirePin.checked ? "，输入电脑显示的配对码。" : "。"), "反控需打开 iPhone 辅助触控，并在蓝牙中配对" + (mirrorView.mac ? "「豆荚工具」。" : "这台电脑的蓝牙名称。"), "受保护的内容可能无法显示。"] :
                           (!root.apple && root.wireless) ? ["打开开发者选项中的「无线调试」，选择使用配对码配对。", "配对和连接的端口通常不同。连接成功后点击「启动镜像」。"] :
                           ["用支持数据传输的 USB 线连接一台 Android 手机。", "在开发者选项中打开 USB 调试，并在手机上允许这台电脑访问。", "首次启动会按需下载 ADB 和解码器，请保持电脑联网。"]
                    RowLayout {
                        required property string modelData
                        required property int index
                        spacing: 10
                        Rectangle {
                            width: 21; height: 21; radius: 11; color: Theme.accentWash
                            Text { anchors.centerIn: parent; text: index + 1; color: Theme.accent; font.pixelSize: 12 }
                        }
                        Note { text: modelData }
                    }
                }
            }
        }
        RowLayout {
            Icon { name: "settings"; size: 15; tint: Theme.muted }
            Note { text: root.apple ? "镜像组件管理" : mirrorView.components; font.pixelSize: 12 }
            WorkButton { quiet: true; text: "移除下载的组件"; enabled: root.available; onClicked: remove.open() }
        }
    }
}
