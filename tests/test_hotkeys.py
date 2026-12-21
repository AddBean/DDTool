from __future__ import annotations

import unittest
import sys
from unittest.mock import patch

from PySide6.QtCore import QByteArray, Qt

from ddtool.hotkeys import (
    HotkeyService, format_hotkey, is_windows_message_event, normalize_hotkey, parse_hotkey, qt_key_from_windows_vk,
)


class HotkeyParseTests(unittest.TestCase):
    def test_normalize_accepts_common_aliases(self) -> None:
        self.assertEqual(normalize_hotkey("ctrl+shift+s"), "Ctrl+Shift+S")
        self.assertEqual(normalize_hotkey("⌘⇧1"), "Meta+Shift+1")
        self.assertEqual(normalize_hotkey("Cmd+Alt+Space"), "Meta+Alt+Space")
        self.assertEqual(normalize_hotkey(""), "")

    def test_reject_modifier_only_or_plain_letter(self) -> None:
        self.assertIsNone(normalize_hotkey("Ctrl"))
        self.assertIsNone(normalize_hotkey("A"))
        self.assertIsNone(normalize_hotkey("Ctrl+Shift"))

    def test_parse_round_trip(self) -> None:
        sequence = "Ctrl+Alt+F12"
        mods, key = parse_hotkey(sequence)
        self.assertEqual(format_hotkey(mods, key), sequence)

    def test_windows_event_type_accepts_qbytearray(self) -> None:
        self.assertTrue(is_windows_message_event(QByteArray(b"windows_generic_MSG")))
        self.assertTrue(is_windows_message_event(b"windows_dispatcher_MSG"))
        self.assertFalse(is_windows_message_event(QByteArray(b"xcb_generic_event_t")))

    def test_windows_virtual_key_recovers_shifted_digits(self) -> None:
        self.assertEqual(qt_key_from_windows_vk(0x31), int(Qt.Key.Key_1))
        self.assertEqual(qt_key_from_windows_vk(0x53), int(Qt.Key.Key_S))
        self.assertEqual(qt_key_from_windows_vk(0x7B), int(Qt.Key.Key_F12))
        self.assertEqual(qt_key_from_windows_vk(0xBA), 0)


class HotkeyServiceTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows RegisterHotKey integration")
    def test_register_pause_and_restore_real_windows_hotkey(self):
        service = HotkeyService()
        self.addCleanup(service.clear)
        chord = "Ctrl+Alt+Shift+F8"
        service.check_available("action", chord)
        self.assertEqual(service.sync({"action": chord}), [])
        self.assertEqual(service.set_paused(True), [])
        self.assertEqual(service.set_paused(False), [])

    def test_pause_releases_and_resume_restores_bindings(self) -> None:
        backend = _FakeBackend()
        with patch("ddtool.hotkeys._create_backend", return_value=backend):
            service = HotkeyService()
        self.assertEqual(service.sync({"a": "Ctrl+Shift+S"}), [])
        self.assertEqual(len(backend.active), 1)
        service.sync({"a": "Ctrl+Shift+S"})
        self.assertEqual(backend.registrations, 1)
        service.set_paused(True)
        self.assertEqual(backend.active, set())
        service.sync({"a": "Ctrl+Shift+D"})
        self.assertEqual(backend.active, set())
        service.set_paused(False)
        self.assertEqual(len(backend.active), 1)


class _FakeBackend:
    def __init__(self) -> None:
        self.active: set[int] = set()
        self.registrations = 0

    def register(self, native_id, mods, key) -> None:
        self.active.add(native_id)
        self.registrations += 1

    def unregister(self, native_id) -> None:
        self.active.discard(native_id)


if __name__ == "__main__":
    unittest.main()
