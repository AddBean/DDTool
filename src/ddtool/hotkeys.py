from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QAbstractNativeEventFilter, QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence


MODIFIER_NAMES = ("Meta", "Ctrl", "Alt", "Shift")
_SYMBOL_MAP = {
    "⌘": "Meta",
    "⌃": "Ctrl",
    "⌥": "Alt",
    "⇧": "Shift",
    "cmd": "Meta",
    "command": "Meta",
    "win": "Meta",
    "super": "Meta",
    "control": "Ctrl",
    "ctl": "Ctrl",
    "option": "Alt",
    "opt": "Alt",
}


def _token_name(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ""
    if text in _SYMBOL_MAP:
        return _SYMBOL_MAP[text]
    lowered = text.lower()
    if lowered in _SYMBOL_MAP:
        return _SYMBOL_MAP[lowered]
    if lowered in {"ctrl", "control"}:
        return "Ctrl"
    if lowered in {"alt", "option", "opt"}:
        return "Alt"
    if lowered == "shift":
        return "Shift"
    if lowered in {"meta", "cmd", "command", "win", "super"}:
        return "Meta"
    if lowered == "space":
        return "Space"
    if len(text) == 1:
        return text.upper()
    if text.upper().startswith("F") and text[1:].isdigit():
        return f"F{int(text[1:])}"
    return text[:1].upper() + text[1:].lower() if text.isalpha() else text


def normalize_hotkey(raw: str) -> str | None:
    text = (raw or "").strip()
    if not text:
        return ""
    for symbol, name in (("⌘", "Meta+"), ("⌃", "Ctrl+"), ("⌥", "Alt+"), ("⇧", "Shift+")):
        if symbol in text:
            text = text.replace(symbol, name)
    text = text.replace("++", "+").strip("+")
    parts = [_token_name(part) for part in text.replace("-", "+").split("+")]
    parts = [part for part in parts if part]
    if not parts:
        return None
    modifiers = [name for name in MODIFIER_NAMES if name in parts]
    keys = [part for part in parts if part not in MODIFIER_NAMES]
    if len(keys) != 1 or not modifiers:
        return None
    key = keys[0]
    if key in MODIFIER_NAMES:
        return None
    sequence = "+".join([*modifiers, key])
    # Ensure Qt can resolve it
    if QKeySequence(sequence).isEmpty() or QKeySequence(sequence)[0].key() == Qt.Key.Key_unknown:
        return None
    return sequence


def parse_hotkey(sequence: str) -> tuple[Qt.KeyboardModifier, int]:
    normalized = normalize_hotkey(sequence)
    if not normalized:
        raise ValueError("无效的快捷键")
    combo = QKeySequence(normalized)[0]
    key = int(combo.key())
    mods = combo.keyboardModifiers()
    if key == 0 or mods == Qt.KeyboardModifier.NoModifier:
        raise ValueError("无效的快捷键")
    return mods, key


def format_hotkey(mods: Qt.KeyboardModifier, key: int) -> str:
    names: list[str] = []
    if mods & Qt.KeyboardModifier.MetaModifier:
        names.append("Meta")
    if mods & Qt.KeyboardModifier.ControlModifier:
        names.append("Ctrl")
    if mods & Qt.KeyboardModifier.AltModifier:
        names.append("Alt")
    if mods & Qt.KeyboardModifier.ShiftModifier:
        names.append("Shift")
    key_name = QKeySequence(key).toString()
    if not key_name:
        raise ValueError("无效的按键")
    names.append(key_name)
    result = normalize_hotkey("+".join(names))
    if result is None:
        raise ValueError("无效的快捷键")
    return result


@dataclass(slots=True)
class _Binding:
    action_id: str
    sequence: str
    native_id: int


class HotkeyService(QObject):
    """Registers process-global hotkeys and emits action ids when pressed."""

    activated = Signal(str)
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._bindings: dict[str, _Binding] = {}
        self._by_native: dict[int, str] = {}
        self._next_id = 1
        self._wanted: dict[str, str] = {}
        self._paused = False
        self._backend = _create_backend(self._on_native)

    @property
    def registered(self) -> list[str]:
        return list(self._bindings)

    def check_available(self, action_id: str, sequence: str) -> None:
        existing = self._bindings.get(action_id)
        if existing and existing.sequence == sequence:
            return
        native_id = self._next_id
        self._next_id += 1
        self._backend.register(native_id, *parse_hotkey(sequence))
        self._backend.unregister(native_id)

    def set_paused(self, paused: bool) -> list[str]:
        """Temporarily release all hotkeys, e.g. while the user records a new one."""
        if paused == self._paused:
            return []
        self._paused = paused
        if paused:
            self.clear()
            return []
        return self.sync(self._wanted)

    def sync(self, bindings: dict[str, str]) -> list[str]:
        """Apply action_id -> sequence map. Returns human-readable errors."""
        self._wanted = dict(bindings)
        if self._paused:
            return []
        errors: list[str] = []
        desired: dict[str, str] = {}
        for action_id, raw in bindings.items():
            sequence = normalize_hotkey(raw) or ""
            if sequence:
                desired[action_id] = sequence
        # Detect internal duplicates
        seen: dict[str, str] = {}
        for action_id, sequence in list(desired.items()):
            owner = seen.get(sequence)
            if owner is not None:
                errors.append(f"快捷键 {sequence} 重复绑定到多个操作。")
                desired.pop(action_id, None)
                continue
            seen[sequence] = action_id

        for action_id, binding in list(self._bindings.items()):
            if desired.get(action_id) != binding.sequence:
                self._unregister(action_id)

        for action_id, sequence in desired.items():
            if action_id in self._bindings:
                continue
            try:
                self._register(action_id, sequence)
            except OSError as exc:
                errors.append(f"{sequence}：{exc}")
        return errors

    def clear(self) -> None:
        for action_id in list(self._bindings):
            self._unregister(action_id)

    def _register(self, action_id: str, sequence: str) -> None:
        native_id = self._next_id
        self._next_id += 1
        mods, key = parse_hotkey(sequence)
        self._backend.register(native_id, mods, key)
        binding = _Binding(action_id=action_id, sequence=sequence, native_id=native_id)
        self._bindings[action_id] = binding
        self._by_native[native_id] = action_id

    def _unregister(self, action_id: str) -> None:
        binding = self._bindings.pop(action_id, None)
        if binding is None:
            return
        self._by_native.pop(binding.native_id, None)
        try:
            self._backend.unregister(binding.native_id)
        except OSError:
            pass

    def _on_native(self, native_id: int) -> None:
        action_id = self._by_native.get(native_id)
        if action_id:
            self.activated.emit(action_id)


class _Backend:
    def register(self, native_id: int, mods: Qt.KeyboardModifier, key: int) -> None:
        raise NotImplementedError

    def unregister(self, native_id: int) -> None:
        raise NotImplementedError


def _create_backend(callback: Callable[[int], None]) -> _Backend:
    if sys.platform == "win32":
        return _WindowsBackend(callback)
    if sys.platform == "darwin":
        return _MacBackend(callback)
    return _NullBackend()


class _NullBackend(_Backend):
    def register(self, native_id: int, mods: Qt.KeyboardModifier, key: int) -> None:
        raise OSError("当前系统不支持全局快捷键。")

    def unregister(self, native_id: int) -> None:
        return


class _WindowsBackend(_Backend):
    def __init__(self, callback: Callable[[int], None]) -> None:
        import ctypes
        from ctypes import wintypes

        self._callback = callback
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._registered: set[int] = set()
        self._filter = _WindowsHotkeyFilter(callback)
        app = QGuiApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._filter)
        self._wintypes = wintypes

    def register(self, native_id: int, mods: Qt.KeyboardModifier, key: int) -> None:
        flags = 0x4000  # MOD_NOREPEAT
        if mods & Qt.KeyboardModifier.AltModifier:
            flags |= 0x0001
        if mods & Qt.KeyboardModifier.ControlModifier:
            flags |= 0x0002
        if mods & Qt.KeyboardModifier.ShiftModifier:
            flags |= 0x0004
        if mods & Qt.KeyboardModifier.MetaModifier:
            flags |= 0x0008
        vk = _qt_key_to_windows_vk(key)
        if not self._user32.RegisterHotKey(None, native_id, flags, vk):
            code = ctypes.get_last_error()
            if code == 1409:
                raise OSError("该组合已被其他程序或系统占用，请换一个组合。")
            raise OSError(f"Windows 注册失败（{code}）：{ctypes.FormatError(code)}")
        self._registered.add(native_id)

    def unregister(self, native_id: int) -> None:
        if native_id in self._registered:
            self._user32.UnregisterHotKey(None, native_id)
            self._registered.discard(native_id)


