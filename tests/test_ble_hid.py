import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject
from PySide6.QtGui import QImage

from ddtool.airplay import AirPlay
from ddtool.ble_hid import HidControl, abs_coord, char_stroke, keyboard_report, mouse_report, relative_report
from ddtool.mirror_view import MirrorView


class BleHidTests(unittest.TestCase):
    def test_absolute_mouse_report(self):
        self.assertEqual(abs_coord(-1), 0)
        self.assertEqual(abs_coord(2), 32767)
        self.assertEqual(mouse_report(1, 0, 1), bytes((1, 0, 0, 0xFF, 0x7F)))
        self.assertEqual(relative_report(1, wheel=-3), bytes((1, 0, 0, 0xFD)))
        self.assertEqual(keyboard_report(2, (0x04,)), bytes((2, 0, 4, 0, 0, 0, 0, 0)))
        self.assertEqual(char_stroke("A"), (0x04, True))
        self.assertEqual(char_stroke("中"), None)

    def test_control_maps_click_and_text_to_backend(self):
        backend = Mock()
        control = HidControl()
        with patch("ddtool.ble_hid._backend", return_value=backend):
            self.assertTrue(control.start())
        control.pointer(0, 0.25, 0.75)
        control.pointer(1, 0.25, 0.75)
        control.type_text("a")
        control.key(0x01000004)
        reports = [call.args for call in backend.send.call_args_list]
        self.assertEqual(reports[0], (2, mouse_report(1, 0.25, 0.75)))
        self.assertEqual(reports[1], (3, relative_report(1)))
        self.assertEqual(reports[2], (2, mouse_report(0, 0.25, 0.75)))
        self.assertEqual(reports[3], (3, relative_report(0)))
        self.assertEqual(reports[4], (1, keyboard_report(0, (0x04,))))
        self.assertEqual(reports[5], (1, keyboard_report()))
        self.assertEqual(reports[6], (1, keyboard_report(0, (0x28,))))
        control.stop()
        backend.stop.assert_called()

    def test_airplay_pointer_uses_hid_when_ready(self):
        owner = QObject()
        owner._settings = Mock()
        owner._settings.value.return_value = 1
        owner.busy = False
        view = MirrorView(owner)
        view.session = AirPlay(False)
        view.image = QImage(20, 40, QImage.Format_RGB888)
        view.hid.ready = True
        view.hid.pointer = Mock()
        view.hid.home = Mock()
        view.hid.type_text = Mock()
        self.assertTrue(view.controllable)
        view.pointer(0, 0.2, 0.8)
        view.hid.pointer.assert_called_once_with(0, 0.2, 0.8)
        view.key(3)
        view.hid.home.assert_called_once()
        view.typeText("Hi")
        view.hid.type_text.assert_called_once_with("Hi")
        view.session = None
        self.assertFalse(view.controllable)
