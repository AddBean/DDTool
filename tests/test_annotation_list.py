import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ddtool.annotations import Annotations
from ddtool.tray_app import _dispose_window


class AnnotationListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("ddtool.annotations.get_config_dir", return_value=self.root))
        self.view = QObject()
        self.view.ready, self.view.android, self.view.device = True, False, "test"
        self.view.image = QImage(320, 640, QImage.Format_RGB32)
        self.view.image.fill(0xffffff)
        self.store = Annotations(self.view)
        self.store.begin(.5, .5)
        self.store.save("separate", 0)
        self.store.freeze()
        for i in (1, 2):
            self.store.begin(.5, .3 * i)
            self.store.save(f"note {i}", 0)
        self.store.complete()
        self.store.setStatus([self.store.rows[0]["key"]], "已解决")

        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda errors: self.warnings.extend(e.toString() for e in errors))
        self.engine.rootContext().setContextProperty("notes", self.store)
        qml = Path(__file__).resolve().parents[1] / "src/ddtool/qml/Test.qml"
        self.engine.clearComponentCache()
        self.engine.loadData(b"""import QtQuick
            Window {
                visible: true; width: 900; height: 700
                AnnotationList { id: history; objectName: "history"; store: notes }
                Component.onCompleted: history.open()
            }""", QUrl.fromLocalFile(str(qml)))
        self.window, = self.engine.rootObjects()
        self.assertIsInstance(self.window, QQuickWindow)
        self.addCleanup(_dispose_window, self.engine, self.window)
        QTest.qWait(30)

    def items(self):
        def walk(item):
            if item.isVisible():
                if item.objectName():
                    yield item.objectName(), item
                for child in item.childItems():
                    yield from walk(child)
        return dict(walk(self.window.contentItem()))

    def click(self, name):
        items = self.items()
        self.assertIn(name, items.keys())
        items[name].click()
        self.app.processEvents()

    def test_one_thumbnail_per_visible_group_and_image_actions(self):
        self.click("markScreenshot0")
        view = self.items()["markImageView"]
        zoom = self.items()["markZoomIn"]
        for _ in range(100):
            if zoom.isEnabled():
                break
            QTest.qWait(10)
        self.click("markZoomIn")
        self.assertGreater(view.property("contentHeight"), view.height())
        self.click("markOriginal")
        self.assertTrue(self.items()["markOriginal"].property("primary"))
        with patch("ddtool.annotations.QGuiApplication.clipboard") as clipboard:
            self.click("markCopyImage")
            copied, = clipboard.return_value.setImage.call_args.args
        self.assertNotEqual(copied.convertToFormat(self.view.image.format()), self.view.image)
        save = self.window.findChild(QObject, "markExportImage")
        out = self.root / "demo.png"
        save.setProperty("selectedFile", QUrl.fromLocalFile(str(out)))
        save.accepted.emit()
        self.assertEqual(QImage(str(out)).convertToFormat(copied.format()), copied)
        self.click("markImageBack")
        self.click("markFilter" + str(len(self.store.state["statuses"])))
        self.assertEqual({n for n in self.items() if n.startswith("markScreenshot")},
                         {"markScreenshot0", "markScreenshot2"})
        self.assertFalse(self.warnings)

    def test_tiny_detached_mirror_at_screen_edge(self):
        history = self.window.findChild(QObject, "history")
        history.close()
        self.window.setGeometry(0, 0, 150, 320)
        QTest.qWait(30)
        history.open()
        QTest.qWait(30)
        popup = self.window.findChild(QObject, "markCopy").window()
        self.assertTrue(popup.screen().availableGeometry().contains(popup.geometry()))
        self.assertGreater(popup.width(), self.window.width())
        self.assertFalse(self.warnings)

    def test_feedback_does_not_revert_a_newer_note(self):
        self.click("markMore0")
        self.click("markEdit0")
        row = self.store.rows[1]
        self.store.edit(row, row["status"], "newer", "", "MCP")
        self.items()["markFeedback"].setProperty("text", "checked")
        self.click("markRevise")
        self.assertEqual(row["note"], "newer")
        self.assertEqual(row["history"][-1]["comment"], "checked")
        self.assertNotIn("markNote", self.items())
        self.assertFalse(self.warnings)

    def test_conflicting_note_keeps_draft_and_shows_error(self):
        self.click("markMore0")
        self.click("markEdit0")
        self.items()["markNote"].setProperty("text", "local draft")
        row = self.store.rows[1]
        self.store.edit(row, row["status"], "newer", "", "MCP")
        self.click("markRevise")
        self.assertEqual(row["note"], "newer")
        self.assertEqual(self.items()["markNote"].property("text"), "local draft")
        self.assertEqual(self.items()["markRevisionError"].property("text"), self.store.state["message"])
        self.assertFalse(self.warnings)

    def test_edit_in_narrow_window(self):
        self.window.resize(300, 530)
        QTest.qWait(30)
        self.click("markMore0")
        self.click("markEdit0")
        form = self.items()
        self.assertEqual(form["markNote"].property("text"), "note 1")
        self.assertFalse(form["markRevise"].isEnabled())
        form["markFeedback"].setProperty("text", "feedback")
        self.assertTrue(form["markRevise"].isEnabled())
        form["markNote"].setProperty("text", "revised")
        with patch.object(self.store, "_write", side_effect=OSError):
            self.click("markRevise")
        self.assertEqual(self.items()["markRevisionError"].property("text"), self.store.state["message"])
        self.assertEqual(self.items()["markFeedback"].property("text"), "feedback")
        self.click("markRevise")
        self.assertNotIn("markNote", self.items())
        row = self.store.rows[1]
        self.assertEqual(row["note"], "revised")
        self.assertEqual(row["history"][-1]["comment"], "feedback")
        self.assertFalse(self.warnings)

    def test_filter_and_group_scope(self):
        self.click("markFilter3")
        self.assertFalse(self.items()["markAutoFix"].isEnabled())
        self.assertFalse(self.items()["markCopy"].isEnabled())
        self.click("markFilter6")
        self.click("markGroup0")
        history = self.window.findChild(QObject, "history")
        self.assertEqual(history.property("total"), 2)
        self.click("markFold0")
        QTest.qWait(30)
        self.assertNotIn("markStatus0", self.items())
        self.assertEqual(history.property("total"), 2)
        self.click("markCopy")
        self.click("markPreview")
        self.assertTrue(history.property("previewing"))
        self.assertFalse(self.warnings)

    def test_install_pins_device_and_saves_preference(self):
        self.view.android = True
        for row in self.store.rows:
            row["platform"] = "android"
        self.store.setProjectDir(str(self.root))
        agents = [dict(name="Codex", installed=True, path="/demo/codex")]
        with patch("ddtool.annotations.detect_agents", return_value=agents), \
                patch("ddtool.annotations.launch_agent_in_terminal") as launch:
            self.click("markAutoFix")
            self.assertFalse(self.items()["markInstall"].property("checked"))
            self.click("markInstall")
            self.view.device = "other"
            self.click("markAutoFixConfirm")
            launch.assert_not_called()
            self.view.device = "test"
            self.click("markAutoFixConfirm")
            launch.assert_called_once()
            self.assertIn("adb -s test install", launch.call_args.args[-1].read_text(encoding="utf-8"))
            self.assertIn(self.store.app, Annotations(self.view).install_projects)
        self.assertFalse(self.warnings)

    def test_tap_badge_outside_filter_locates_row(self):
        from PySide6.QtCore import QPointF, Qt
        hidden = self.store.rows[0]["key"]
        badge = next(r for r in self.store.markedPreview(hidden)["hotspots"] if r["key"] == hidden)
        self.click("markScreenshot0")
        QTest.qWait(60)
        picture = self.items()["markPicture"]
        size = picture.property("sourceSize")
        point = picture.mapToScene(QPointF(
            (badge["x"] + badge["w"]/2) * picture.width()/size.width(),
            (badge["y"] + badge["h"]/2) * picture.height()/size.height()))
        QTest.mouseClick(self.window, Qt.LeftButton, pos=point.toPoint())
        QTest.qWait(30)
        history = self.window.findChild(QObject, "history")
        self.assertEqual(history.property("locatedKey"), hidden)
        self.assertEqual(history.property("filterIndex"), len(self.store.state["statuses"]))
        self.assertFalse(self.warnings)