class _WindowsHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback: Callable[[int], None]) -> None:
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        # PySide6 passes a QByteArray, which hashes differently from bytes.
        if not is_windows_message_event(eventType):
            return False, 0
        from ctypes import wintypes

        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0312:  # WM_HOTKEY
            self._callback(int(msg.wParam))
            return True, 0
        return False, 0


def is_windows_message_event(event_type) -> bool:
    try:
        name = bytes(event_type)
    except TypeError:
        name = str(event_type).encode()
    return name in {b"windows_generic_MSG", b"windows_dispatcher_MSG"}


def qt_key_from_windows_vk(vk: int) -> int:
    """Map layout-independent Windows virtual keys back to Qt keys (e.g. Shift+1 → Key_1)."""
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return vk
    if 0x70 <= vk <= 0x87:
        return int(Qt.Key.Key_F1) + vk - 0x70
    return 0


def _qt_key_to_windows_vk(key: int) -> int:
    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        return key
    if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
        return key
    if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
        return 0x70 + (key - int(Qt.Key.Key_F1))
    mapping = {
        int(Qt.Key.Key_Space): 0x20,
        int(Qt.Key.Key_Escape): 0x1B,
        int(Qt.Key.Key_Return): 0x0D,
        int(Qt.Key.Key_Enter): 0x0D,
        int(Qt.Key.Key_Tab): 0x09,
        int(Qt.Key.Key_Backspace): 0x08,
        int(Qt.Key.Key_Delete): 0x2E,
        int(Qt.Key.Key_Insert): 0x2D,
        int(Qt.Key.Key_Home): 0x24,
        int(Qt.Key.Key_End): 0x23,
        int(Qt.Key.Key_PageUp): 0x21,
        int(Qt.Key.Key_PageDown): 0x22,
        int(Qt.Key.Key_Left): 0x25,
        int(Qt.Key.Key_Up): 0x26,
        int(Qt.Key.Key_Right): 0x27,
        int(Qt.Key.Key_Down): 0x28,
        int(Qt.Key.Key_Plus): 0xBB,
        int(Qt.Key.Key_Minus): 0xBD,
        int(Qt.Key.Key_Comma): 0xBC,
        int(Qt.Key.Key_Period): 0xBE,
        int(Qt.Key.Key_Slash): 0xBF,
        int(Qt.Key.Key_Semicolon): 0xBA,
        int(Qt.Key.Key_BracketLeft): 0xDB,
        int(Qt.Key.Key_BracketRight): 0xDD,
        int(Qt.Key.Key_Backslash): 0xDC,
        int(Qt.Key.Key_Apostrophe): 0xDE,
        int(Qt.Key.Key_QuoteLeft): 0xC0,
    }
    if key in mapping:
        return mapping[key]
    raise OSError("不支持该按键作为全局快捷键")


