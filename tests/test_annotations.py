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

    def test_migrate_filter_batch_and_keep_numbers_after_delete(self):
        import json
        parent = QObject()
        with tempfile.TemporaryDirectory() as tmp, patch("ddtool.annotations.get_config_dir", return_value=Path(tmp)):
            folder = Path(tmp) / "annotations"
            folder.mkdir()
            def legacy(key, package):
                row = dict(parse_screen(RAW, .5, .3, False), key=key, note="修改" + key,
                           level=0, package=package, image="test.png", x=.5, y=.3)
                (folder / (key + ".json")).write_text(json.dumps(row), encoding="utf8")
            legacy("a", "demo")
            legacy("b", "demo")
            legacy("c", "other")
            store = Annotations(parent)
            store.choose("demo")
            self.assertEqual(store.state["todo"], 2)
            text = store.preview([], False)
            self.assertEqual(text.count(".Main"), 1)
            self.assertIn("#001 修改a | edit", text)
            self.assertNotIn("hierarchy", text)
            self.assertNotIn("test.png", text)
            store.setStatus(["a", "b", "c"], "暂不处理")
            self.assertEqual(store.preview([], False), "")
            self.assertIn("#002", store.preview(["b"], False))
            self.assertNotIn("#001", store.preview(["b"], False))
            self.assertIn("<hierarchy>", store.preview(["a"], True))
            store.setStatus(["a"], "已解决")
            store.setStatus(["b"], "不处理")
            store.setStatus(["b"], "无效")
            store = Annotations(parent)
            self.assertEqual([r["status"] for r in store.rows], ["未处理", "不处理", "已解决"])
            store.remove("c")
            legacy("d", "demo")
            store = Annotations(parent)
            self.assertEqual([r["number"] for r in store.rows], [4, 2, 1])
            self.assertIn("#004", store.preview([], False))

    def test_ambiguous_and_missing_locators(self):
        from ddtool.annotations import locator
        raw = RAW.replace('class="Container"', 'resource-id="demo:id/list"').replace(
            'password="true" text="secret"', 'resource-id="demo.app:id/edit" text="昵称"')
        row = dict(parse_screen(raw, .5, .3, False), x=.5, y=.3, level=0, image="screen.png")
        self.assertIn("附近 昵称", locator(row))
        self.assertIn("父级 list", locator(row))
        row.update(parse_screen(RAW.replace('resource-id="demo.app:id/edit"', ''), .5, .3, False))
        self.assertIn("编辑", locator(row))
        self.assertNotIn("secret", locator(row))
        row.update(nodes=[], warning="无控件")
        self.assertIn("screen.png", locator(row))
        self.assertIn("50.0%", locator(row))
