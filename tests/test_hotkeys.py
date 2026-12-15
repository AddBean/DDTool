from __future__ import annotations

import unittest

from ddtool.hotkeys import format_hotkey, normalize_hotkey, parse_hotkey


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


if __name__ == "__main__":
    unittest.main()
