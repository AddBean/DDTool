"""Stable configuration keys shared by the editors and event sources."""

GROUPS = {
    "应用与系统": {
        "exit": "应用退出前", "lock": "锁屏", "unlock": "解锁电脑",
        "sleep": "进入睡眠", "wake": "睡眠唤醒", "dark": "屏幕熄灭", "light": "屏幕点亮",
        "idle": "空闲 5 分钟", "active": "恢复操作",
    },
    "网络": {
        "online": "连接网络", "offline": "断开网络", "switch": "网络切换",
        "wifi_on": "连接 Wi-Fi", "wifi_off": "断开 Wi-Fi",
        "lan_on": "接入有线网络", "lan_off": "断开有线网络",
        "vpn_on": "VPN 连接", "vpn_off": "VPN 断开",
    },
    "电源": {
        "ac": "接入电源", "battery": "断开电源", "saving": "进入省电模式", "normal": "退出省电模式",
        "lid_closed": "合上盖子", "lid_open": "打开盖子",
    },
    "设备": {
        "usb_on": "USB 接入", "usb_off": "USB 拔出", "adb_on": "ADB 连接", "adb_off": "ADB 断开",
        "display_on": "显示器接入", "display_off": "显示器断开",
    },
}
LABELS = {key: label for group in GROUPS.values() for key, label in group.items()}


def normalize(values):
    if not isinstance(values, (tuple, list)):
        return ()
    return tuple(key for key in LABELS if key in values)
