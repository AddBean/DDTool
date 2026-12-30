"""Exercise real mirror input without a connected phone."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from ddtool.tray_app import Workbench, _dispose_window


class MirrorAnnotationInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in ("config", "quick_actions", "workbench", "annotations"):
            self.enterContext(
                patch(f"ddtool.{module}.get_config_dir", return_value=folder)
            )
        self.bridge = Workbench()
        self.addCleanup(self.bridge.close)
        view = self.bridge.mirror_view
        self.store = view.annotations
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(
            lambda errors: self.warnings.extend(e.toString() for e in errors)
        )
        view.image = QImage(360, 680, QImage.Format_RGB32)
        view.image.fill(0xFFFFFF)
        from ddtool.airplay import AirPlay

        view.session = AirPlay(False)
        self.addCleanup(setattr, view, "session", None)
        for k, v in dict(
            workbench=self.bridge,
            mirrorView=view,
            mobile=view.manager,
            gestures=view.gestures,
        ).items():
            self.engine.rootContext().setContextProperty(k, v)
        qml = Path(__file__).resolve().parents[1] / "src/ddtool/qml/Test.qml"
        self.engine.clearComponentCache()
        self.engine.loadData(
            b"import QtQuick\nWindow { visible: true; width: 800; height: 640; MirrorPage { anchors.fill: parent } }",
            QUrl.fromLocalFile(str(qml)),
        )
        (self.window,) = self.engine.rootObjects()
        self.addCleanup(_dispose_window, self.engine, self.window)
        self.assertTrue(QTest.qWaitForWindowExposed(self.window))
        self.window.contentItem().ensurePolished()

    def item(self, name):
        def walk(item):
            if item.isVisible():
                if item.objectName() == name:
                    return item
                for child in item.childItems():
                    found = walk(child)
                    if found is not None:
                        return found

        found = walk(self.window.contentItem())
        self.assertIsNotNone(found, name)
        return found

    def mark(self, drag=False):
        surface = self.item("mirrorScreen")
        point = surface.mapToScene(
            QPointF(surface.width() * 0.3, surface.height() * 0.4)
        ).toPoint()
        QTest.mousePress(self.window, Qt.RightButton, pos=point)
        if drag:
            point += QPointF(60, 80).toPoint()
            QTest.mouseMove(self.window, point)
        QTest.mouseRelease(self.window, Qt.RightButton, pos=point)
        self.app.processEvents()
        self.item("annotationNote").setProperty("text", "修改按钮")
        QTest.keyClick(self.window, Qt.Key_Return)
        self.app.processEvents()

    def check_android_preview_uses_one_secondary_panel(self):
        from ddtool.mirror_session import Session
        view = self.bridge.mirror_view
        original_session = view.session
        view.session = Session()
        with patch.object(self.bridge, "_checking", True):
            view.changed.emit()
            self.app.processEvents()
            page = self.item("mirrorPage")
            self.item("mode-macro").click()
            self.assertTrue(page.property("macro"))
            self.item("mode-extras").click()
            self.assertFalse(page.property("macro"))
            self.assertTrue(page.property("extras"))
            self.item("mode-preview").click()
            self.assertFalse(page.property("extras"))
            self.assertTrue(self.item("mirrorScreen").isVisible())
            self.assertFalse(self.warnings)

        view.session = original_session
        view.changed.emit()
        self.app.processEvents()

    def check_preview_panels_toggle_without_losing_screen(self):
        page = self.item("mirrorPage")
        width = self.item("mirrorScreen").parentItem().width()
        self.item("mode-extras").click()
        surface = self.item("mirrorScreen").parentItem()
        for _ in range(100):
            if surface.width() < width:
                break
            QTest.qWait(20)
        self.assertTrue(page.property("extras"))
        self.assertLess(self.item("mirrorScreen").parentItem().width(), width)
        self.item("markEnter").click()
        self.assertTrue(page.property("marking"))
        self.assertFalse(page.property("extras"))
        self.item("markEnter").click()
        for _ in range(100):
            if surface.width() == width:
                break
            QTest.qWait(20)
        self.assertFalse(page.property("marking"))
        self.assertEqual(self.item("mirrorScreen").parentItem().width(), width)
        self.assertFalse(self.warnings)

    def test_preview_and_airplay_annotation_lifecycle(self):
        # Switch sources in one engine, matching the desktop application's lifecycle.
        with self.subTest("Android panels"):
            self.check_android_preview_uses_one_secondary_panel()
        with self.subTest("AirPlay panels"):
            self.check_preview_panels_toggle_without_losing_screen()
        entry = self.item("markEnter")
        QTest.mouseClick(self.window, Qt.LeftButton, pos=entry.mapToScene(entry.boundingRect().center()).toPoint())
        self.app.processEvents()
        self.assertIn("实时", self.item("markMode").property("text"))
        self.mark()
        self.assertEqual(len(self.store.rows), 1)
        self.assertTrue(self.item("markCopyAI").isEnabled())
        with patch("ddtool.annotations.QGuiApplication.clipboard") as clipboard:
            self.item("markCopyLatest").click()
            (copied,) = clipboard.return_value.setImage.call_args.args
            original = self.bridge.mirror_view.image
            self.assertNotEqual(copied.convertToFormat(original.format()), original)
        self.item("markFreeze").click()
        self.app.processEvents()
        self.assertIn("冻结", self.item("markMode").property("text"))
        self.assertFalse(self.item("markFinish").isEnabled())
        self.item("markCancel").click()
        self.app.processEvents()
        self.assertTrue(self.item("mirrorPage").property("marking"))
        self.item("markFreeze").click()
        self.app.processEvents()
        self.mark(True)
        self.assertTrue(self.item("markFinish").isEnabled())
        self.assertIn("rect", self.store.drafts[0])
        self.mark()
        self.assertEqual(len(self.store.drafts), 2)
        self.item("mirrorPage").setProperty("hideMarks", True)
        self.app.processEvents()
        self.assertEqual(self.item("fixedMark0").property("text"), "#002")
        self.assertEqual(self.item("fixedMark1").property("text"), "#003")
        self.item("mirrorPage").setProperty("hideMarks", False)
        QTest.keyClick(self.window, Qt.Key_Z, Qt.ControlModifier)
        self.app.processEvents()
        self.assertEqual(len(self.store.drafts), 1)
        self.item("markFinish").click()
        self.app.processEvents()
        self.assertEqual(len(self.store.rows), 2)
        self.assertFalse(self.store.group)
        self.assertFalse(self.warnings)

        # Keep a single engine and mirror session, as in the desktop app.
        self.check_float_and_rotation()
        self.check_frozen_capture()
        self.check_disconnect()

    def check_float_and_rotation(self):
        from PySide6.QtCore import QObject

        self.store.freeze()
        self.app.processEvents()
        view = self.bridge.mirror_view
        view._receive(QImage(680, 360, QImage.Format_RGB32))
        view._refresh()
        page = self.item("mirrorPage")
        page.setProperty("detached", True)
        main = self.window
        self.window = main.findChild(QObject, "mirrorPopup")
        QTest.qWait(40)
        self.assertEqual(self.item("mirrorScreen").image.width(), 360)
        self.mark(True)
        self.store.complete()
        self.app.processEvents()
        self.assertEqual(self.item("mirrorScreen").image.width(), 680)
        self.assertIn("rect", self.store.rows[0])
        page.setProperty("detached", False)
        self.window = main
        main.requestActivate()
        self.assertTrue(QTest.qWaitForWindowActive(main))
        self.assertFalse(self.warnings)

    def check_disconnect(self):
        before = len(self.store.rows)
        self.mark()
        self.assertEqual(len(self.store.drafts), 1)
        with patch("ddtool.mirror_view.QGuiApplication.clipboard") as clipboard:
            self.bridge.mirror_view.screenshot()
            (marked,) = clipboard.return_value.setImage.call_args.args
            self.assertNotEqual(
                marked.convertToFormat(self.store.frozen.format()), self.store.frozen
            )
        self.bridge.mirror_view._done("停止")
        self.assertEqual(len(self.store.rows), before + 1)
        self.assertFalse(self.store.group)
        self.assertFalse(self.warnings)

    def check_frozen_capture(self):
        view = self.bridge.mirror_view
        self.store.freeze()
        view.image = QImage(128, 128, QImage.Format_RGB32)
        view.image.fill(0)
        path = self.store.folder.parent / "capture.png"
        view.saveScreenshot(QUrl.fromLocalFile(str(path)))
        self.assertEqual(QImage(str(path)).width(), 680)
        with patch("ddtool.mirror_view.QGuiApplication.clipboard") as clipboard:
            view.screenshot()
            self.assertEqual(
                clipboard.return_value.setImage.call_args.args[0].width(), 680
            )