class _MacBackend(_Backend):
    def __init__(self, callback: Callable[[int], None]) -> None:
        import ctypes
        import ctypes.util

        carbon_path = ctypes.util.find_library("Carbon")
        if not carbon_path:
            raise OSError("无法加载 Carbon 框架")
        self._carbon = ctypes.CDLL(carbon_path)
        self._callback = callback
        self._refs: dict[int, ctypes.c_void_p] = {}
        self._handler_ref = ctypes.c_void_p()
        self._EventHandlerProcPtr = ctypes.CFUNCTYPE(
            ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
        )
        self._handler = self._EventHandlerProcPtr(self._handle)
        self._install_handler()

    def _install_handler(self) -> None:
        import ctypes

        class EventTypeSpec(ctypes.Structure):
            _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]

        GetApplicationEventTarget = self._carbon.GetApplicationEventTarget
        GetApplicationEventTarget.restype = ctypes.c_void_p
        InstallEventHandler = self._carbon.InstallEventHandler
        InstallEventHandler.argtypes = [
            ctypes.c_void_p,
            self._EventHandlerProcPtr,
            ctypes.c_uint32,
            ctypes.POINTER(EventTypeSpec),
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        InstallEventHandler.restype = ctypes.c_int
        # kEventClassKeyboard='keyb', kEventHotKeyPressed=5
        spec = EventTypeSpec(eventClass=self._four_char("keyb"), eventKind=5)
        status = InstallEventHandler(
            GetApplicationEventTarget(),
            self._handler,
            1,
            ctypes.byref(spec),
            None,
            ctypes.byref(self._handler_ref),
        )
        if status != 0:
            raise OSError(f"安装热键处理器失败（{status}）")

    def _handle(self, next_handler, event, user_data):  # noqa: ANN001
        import ctypes

        class EventHotKeyID(ctypes.Structure):
            _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]

        GetEventParameter = self._carbon.GetEventParameter
        GetEventParameter.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_void_p,
        ]
        GetEventParameter.restype = ctypes.c_int
        hotkey_id = EventHotKeyID()
        # kEventParamDirectObject='----', typeEventHotKeyID='hkid'
        status = GetEventParameter(
            event,
            self._four_char("----"),
            self._four_char("hkid"),
            None,
            ctypes.sizeof(hotkey_id),
            None,
            ctypes.byref(hotkey_id),
        )
        if status == 0:
            self._callback(int(hotkey_id.id))
        return 0

    def register(self, native_id: int, mods: Qt.KeyboardModifier, key: int) -> None:
        import ctypes

        class EventHotKeyID(ctypes.Structure):
            _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]

        RegisterEventHotKey = self._carbon.RegisterEventHotKey
        RegisterEventHotKey.argtypes = [
            ctypes.c_uint32,
            ctypes.c_uint32,
            EventHotKeyID,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        RegisterEventHotKey.restype = ctypes.c_int
        GetApplicationEventTarget = self._carbon.GetApplicationEventTarget
        GetApplicationEventTarget.restype = ctypes.c_void_p

        carbon_key = _qt_key_to_carbon(key)
        carbon_mods = 0
        if mods & Qt.KeyboardModifier.ShiftModifier:
            carbon_mods |= 1 << 9  # shiftKey
        if mods & Qt.KeyboardModifier.ControlModifier:
            carbon_mods |= 1 << 12  # controlKey
        if mods & Qt.KeyboardModifier.AltModifier:
            carbon_mods |= 1 << 11  # optionKey
        if mods & Qt.KeyboardModifier.MetaModifier:
            carbon_mods |= 1 << 8  # cmdKey

        hotkey_id = EventHotKeyID(signature=self._four_char("DDTL"), id=native_id)
        ref = ctypes.c_void_p()
        status = RegisterEventHotKey(
            carbon_key,
            carbon_mods,
            hotkey_id,
            GetApplicationEventTarget(),
            0,
            ctypes.byref(ref),
        )
        if status != 0:
            code = ctypes.get_last_error()
            if code == 1409:
                raise OSError("该组合已被其他程序或系统占用，请换一个组合。")
            raise OSError(f"Windows 注册失败（{code}）：{ctypes.FormatError(code)}")
        self._refs[native_id] = ref

    def unregister(self, native_id: int) -> None:
        import ctypes

        ref = self._refs.pop(native_id, None)
        if ref is None:
            return
        UnregisterEventHotKey = self._carbon.UnregisterEventHotKey
        UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
        UnregisterEventHotKey.restype = ctypes.c_int
        UnregisterEventHotKey(ref)

    @staticmethod
    def _four_char(code: str) -> int:
        return sum(ord(char) << (8 * (3 - index)) for index, char in enumerate(code[:4].ljust(4)))


def _qt_key_to_carbon(key: int) -> int:
    # Mapping based on HIToolbox / Events.h virtual key codes
    letter = {
        int(Qt.Key.Key_A): 0x00,
        int(Qt.Key.Key_S): 0x01,
        int(Qt.Key.Key_D): 0x02,
        int(Qt.Key.Key_F): 0x03,
        int(Qt.Key.Key_H): 0x04,
        int(Qt.Key.Key_G): 0x05,
        int(Qt.Key.Key_Z): 0x06,
        int(Qt.Key.Key_X): 0x07,
        int(Qt.Key.Key_C): 0x08,
        int(Qt.Key.Key_V): 0x09,
        int(Qt.Key.Key_B): 0x0B,
        int(Qt.Key.Key_Q): 0x0C,
        int(Qt.Key.Key_W): 0x0D,
        int(Qt.Key.Key_E): 0x0E,
        int(Qt.Key.Key_R): 0x0F,
        int(Qt.Key.Key_Y): 0x10,
        int(Qt.Key.Key_T): 0x11,
        int(Qt.Key.Key_O): 0x1F,
        int(Qt.Key.Key_U): 0x20,
        int(Qt.Key.Key_I): 0x22,
        int(Qt.Key.Key_P): 0x23,
        int(Qt.Key.Key_L): 0x25,
        int(Qt.Key.Key_J): 0x26,
        int(Qt.Key.Key_K): 0x28,
        int(Qt.Key.Key_N): 0x2D,
        int(Qt.Key.Key_M): 0x2E,
    }
    if key in letter:
        return letter[key]
    digits = {
        int(Qt.Key.Key_1): 0x12,
        int(Qt.Key.Key_2): 0x13,
        int(Qt.Key.Key_3): 0x14,
        int(Qt.Key.Key_4): 0x15,
        int(Qt.Key.Key_5): 0x17,
        int(Qt.Key.Key_6): 0x16,
        int(Qt.Key.Key_7): 0x1A,
        int(Qt.Key.Key_8): 0x1C,
        int(Qt.Key.Key_9): 0x19,
        int(Qt.Key.Key_0): 0x1D,
    }
    if key in digits:
        return digits[key]
    function = {
        int(Qt.Key.Key_F1): 0x7A,
        int(Qt.Key.Key_F2): 0x78,
        int(Qt.Key.Key_F3): 0x63,
        int(Qt.Key.Key_F4): 0x76,
        int(Qt.Key.Key_F5): 0x60,
        int(Qt.Key.Key_F6): 0x61,
        int(Qt.Key.Key_F7): 0x62,
        int(Qt.Key.Key_F8): 0x64,
        int(Qt.Key.Key_F9): 0x65,
        int(Qt.Key.Key_F10): 0x6D,
        int(Qt.Key.Key_F11): 0x67,
        int(Qt.Key.Key_F12): 0x6F,
    }
    if key in function:
        return function[key]
    extras = {
        int(Qt.Key.Key_Space): 0x31,
        int(Qt.Key.Key_Return): 0x24,
        int(Qt.Key.Key_Enter): 0x4C,
        int(Qt.Key.Key_Tab): 0x30,
        int(Qt.Key.Key_Escape): 0x35,
        int(Qt.Key.Key_Delete): 0x75,
        int(Qt.Key.Key_Backspace): 0x33,
        int(Qt.Key.Key_Left): 0x7B,
        int(Qt.Key.Key_Right): 0x7C,
        int(Qt.Key.Key_Down): 0x7D,
        int(Qt.Key.Key_Up): 0x7E,
    }
    if key in extras:
        return extras[key]
    raise OSError("不支持该按键作为全局快捷键")


class ShortcutRecorder(QObject):
    """Capture the next chord before window shortcuts and focused controls."""
    captured = Signal(str)
    invalid = Signal(str)
    progress = Signal(str)
    activeChanged = Signal(bool)

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.active = False

    def start(self) -> None:
        if not self.active:
            self.active = True
            self.activeChanged.emit(True)
            QGuiApplication.instance().installEventFilter(self)

    def stop(self) -> None:
        if self.active:
            self.active = False
            QGuiApplication.instance().removeEventFilter(self)
            self.activeChanged.emit(False)

    def eventFilter(self, receiver, event):
        kind = event.type()
        if kind == QEvent.Type.ApplicationDeactivate:
            self.stop()
        if kind == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        if kind not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.stop()
            return True
        if event.isAutoRepeat():
            return True
        mods = event.modifiers()
        modifiers = {Qt.Key_Control: Qt.ControlModifier, Qt.Key_Meta: Qt.MetaModifier,
                     Qt.Key_Shift: Qt.ShiftModifier, Qt.Key_Alt: Qt.AltModifier}
        if key in modifiers:
            flag = modifiers[key]
            mods = mods | flag if kind == QEvent.KeyPress else mods & ~flag
        elif kind == QEvent.KeyRelease or key == Qt.Key_AltGr:
            return True
        if sys.platform == "win32":
            key = qt_key_from_windows_vk(event.nativeVirtualKey()) or key
            # Some keyboard layouts and IMEs consume the modifier in the Qt event.
            if event.nativeScanCode() and hasattr(ctypes, "windll"):
                for vk, flag in ((0x11, Qt.ControlModifier), (0x10, Qt.ShiftModifier),
                                 (0x12, Qt.AltModifier), (0x5B, Qt.MetaModifier), (0x5C, Qt.MetaModifier)):
                    if ctypes.windll.user32.GetKeyState(vk) & 0x8000:
                        mods |= flag
        elif sys.platform == "darwin":
            # Qt maps the physical Command key to ControlModifier on macOS.
            ctrl, meta = Qt.ControlModifier, Qt.MetaModifier
            if bool(mods & ctrl) != bool(mods & meta):
                mods ^= ctrl | meta
        if key in modifiers:
            self.progress.emit("+".join(name for name, flag in (
                ("Meta", Qt.MetaModifier), ("Ctrl", Qt.ControlModifier),
                ("Alt", Qt.AltModifier), ("Shift", Qt.ShiftModifier)) if mods & flag))
            return True
        try:
            if sys.platform == "win32":
                _qt_key_to_windows_vk(key)
            sequence = format_hotkey(mods, key)
        except (ValueError, OSError):
            self.invalid.emit("请使用修饰键加字母、数字或功能键，例如 Ctrl+Shift+S")
            return True
        self.stop()
        self.captured.emit(sequence)
        return True
