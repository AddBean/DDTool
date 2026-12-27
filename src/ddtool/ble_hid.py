"""Bluetooth HID reports for iPhone control. AirPlay stays video-only."""
from __future__ import annotations

import sys
import threading

HID_NAME = "豆荚工具"
ABS_MAX = 32767
INPUT_IDS = (1, 2, 3, 4)

# Keyboard first so iOS treats the device as a hardware keyboard.
# Absolute pointer places AssistiveTouch; iOS ignores its buttons, so clicks
# go through the relative mouse. Payloads omit the report ID.
REPORT_MAP = bytes([
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, 0x01, 0x05, 0x07, 0x19, 0xE0,
    0x29, 0xE7, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x95, 0x01, 0x75, 0x08, 0x81, 0x01, 0x95, 0x06, 0x75, 0x08, 0x15, 0x00,
    0x25, 0x65, 0x05, 0x07, 0x19, 0x00, 0x29, 0x65, 0x81, 0x00, 0xC0,
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x85, 0x02, 0x09, 0x01, 0xA1, 0x00,
    0x05, 0x09, 0x19, 0x01, 0x29, 0x03, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01,
    0x95, 0x03, 0x81, 0x02, 0x95, 0x01, 0x75, 0x05, 0x81, 0x01, 0x05, 0x01,
    0x09, 0x30, 0x09, 0x31, 0x16, 0x00, 0x00, 0x26, 0xFF, 0x7F, 0x75, 0x10,
    0x95, 0x02, 0x81, 0x02, 0xC0, 0xC0,
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x85, 0x03, 0x09, 0x01, 0xA1, 0x00,
    0x05, 0x09, 0x19, 0x01, 0x29, 0x03, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01,
    0x95, 0x03, 0x81, 0x02, 0x95, 0x01, 0x75, 0x05, 0x81, 0x01, 0x05, 0x01,
    0x09, 0x30, 0x09, 0x31, 0x09, 0x38, 0x15, 0x81, 0x25, 0x7F, 0x75, 0x08,
    0x95, 0x03, 0x81, 0x06, 0xC0, 0xC0,
    0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01, 0x85, 0x04, 0x15, 0x00, 0x26, 0xFF,
    0x03, 0x19, 0x00, 0x2A, 0xFF, 0x03, 0x75, 0x10, 0x95, 0x01, 0x81, 0x00,
    0xC0,
])

_KEYS = {
    **{chr(ord("a") + i): 0x04 + i for i in range(26)},
    **{str(i): 0x1E + (i - 1) % 10 for i in range(10)},
    "\n": 0x28, "\r": 0x28, "\b": 0x2A, "\t": 0x2B, " ": 0x2C, "-": 0x2D,
    "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31, ";": 0x33, "'": 0x34,
    "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38,
}
_SHIFT = {
    **{chr(ord("A") + i): (0x04 + i, True) for i in range(26)},
    "!": (0x1E, True), "@": (0x1F, True), "#": (0x20, True), "$": (0x21, True),
    "%": (0x22, True), "^": (0x23, True), "&": (0x24, True), "*": (0x25, True),
    "(": (0x26, True), ")": (0x27, True), "_": (0x2D, True), "+": (0x2E, True),
    "{": (0x2F, True), "}": (0x30, True), "|": (0x31, True), ":": (0x33, True),
    '"': (0x34, True), "~": (0x35, True), "<": (0x36, True), ">": (0x37, True),
    "?": (0x38, True),
}
_QT_KEYS = {
    0x01000000: 0x29,  # Escape
    0x01000001: 0x2B,  # Tab
    0x01000003: 0x2A,  # Backspace
    0x01000004: 0x28,  # Return
    0x01000005: 0x28,  # Enter
    0x01000007: 0x4C,  # Delete
    0x01000010: 0x4A,  # Home
    0x01000011: 0x4D,  # End
    0x01000012: 0x50,  # Left
    0x01000013: 0x4F,  # Right
    0x01000014: 0x52,  # Up
    0x01000015: 0x51,  # Down
    0x01000016: 0x4B,  # PageUp
    0x01000017: 0x4E,  # PageDown
}


def clamp01(value):
    return 0.0 if value < 0 else 1.0 if value > 1 else float(value)


def abs_coord(value):
    return int(round(clamp01(value) * ABS_MAX))


def mouse_report(buttons, x, y):
    px, py = abs_coord(x), abs_coord(y)
    return bytes((buttons & 7, px & 0xFF, px >> 8, py & 0xFF, py >> 8))


def relative_report(buttons=0, dx=0, dy=0, wheel=0):
    def axis(value):
        return max(-127, min(127, int(value))) & 0xFF
    return bytes((buttons & 7, axis(dx), axis(dy), axis(wheel)))


def keyboard_report(modifier=0, keys=()):
    payload = [modifier & 0xFF, 0]
    payload.extend(list(keys)[:6])
    payload.extend([0] * (8 - len(payload)))
    return bytes(payload)


def consumer_report(usage=0):
    return bytes((usage & 0xFF, usage >> 8))


def char_stroke(char):
    if char in _SHIFT:
        return _SHIFT[char]
    if char in _KEYS:
        return _KEYS[char], False
    lower = char.lower()
    if lower in _KEYS:
        return _KEYS[lower], char.isupper()
    return None


