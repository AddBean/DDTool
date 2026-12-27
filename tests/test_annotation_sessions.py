import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QImage

from ddtool.annotations import Annotations, parse_screen


class Sessions(unittest.TestCase):
    def setUp(self):
        self.view = QObject()
        self.view.image = QImage(320, 640, QImage.Format_RGB32)
        self.view.image.fill(0xFFFFFF)
        self.view.ready = True
        self.view.android = False
        self.view.device = "test"
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch("ddtool.annotations.get_config_dir", return_value=self.root)
        )
        self.thread = self.enterContext(patch("ddtool.annotations.threading.Thread"))
        self.store = Annotations(self.view)

    def add(self, note="向上移动"):
        self.store.begin(0.2, 0.3)
        self.store.save(note, 0)

    @patch("ddtool.annotations.time.time_ns", return_value=1800000000000000000)
    def test_ios_project_and_frame(self, _clock):
        s = self.store
        s.setProject(" 登录 ")
        s.freeze()
        self.view.image.fill(0)
        self.add()
        s.begin(0.9, 0.9)
        s.region(0.2, 0.4, 0.3, 0.4)
        s.save("缩小", 0)
        self.assertFalse(s.rows)
        self.assertEqual(len(s.state["drafts"]), 2)
        s.complete()
        self.assertFalse(s.state["frozen"])
        self.thread.assert_not_called()
        reload = Annotations(self.view)
        self.assertEqual(reload.state["project"], "登录")
        a, b = reload.rows
        self.assertEqual(a["project"], "登录")
        self.assertEqual(a["platform"], "ios")
        self.assertEqual(a["rect"], [0.2, 0.4, 0.3, 0.4])
        self.assertEqual(a["group"], b["group"])
        self.assertEqual(a["image"], b["image"])
        self.assertEqual(QImage(a["image"]).pixelColor(0, 0).name(), "#ffffff")
        self.assertNotIn("Android", reload.preview([], False))
        self.assertIn("登录", reload.preview([], False))
        reload.revise(a["key"], "改小", "补充")
        self.assertEqual(a["history"][0]["comment"], "补充")
        reload.remove(b["key"])
        self.assertTrue(Path(a["image"]).exists())
        reload.remove(a["key"])
        self.assertFalse(Path(a["image"]).exists())

    def test_quick_and_undo(self):
        s = self.store
        self.add()
        s.freeze()
        self.add("第一条")
        key = s.state["drafts"][0]["key"]
        s.moveAnchor(key, 0.3, 0.8)
        s.editDraft(key, "替换")
        s.deleteDraft(key)
        s.undo()
        self.assertEqual(s.state["drafts"][0]["note"], "替换")
        s.undo()
        self.assertEqual(s.state["drafts"][0]["anchor"], [0.3, 0.8])
        s.discard()
        self.assertFalse(s.state["frozen"])
        self.assertEqual(len(s.rows), 1)
        self.assertEqual(s.rows[0]["number"], 1)

    def test_frozen_android_uses_single_layout(self):
        self.view.android = True
        s = self.store
        s.freeze()
        self.add()
        data = parse_screen(
            'Physical size: 100x200\n<hierarchy><node package="app" bounds="[0,0][100,200]"><node bounds="[10,40][30,80]" text="按钮"/></node></hierarchy>',
            0,
            0,
            False,
        )
        s._finish(s.group, data)
        s.begin(0.7, 0.8)
        s.save("另一个", 0)
        s.complete()
        self.thread.assert_called_once()
        self.assertEqual(s.rows[-1]["nodes"][0]["label"], "按钮")
        self.assertEqual(len(s.rows[0]["nodes"]), 1)
        self.assertEqual(s.app, "app")

    def test_region_not_replaced_by_late_layout(self):
        self.view.android = True
        s = self.store
        s.begin(0.5, 0.3)
        s.region(0.2, 0.2, 0.3, 0.4)
        s.save("间距", 0)
        s._finish(
            s.last_saved,
            dict(package="app", activity="Main", nodes=[{"label": "bad"}], warning=""),
        )
        self.assertEqual(s.rows[0]["nodes"], [])
        self.assertEqual(s.rows[0]["rect"], [0.2, 0.2, 0.3, 0.4])

    def test_failed_group_save_can_retry(self):
        s = self.store
        s.freeze()
        self.add()
        self.add()
        with patch.object(s, "_write", side_effect=OSError):
            s.complete()
        self.assertEqual(len(s.state["drafts"]), 2)
        self.assertFalse(s.rows)
        s.complete()
        self.assertEqual(len(s.rows), 2)

    def test_preview_export_and_protect_original(self):
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        self.add()
        s = self.store
        key = s.last_saved
        original = Path(s.rows[0]["image"])
        before = original.read_bytes()
        self.assertTrue(s.previewImage(key, False).startswith("data:image/png;base64,"))
        out = self.root / "out.png"
        s.exportImage(key, QUrl.fromLocalFile(str(out)))
        self.assertNotEqual(out.read_bytes(), before)
        s.exportImage(key, QUrl.fromLocalFile(str(original)))
        self.assertEqual(original.read_bytes(), before)
        self.assertIsNotNone(app)

    def test_project_batch_status_and_failed_quick_retry(self):
        s = self.store
        s.setProject("产品 A")
        s.begin(0.3, 0.6)
        with patch.object(s, "_write", side_effect=OSError):
            self.assertFalse(s.save("修改", 0))
        self.assertTrue(s.current)
        self.assertTrue(s.save("修改", 0))
        s.setStatus([s.last_saved], "已解决")
        self.assertEqual(s.state["todo"], 0)

    def test_completion_before_capture_does_not_lose_layout_or_later_edits(self):
        self.view.android = True
        s = self.store
        s.freeze()
        key = s.group
        self.add("放大")
        self.add("删除")
        s.complete()
        s.remove(s.rows[0]["key"])
        s.revise(s.rows[0]["key"], "稍微放大", "")
        s._finish(
            key,
            parse_screen(
                'Physical size: 100x200\n<hierarchy><node package="app" bounds="[0,0][100,200]" text="编辑"/></hierarchy>',
                0,
                0,
                False,
            ),
        )
        (saved,) = Annotations(self.view).rows
        self.assertEqual(saved["note"], "稍微放大")
        self.assertEqual(saved["nodes"][0]["label"], "编辑")
        self.assertEqual(s.app, "app")

    def test_compact_prompt_has_one_reference_per_frame_not_local_paths(self):
        s = self.store
        s.freeze()
        self.add("移动")
        self.add("增大")
        s.complete()
        text = s.preview([], False)
        self.assertEqual(text.count("annotation action=get"), 1)
        self.assertEqual(text.count("20.0%"), 2)
        self.assertNotIn(str(self.root), text)
        self.assertIn("annotation action=get", s.preview([], True))

    def test_concurrent_feedback_keeps_mcp_note(self):
        s = self.store
        self.add("old")
        row = s.rows[0]
        s.edit(row, "待验证", "new", "", "MCP")
        self.assertTrue(s.revise(row["key"], "old", "反馈", "old"))
        self.assertEqual(row["note"], "new")
        self.assertFalse(s.revise(row["key"], "other", "", "old"))
        self.assertEqual(row["note"], "new")
        self.assertEqual(row["history"][-1]["comment"], "反馈")

    def test_both_prompts_request_status_only_for_finished_items(self):
        self.add("调大")
        self.add("调小")
        for full in (False, True):
            text = self.store.preview([self.store.last_saved], full)
            for part in (
                "annotation",
                "action=update",
                "params.numbers",
                "待验证",
                "params.comment",
                "未完成",
                "#002",
            ):
                self.assertIn(part, text)
            self.assertNotIn("#001", text)
            self.assertTrue(all(row["status"] == "未处理" for row in self.store.rows))

    def test_android_project_tracks_package_and_override(self):
        self.store.setProject("iPhone 项目")
        self.view.android = True
        s = self.store

        def save(package, name):
            s.begin(0.3, 0.2)
            s._finish(
                s.current,
                dict(
                    package=package, appName=name, activity="", nodes=[], warning="位置"
                ),
            )
            s.save("调整", 0)
            return s.rows[0]["project"]

        self.assertEqual(save("demo.a", "应用 A"), "应用 A")
        s.setProject("我的项目")
        self.assertEqual(save("demo.b", "应用 B"), "应用 B")
        self.assertEqual(save("demo.a", "应用 A"), "我的项目")
        s.setProject("")
        self.assertEqual(save("demo.a", "应用 A"), "应用 A")
        self.assertEqual(save("demo.c", ""), "demo.c")
        s.freeze()
        self.add()
        self.add()
        s._finish(
            s.group,
            dict(
                package="demo.b",
                appName="应用 B",
                activity="",
                nodes=[],
                warning="位置",
            ),
        )
        s.complete()
        self.assertEqual([r["project"] for r in s.rows[:2]], ["应用 B"] * 2)

    def test_app_labels_include_long_names_and_system_apps(self):
        from ddtool.annotation_projects import parse_labels

        raw = (
            "[server] INFO: List of apps:\r\n * 设置       com.android.settings\r\n - 登录 Demo    demo.app\r\n - "
            + "A" * 31
            + "\r\n                                 demo.long\r\n"
        )
        self.assertEqual(
            parse_labels(raw),
            {
                "com.android.settings": "设置",
                "demo.app": "登录 Demo",
                "demo.long": "A" * 31,
            },
        )

    def test_label_cache_and_stale_foreground(self):
        from ddtool.annotation_projects import AppLabels

        labels = AppLabels("phone", "/data/local/tmp/ddtool-test.jar")
        with patch(
            "ddtool.annotation_projects.command", return_value=" - 豆荚工具    app.demo"
        ) as command:
            self.assertEqual(labels.lookup("app.demo"), "豆荚工具")
            self.assertEqual(labels.lookup("app.other"), "")
            command.assert_called_once()
        self.view.android = True
        s = self.store
        s._probe = labels
        generation = s._generation
        s.begin(0.1, 0.2)
        s._finish(
            s.current,
            dict(
                package="app.demo",
                appName="豆荚工具",
                nodes=[],
                activity="",
                warning="位置",
            ),
        )
        s._on_detected(labels, "app.old", "旧页面", generation)
        self.assertEqual(s.state["project"], "豆荚工具")
        s.save("加宽", 0)
        s.setProject("豆荚项目")
        s = Annotations(self.view)
        s._select_package("app.demo", "豆荚工具")
        self.assertEqual(s.state["project"], "豆荚项目")
        self.assertEqual(s.rows[0]["project"], "豆荚工具")

    def test_dense_badges_avoid_each_other(self):
        self.store.freeze()
        for _ in range(5):
            self.add()
        positions = self.store.badgePositions(320, 640)
        self.assertEqual(len(set(tuple(p) for p in positions)), 5)
