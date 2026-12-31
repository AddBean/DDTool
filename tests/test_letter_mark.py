from __future__ import annotations

import os
import unittest
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtWidgets import QApplication


class LetterMarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])
        cls.qml_dir = Path(__file__).resolve().parents[1] / "src/ddtool/qml"

    def setUp(self) -> None:
        self.engines = []
        self.items = []

    def tearDown(self) -> None:
        for item in self.items:
            item.deleteLater()
        for engine in self.engines:
            engine.deleteLater()
        self.app.processEvents()

    def mark(self, name: str, tone_key: str = ""):
        engine = QQmlApplicationEngine()
        engine.addImportPath(str(self.qml_dir))
        component = QQmlComponent(engine, QUrl.fromLocalFile(str(self.qml_dir / "LetterMark.qml")))
        self.assertEqual(component.status(), QQmlComponent.Status.Ready, component.errorString())
        item = component.create()
        self.assertIsNotNone(item, component.errorString())
        item.setProperty("name", name)
        item.setProperty("toneKey", tone_key or name)
        self.engines.append(engine)
        self.engines.append(component)
        self.items.append(item)
        return item

    def test_chinese_uses_first_character_and_english_uses_two_letters(self):
        self.assertEqual(self.mark("快捷截屏").property("label"), "快")
        self.assertEqual(self.mark("防睡眠").property("label"), "防")
        self.assertEqual(self.mark("Finder").property("label"), "FI")
        self.assertEqual(self.mark("powershell").property("label"), "PO")
        self.assertEqual(self.mark("IP 查询").property("label"), "IP")
        self.assertEqual(self.mark("A").property("label"), "A")
        self.assertEqual(self.mark("  ").property("label"), "?")

    def test_same_command_keeps_stable_tone(self):
        first = self.mark("快捷截屏", "preset-phone-screenshot")
        second = self.mark("截屏", "preset-phone-screenshot")
        other = self.mark("防睡眠", "preset-keep-awake")
        self.assertEqual(first.property("toneIndex"), second.property("toneIndex"))
        self.assertGreaterEqual(first.property("toneIndex"), 0)
        self.assertLess(first.property("toneIndex"), 8)
        self.assertIsNotNone(other.property("toneIndex"))