def neutral_reports():
    return {1: keyboard_report(), 2: mouse_report(0, .5, .5),
            3: relative_report(), 4: consumer_report()}


class HidTarget:
    """Pin one complete HID subscriber until the user restarts control."""
    def __init__(self, on_state):
        self.on_state = on_state
        self.target = None
        self.clients = {}
        self.cache = neutral_reports()
        self.epoch = 0

    def update_clients(self, subscriptions):
        # A phone subscribes separately to each report. Never mix clients.
        if self.target is None:
            self.target = next((key for key, reports in subscriptions.items()
                                if {1, 2, 3} <= reports.keys()), None)
        clients = subscriptions.get(self.target, {})
        if not {1, 2, 3} <= clients.keys():
            if self.clients:
                self.reset()
                self.on_state(False, "蓝牙已断开，等待原设备重连")
            return
        previous = self.clients
        self.clients = clients
        if not previous:
            self.on_state(True, "蓝牙设备 " + self.target[-8:])

    def release_inputs(self):
        for rid, payload in neutral_reports().items():
            if rid in self.clients:
                self.send(rid, payload)

    def reset(self):
        self.epoch += 1
        self.clients = {}
        self.cache = neutral_reports()


class HidControl:
    def __init__(self):
        self._lock = threading.RLock()
        self._backend = None
        self._report = None
        self.ready = self.connected = self.confirmed = False
        self.message = ""
        self._buttons = 0

    def start(self, report=None):
        self.stop()
        self._report = report
        self.message = "正在启动蓝牙反控…"
        try:
            def state(connected, message=""):
                with self._lock:
                    if self._backend is backend:
                        self._on_state(connected, message)
            backend = _backend(state)
            self._backend = backend
            self.ready = True
            backend.start()
        except Exception as exc:
            self.stop()
            self.message = str(exc) or "无法启动蓝牙反控"
            if report:
                report(self.message)
            return False
        if report:
            report(self.message)
        return True

    def stop(self):
        with self._lock:
            backend, self._backend = self._backend, None
            self.ready = self.connected = self.confirmed = False
            self._buttons = 0
            self._report = None
        if backend:
            backend.stop()

    def confirm(self):
        with self._lock:
            if self.connected and not self.confirmed:
                if self._backend:
                    self._backend.release_inputs()
                self.confirmed = True

    @property
    def active(self):
        return self.ready and self.connected and self.confirmed

    def pointer(self, action, x, y):
        with self._lock:
            if not self.active or (action == 2 and not self._buttons):
                return
            self._buttons = 0 if action == 1 else 1
            self._send(2, mouse_report(self._buttons, x, y))
            if action != 2:
                self._send(3, relative_report(self._buttons))

    def wheel(self, delta):
        if not self.active or not delta:
            return
        steps = 1 if delta > 0 else -1
        self._send(3, relative_report(self._buttons, wheel=steps))
        self._send(3, relative_report(self._buttons))

    def home(self):
        if not self.active:
            return
        if self._backend and 4 in self._backend.clients:
            self._send(4, consumer_report(0x0223))
            self._send(4, consumer_report())
            return
        self.pointer(0, 0.5, 0.97)
        for y in (0.90, 0.80, 0.70, 0.58):
            self.pointer(2, 0.5, y)
        self.pointer(1, 0.5, 0.58)

    def key(self, code):
        usage = _QT_KEYS.get(int(code))
        if usage:
            self._tap(usage)

    def type_text(self, text):
        if not self.active or not text:
            return
        text = text.replace("\r\n", "\n")
        if len(text) > 512:
            return "一次最多输入 512 个字符，未发送"
        strokes = [char_stroke(char) for char in text]
        if None in strokes:
            return "包含不支持的字符，整段未发送。中文请切换手机拼音输入法后输入拼音"
        for usage, shift in strokes:
            self._tap(usage, 0x02 if shift else 0)
        return ""

    def _tap(self, usage, modifier=0):
        self._send(1, keyboard_report(modifier, (usage,)))
        self._send(1, keyboard_report())

    def _send(self, report_id, payload):
        with self._lock:
            if self.active and self._backend:
                self._backend.send(report_id, payload)

    def _on_state(self, connected, message=""):
        self.connected = bool(connected)
        if not connected:
            self.confirmed = False
            self._buttons = 0
        self.message = message or ("已连接反控" if connected else "蓝牙已断开")
        if self._report:
            self._report(self.message)


def pair_hint():
    if sys.platform == "win32":
        try:
            from ddtool.ble_hid_windows import radio_name
            name = radio_name()
        except Exception:
            name = "这台电脑"
        return f"请打开 iPhone 辅助触控，并在蓝牙中配对「{name}」"
    return f"请打开 iPhone 辅助触控，并在蓝牙中配对「{HID_NAME}」"


def _backend(on_state):
    if sys.platform == "darwin":
        from ddtool.ble_hid_macos import MacHid
        return MacHid(on_state)
    if sys.platform == "win32":
        from ddtool.ble_hid_windows import WinHid
        return WinHid(on_state)
    raise RuntimeError("当前系统不支持蓝牙反控")
