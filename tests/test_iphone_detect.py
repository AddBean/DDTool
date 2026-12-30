import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication


MAC_IOREG = """
+-o Root  <class IORegistryEntry>
  +-o iPhone@01100000  <class IOUSBHostDevice>
      "USB Product Name" = "iPhone"
      "USB Serial Number" = "00008030-001A2B3C"
      "idVendor" = 1452
      "idProduct" = 4776
  +-o Keyboard@01100000  <class IOUSBHostDevice>
      "USB Product Name" = "Apple Keyboard"
      "idVendor" = 1452
      "idProduct" = 610
  +-o USB2.0 Hub@01100000  <class IOUSBHostDevice>
      "USB Product Name" = "USB2.0 Hub"
      "idVendor" = 1452
"""


class IPhoneDetectTests(unittest.TestCase):
    def test_mac_ioreg_lists_iphone_and_skips_other_apple_usb(self):
        from ddtool.iphone_usb import parse_mac_usb
        rows = parse_mac_usb(MAC_IOREG)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model"], "iPhone")
        self.assertEqual(rows[0]["key"], "00008030-001A2B3C")
        self.assertIn("2B3C", rows[0]["label"])
        self.assertNotIn("00008030-001A2B3C", rows[0]["label"])

    def test_windows_instance_ids_become_device_rows(self):
        from ddtool.iphone_usb import windows_iphone_rows
        rows = windows_iphone_rows([r"USB\VID_05AC&PID_12A8\00008030-001A2B3C"])
        self.assertEqual(rows[0]["key"], r"USB\VID_05AC&PID_12A8\00008030-001A2B3C")
        self.assertEqual(rows[0]["model"], "iPhone")
        self.assertIn("2B3C", rows[0]["label"])

    def test_status_asks_for_one_unlocked_phone(self):
        from ddtool.iphone_usb import iphone_status
        self.assertIn("未检测到", iphone_status([])[0])
        self.assertFalse(iphone_status([])[1])
        message, connected = iphone_status([{"model": "iPhone", "label": "iPhone · ***2B3C"}])
        self.assertTrue(connected)
        self.assertIn("已连接", message)
        self.assertIn("只连接一台", iphone_status([{"model": "iPhone"}, {"model": "iPad"}])[0])
        self.assertFalse(iphone_status([{"model": "iPhone"}, {"model": "iPad"}])[1])


class IPhoneWorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import tempfile
        from pathlib import Path
        from ddtool.workbench import Workbench
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("ddtool.config.get_config_dir", return_value=self.directory))
        self.enterContext(patch("ddtool.quick_actions.get_config_dir", return_value=self.directory))
        self.enterContext(patch("ddtool.workbench.get_config_dir", return_value=self.directory))
        self.bridge = Workbench()
        self.addCleanup(self.bridge.close)

    def _wait(self, predicate, timeout=5):
        import time
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            self.app.processEvents()
            time.sleep(0.01)
        self.fail("iPhone 检测未完成")

    def test_check_iphone_updates_connection_status(self):
        rows = [{"key": "phone", "label": "iPhone · ***2B3C", "model": "iPhone"}]
        with patch("ddtool.iphone_usb.list_iphones", return_value=rows):
            self.bridge.checkIPhone()
            self._wait(lambda: self.bridge.iphoneConnected)
        self.assertEqual(self.bridge.iphoneDevices, rows)
        self.assertIn("已连接", self.bridge.iphoneStatus)

    def test_check_iphone_clears_status_when_unplugged(self):
        self.bridge._iphone_result("iPhone · 已连接", True, [{"key": "phone"}])
        with patch("ddtool.iphone_usb.list_iphones", return_value=[]):
            self.bridge.checkIPhone()
            self._wait(lambda: not self.bridge.iphoneConnected and "未检测到" in self.bridge.iphoneStatus)
        self.assertEqual(self.bridge.iphoneDevices, [])

    def test_iphone_tab_shows_connected_device_without_starting_mirror(self):
        import os
        from pathlib import Path
        from PySide6.QtCore import QUrl
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtTest import QTest
        from ddtool.tray_app import _dispose_window

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        rows = [{"key": "phone", "label": "iPhone · ***2B3C", "model": "iPhone"}]
        self.bridge._iphone_result("iPhone · 已连接", True, rows)
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
        engine.rootContext().setContextProperty("workbench", self.bridge)
        engine.rootContext().setContextProperty("mirrorView", self.bridge.mirror_view)
        qml = Path(__file__).resolve().parents[1] / "src/ddtool/qml/Test.qml"
        with patch("ddtool.iphone_usb.list_iphones", return_value=rows), \
             patch.object(self.bridge, "checkPhone"):
            engine.loadData(
                b"import QtQuick\nWindow { visible: true; width: 900; height: 700;"
                b" MirrorConnect { apple: true; anchors.fill: parent } }",
                QUrl.fromLocalFile(str(qml)),
            )
            self.assertTrue(engine.rootObjects(), warnings)
            window = engine.rootObjects()[0]
            self.addCleanup(_dispose_window, engine, window)
            QTest.qWait(40)

            def find(name):
                pending = [window.contentItem()]
                while pending:
                    item = pending.pop()
                    if item.objectName() == name:
                        return item
                    pending.extend(item.childItems())
                self.fail(name)

            self.assertIn("已连接", find("iphoneConnectStatus").property("text"))
            self.assertIn("已连接", find("iphoneConnectDetail").property("text"))
            self.assertFalse(self.bridge.mirror_view.active)

            self.bridge._iphone_result("未检测到 iPhone。请用数据线连接、解锁并信任这台电脑。", False, [])
            connect = find("mirrorConnect")
            connect.setProperty("apple", False)
            connect.setProperty("apple", True)
            self._wait(lambda: self.bridge.iphoneConnected)
            QTest.qWait(40)
            self.assertIn("已连接", find("iphoneConnectStatus").property("text"))
