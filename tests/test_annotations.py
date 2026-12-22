from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject
from PySide6.QtGui import QImage

from ddtool.annotations import Annotations, parse_screen, prompt

FOCUS = "  mCurrentFocus=Window{abc u0 demo.app/.Main}\n"
RAW = FOCUS + """Physical size: 1080x2400
Override size: 100x200
Physical density: 320
<hierarchy><node package="demo.app" bounds="[0,0][100,200]" class="Container">
<node bounds="[10,40][90,80]" resource-id="demo.app:id/edit" text="编辑"/>
<node bounds="[10,90][90,120]" password="true" text="secret"/>
</node></hierarchy>
""" + FOCUS


class AnnotationTest(unittest.TestCase):
    def test_selection_and_privacy(self):
        data = parse_screen(RAW, .5, .3, False)
        self.assertEqual(data["activity"], ".Main")
        self.assertEqual(data["size"], [100, 200])
        self.assertEqual([n["label"] for n in data["nodes"]], ["demo.app:id/edit", "Container"])
        self.assertNotIn("secret", data["xml"])
        self.assertEqual(parse_screen(RAW, .5, .3, True)["size"], [200, 100])

    def test_focus_changed_and_missing_tree(self):
        for raw in (RAW + FOCUS.replace(".Main", ".Other"), FOCUS):
            data = parse_screen(raw, .5, .3, False)
            self.assertFalse(data["nodes"])
            self.assertTrue(data["warning"])
            self.assertNotIn("xml", data)

    @patch("ddtool.annotations.threading.Thread")
    def test_fast_save_cancel_persistence_and_isolation(self, thread):
        parent = QObject()
        parent.image = QImage(100, 200, QImage.Format_RGB32)
        parent.image.fill(0)
        parent.ready = parent.android = True
        parent.device = "phone"
        with tempfile.TemporaryDirectory() as tmp, patch("ddtool.annotations.get_config_dir", return_value=Path(tmp)):
            store = Annotations(parent)
            data = parse_screen(RAW, .5, .3, False)
            store.begin(.5, .3)
            key = store.current
            store.cancel()
            store._finish(key, data)
            self.assertFalse(store.rows)
            store.begin(.5, .3)
            first = store.current
            store.save("放大", 0)
            self.assertTrue(store.state["busy"])
            self.assertEqual(Annotations(parent).rows[0]["note"], "放大")
            store.begin(.5, .3)
            store._finish(store.current, dict(data, package="other"))
            store.save("改颜色", 1)
            store._finish(first, data)
            self.assertEqual(store.app, "other")
            store = Annotations(parent)
            store.choose("demo.app")
            self.assertEqual(len(store.state["rows"]), 1)
            row = store.rows[-1]
            self.assertEqual(prompt([row, row]).count("<hierarchy>"), 1)
            self.assertTrue(Path(row["image"]).exists())
            store.remove(first)
            self.assertFalse(Path(row["image"]).exists())
            self.assertEqual(len(Annotations(parent).rows), 1)
            store.begin(.5, .3)
            store.invalidate()
            store.save("修改", 0)
            store._finish(store.last_saved, data.copy())
            self.assertNotIn("xml", store.rows[0])
