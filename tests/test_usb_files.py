import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QImage

from ddtool.iphone_usb import IPhoneUSB, decode_frame
from ddtool.mirror_session import Session
from ddtool.mirror_view import MirrorView
from ddtool.mobile_manager import app_rows, file_rows, information


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.owner = QObject()
        self.owner._settings = Mock()
        self.owner._settings.value.return_value = 1
        self.owner.busy = False
        self.owner._submit = lambda _, work, **kw: work()
        self.view = MirrorView(self.owner)
        self.view.session = Session()
        self.view.session.serial = "phone"
        self.view.image = QImage(20, 30, QImage.Format_RGB32)
        self.manager = self.view.manager
        self.addCleanup(self.manager.close)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_iphone_input_requires_confirmation(self):
        self.view.session = IPhoneUSB()
        self.assertIn("USB", self.view.device)
        self.view.hid = Mock(active=False)
        self.view.pointer(0, .3, .4)
        self.view.hid.pointer.assert_not_called()
        self.view.hid.active = True
        self.view.pointer(0, .3, .4)
        self.view.hid.pointer.assert_called_once_with(0, .3, .4)
        self.view.stop()
        self.assertTrue(self.view.session.stop.is_set())

    def test_decode_jpeg(self):
        image = self.folder / "frame.jpg"
        self.view.image.fill(0x5533aa)
        self.assertTrue(self.view.image.save(str(image)))
        self.assertEqual(decode_frame(image.read_bytes()).size(), self.view.image.size())
        with self.assertRaises(RuntimeError):
            decode_frame(b"bad")

    @patch("ddtool.mobile_manager.command")
    def test_files_and_preview(self, cmd):
        def run(serial, op, *args):
            self.assertEqual(serial, "phone")
            if op == "pull":
                self.assertEqual(args[0], "/sdcard/Test name.txt")
                Path(args[1]).write_text("你好", encoding="utf8")
                return ""
            return ("-rw-rw---- 1 1000 1000 36 2026-01-12 12:34 Test name.txt\n"
                    "drwxrwx--- 2 1000 1000 0 2026-01-10 12:34 Folder\n")
        cmd.side_effect = run
        self.assertEqual(file_rows("phone", "/sdcard")[1]["bytes"], 36)
        self.manager.load("files")
        result = Mock()
        self.manager.previewReady.connect(result)
        self.manager.prepare("../secret", False)
        result.assert_not_called()
        self.manager.prepare("Test name.txt", False)
        result.assert_called_once_with("Test name.txt", "你好", "")
        self.manager.enter("Folder")
        self.assertEqual(self.manager.folder, "/sdcard/Folder")
        self.manager.ancestor(1)
        self.assertEqual(self.manager.folder, "/sdcard")

    @patch("ddtool.mobile_manager.command")
    def test_batch_drop_targets_current_folder(self, cmd):
        cmd.return_value = "Documents/"
        self.manager.load("files")
        self.manager.enter("Documents")
        paths = [self.folder / name for name in ("one", "two")]
        for path in paths:
            path.touch()
        self.manager.uploadMany([QUrl.fromLocalFile(str(p)) for p in paths])
        for path in paths:
            cmd.assert_any_call("phone", "push", str(path), "/sdcard/Documents/")

    @patch("ddtool.mobile_manager.command")
    def test_app_fields_and_device(self, cmd):
        cmd.return_value = ("package:/data/app/base.apk=com.example versionCode:312 installer=null uid:1001\n"
                            "DDPROCESSES\ncom.example:service")
        row = app_rows("phone", None, False)[0]
        self.assertTrue(row["running"])
        self.assertEqual(row["versionCode"], "312")
        self.manager.showSystem(True)
        cmd.reset_mock()
        self.manager.application("com.example", True)
        cmd.assert_not_called()
        cmd.return_value = "Model\n15\nMemTotal: 8388608 kB\ntemperature: 321\nro.build.version.sdk=35"
        data = {r["label"]: r["value"] for r in information("phone")}
        self.assertEqual(data["API 等级"], "35")
        self.assertEqual(data["电池温度"], "32.1 °C")
