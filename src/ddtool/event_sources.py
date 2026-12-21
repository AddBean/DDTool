"""Platform notifications delivered on the Qt event loop."""
import ctypes
import struct
import uuid

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication
from PySide6.QtGui import QWindow


class MacEvents:
    def __init__(self, emit):
        import AppKit as kit
        self.tokens = []
        workspace = kit.NSWorkspace.sharedWorkspace().notificationCenter()
        distributed = kit.NSDistributedNotificationCenter.defaultCenter()
        for center, names in (
            (workspace, {
                kit.NSWorkspaceWillSleepNotification: "sleep",
                kit.NSWorkspaceDidWakeNotification: "wake",
                kit.NSWorkspaceScreensDidSleepNotification: "dark",
                kit.NSWorkspaceScreensDidWakeNotification: "light",
            }),
            (distributed, {"com.apple.screenIsLocked": "lock", "com.apple.screenIsUnlocked": "unlock"}),
        ):
            for name, event in names.items():
                token = center.addObserverForName_object_queue_usingBlock_(
                    name, None, kit.NSOperationQueue.mainQueue(), lambda note, key=event: emit(key))
                self.tokens.append((center, token))

    def close(self):
        for center, token in self.tokens:
            center.removeObserver_(token)
        self.tokens.clear()


class WindowsEvents(QAbstractNativeEventFilter):
    # GUID_CONSOLE_DISPLAY_STATE, GUID_LIDSWITCH_STATE_CHANGE
    settings = {
        uuid.UUID("6fe69556-704a-47a0-8f24-c28d936fda47").bytes_le: ("dark", "light"),
        uuid.UUID("ba3e0f4d-b817-4094-a2d1-d56379e6a0f3").bytes_le: ("lid_closed", "lid_open"),
    }

    def __init__(self, emit):
        super().__init__()
        from ctypes import wintypes
        self.message_type = wintypes.MSG
        self.emit = emit
        self.states = {}
        self.window = QWindow()
        self.hwnd = wintypes.HWND(int(self.window.winId()))
        user = ctypes.windll.user32
        user.RegisterPowerSettingNotification.restype = wintypes.HANDLE
        user.RegisterDeviceNotificationW.restype = wintypes.HANDLE
        QCoreApplication.instance().installNativeEventFilter(self)
        ctypes.windll.wtsapi32.WTSRegisterSessionNotification(self.hwnd, 0)
        self.power = [user.RegisterPowerSettingNotification(self.hwnd, guid, 0) for guid in self.settings]
        # DEV_BROADCAST_DEVICEINTERFACE_W for GUID_DEVINTERFACE_USB_DEVICE
        usb = uuid.UUID("a5dcbf10-6530-11d2-901f-00c04fb951ed").bytes_le
        self.device = user.RegisterDeviceNotificationW(self.hwnd, struct.pack("<III16s4x", 32, 5, 0, usb), 0)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) != b"windows_generic_MSG":
            return False, 0
        msg = self.message_type.from_address(int(message))
        if msg.hWnd != self.hwnd.value:
            return False, 0
        event = None
        if msg.message == 0x02B1:  # WM_WTSSESSION_CHANGE
            event = {7: "lock", 8: "unlock"}.get(msg.wParam)
        elif msg.message == 0x0218:  # WM_POWERBROADCAST
            event = {4: "sleep", 18: "wake"}.get(msg.wParam)
            if msg.wParam == 0x8013 and msg.lParam:
                guid = ctypes.string_at(msg.lParam, 16)
                if guid in self.settings and ctypes.c_uint32.from_address(msg.lParam + 16).value >= 4:
                    state = bool(ctypes.c_uint32.from_address(msg.lParam + 20).value)
                    if self.states.get(guid, state) != state:
                        event = self.settings[guid][state]
                    self.states[guid] = state
        elif msg.message == 0x0219 and msg.lParam:  # WM_DEVICECHANGE
            if msg.wParam in (0x8000, 0x8004) and ctypes.c_uint32.from_address(msg.lParam + 4).value == 5:
                event = "usb_on" if msg.wParam == 0x8000 else "usb_off"
        if event:
            self.emit(event)
        return False, 0

    def close(self):
        QCoreApplication.instance().removeNativeEventFilter(self)
        ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(self.hwnd)
        for handle in self.power:
            if handle:
                ctypes.windll.user32.UnregisterPowerSettingNotification(ctypes.c_void_p(handle))
        if self.device:
            ctypes.windll.user32.UnregisterDeviceNotification(ctypes.c_void_p(self.device))
        self.window.destroy()
