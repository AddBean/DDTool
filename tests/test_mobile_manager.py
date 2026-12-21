import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QImage

from ddtool.mirror_session import Session
from ddtool.mirror_view import MirrorView
from ddtool.mobile_manager import devices, entries, information, packages


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.owner = QObject()
        self.owner._settings = Mock()
        self.owner._settings.value.return_value = 1
        self.owner.busy = False
        self.owner._submit = lambda _, work, **kw: work()
        self.view = MirrorView(self.owner)
        self.view.session = Session()
        self.view.session.serial = "one"
        self.view.image = QImage(20, 40, QImage.Format_RGB888)
        self.manager = self.view.manager

    def test_switch_targets_selected_device_and_resets_data(self):
        rows = devices([["one", "device"], ["bad", "offline"], ["two", "device", "model:Phone_2"]])
        self.view.updateDevices(rows)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["model"], "Phone 2")
        self.view.selectDevice(1)
        self.assertTrue(self.view.session.stop.is_set())
        with patch.object(self.view, "_launch") as launch:
            self.view._done("停止")
            self.assertEqual(launch.call_args.args[0].serial, "two")
        self.manager._apply(0, [{"label": "stale"}], "/sdcard/x", "old")
        self.assertEqual(self.manager.rows, [])
        self.assertEqual(self.manager.folder, "/sdcard")

    @patch("ddtool.mobile_manager.command")
    def test_app_actions_restricted_to_list_and_serial(self, cmd):
        cmd.return_value = "package:com.example.demo\npackage:bad;input"
        self.assertEqual(packages("one"), [{"label": "com.example.demo"}])
        self.manager.load("apps")
        cmd.reset_mock()
        self.manager.application("bad;input", True)
        cmd.assert_not_called()
        self.manager.application("com.example.demo", True)
        cmd.assert_any_call("one", "shell", "pm uninstall --user 0 com.example.demo")
        cmd.return_value = "com.example.demo/.Main\ncom.example.demo/.Extra"
        self.manager.application("com.example.demo", False)
        cmd.assert_any_call("one", "shell", "am start --user 0 -n com.example.demo/.Main")

    @patch("ddtool.mobile_manager.command")
    def test_folder_boundaries_and_quoting(self, cmd):
        cmd.return_value = "file name\n../\nPictures/\n bad name"
        items = entries("one", "/sdcard/with spaces")
        cmd.assert_called_with("one", "shell", "ls -1p '/sdcard/with spaces/'")
        self.assertEqual([item["label"] for item in items], ["Pictures", " bad name", "file name"])
        self.manager.load("files")
        self.manager.enter("Pictures")
        self.assertEqual(self.manager.folder, "/sdcard/Pictures")
        self.manager.enter("..")
        self.manager.enter("..")
        self.assertEqual(self.manager.folder, "/sdcard")
        cmd.reset_mock()
        self.manager.download("../bad", QUrl.fromLocalFile("/tmp/unused"))
        cmd.assert_not_called()

    @patch("ddtool.mobile_manager.command")
    def test_device_data(self, cmd):
        cmd.return_value = ("Phone\n15\n  level: 61\n/dev/dm-1 2097152 1048576 1048576 50% /data\n"
                            "5: wlan0 inet 192.168.1.5/24")
        result = [row["value"] for row in information("one")]
        self.assertIn("61%", result)
        self.assertIn("可用 1.0 / 2.0 GiB", result)
        self.assertIn("192.168.1.5", result[-1])

    def test_replay_interrupt_releases_pointer_and_disconnect_clears(self):
        macro = self.view.gestures
        with patch.object(macro, "timer"):
            macro.begin()
            self.view.pointer(0, .5, .5)
            self.view.pointer(2, .4, .4)
            self.view.pointer(1, .4, .4)
            macro.stop()
            self.assertEqual(macro.count, 1)
            macro.play(11)
            self.assertEqual(macro.state, "idle")
            macro.play(2)
            self.assertEqual(macro.state, "playing")
            macro.stop()
            queue = self.view.session.commands
            self.assertEqual([queue.get_nowait()[1] for _ in range(5)], [0, 2, 1, 0, 1])
            self.view._done("停止")
            self.assertEqual(macro.events, [])
