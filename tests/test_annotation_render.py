from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import unittest

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from ddtool.annotation_render import crop, render


def frame(width=600, height=1000):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(QColor("#eeeeee"))
    return image


def mark(**changes):
    row = dict(
        number=7,
        x=0.5,
        y=0.4,
        note="向右移动",
        level=0,
        nodes=[
            dict(
                rect=[0.2, 0.35, 0.6, 0.1],
                attributes={"text": "保存", "resource-id": "app:id/save"},
            )
        ],
    )
    return dict(row, **changes)


class AnnotationRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_crop_preserves_source_pixels_and_pads_selected_node(self):
        image = frame()
        image.setPixelColor(300, 400, QColor("red"))
        row = mark(level=1)
        row["nodes"].insert(0, dict(rect=[0.49, 0.39, 0.02, 0.02]))
        detail = crop(image, row)
        self.assertTrue(150 < detail.width() < 300)
        self.assertTrue(150 < detail.height() < 300)
        left = 300 - detail.width() // 2
        top = 400 - detail.height() // 2
        self.assertEqual(detail, image.copy(left, top, detail.width(), detail.height()))

    def test_crop_prioritizes_manual_rect_and_clips_edge_point(self):
        image = frame()
        image.setPixelColor(599, 999, QColor("red"))
        for row in (mark(rect=[0.9, 0.94, 0.1, 0.06]), mark(nodes=[], x=1, y=1)):
            with self.subTest(row=row):
                detail = crop(image, row)
                self.assertTrue(60 < detail.width() < 300)
                self.assertTrue(60 < detail.height() < 300)
                self.assertEqual(
                    detail.pixelColor(detail.width() - 1, detail.height() - 1),
                    QColor("red"),
                )

    def test_worker_draws_outline_click_and_leader_to_anchor_on_a_copy(self):
        image = frame()
        row = mark(rect=[0.3, 0.35, 0.4, 0.1], anchor=[0.5, 0.2])
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(render, image, [row]).result()
        self.assertEqual(image, frame())
        self.assertEqual(result.size(), image.size())
        for x, y in [(180, 400), (300, 280), (300, 200)]:
            with self.subTest(x=x, y=y):
                self.assertNotEqual(result.pixelColor(x, y), image.pixelColor(x, y))
        self.assertEqual(result.pixelColor(120, 400), image.pixelColor(120, 400))

    def test_point_badge_anchors_to_click_not_large_auto_container(self):
        from PySide6.QtCore import QPoint, QRect, QSize
        from ddtool.annotation_render import badge_boxes

        image = frame()
        row = mark(x=0.5, y=0.5, nodes=[dict(rect=[0.0, 0.0, 1.0, 1.0], attributes={})])
        result = render(image, [row])
        # Solid dot is drawn at the click point.
        self.assertNotEqual(result.pixelColor(300, 500), image.pixelColor(300, 500))
        # Badge stays close to the click point rather than jumping to container corner.
        (box,) = badge_boxes(QRect(0, 0, 600, 1000), [(QRect(), QPoint(300, 500), None)], [QSize(56, 26)], 9)
        self.assertLess(abs(box.center().x() - 300), 120)
        self.assertLess(abs(box.center().y() - 500), 120)

    def test_selected_name_favors_text_then_description_and_hides_passwords(self):
        image = frame()

        def draw(**attrs):
            row = mark(level=1)
            row["nodes"].append(dict(row["nodes"][0], attributes=attrs))
            return render(image, [row])

        name = draw(text="内容")
        self.assertNotEqual(name, draw())
        self.assertEqual(name, draw(**{"content-desc": "内容"}))
        self.assertEqual(name, draw(text="内容", **{"content-desc": "其他"}))
        self.assertEqual(
            draw(), draw(text="secret", password="true", **{"content-desc": "hidden"})
        )
        self.assertNotEqual(render(image, [mark()]), render(image, [mark(number=27)]))

    def test_two_conflicting_labels_do_not_cover_another_target_or_each_other(self):
        image = frame()
        rows = [
            mark(number=n, y=y, rect=[0.1, y - 0.05, 0.8, 0.1], anchor=[0.5, 0.4])
            for n, y in enumerate((0.2, 0.4), 1)
        ]
        result = render(image, rows)
        self.assertEqual(result.size(), image.size())
        for y in (200, 400):
            self.assertEqual(result.pixelColor(275, y), image.pixelColor(275, y))
        # Count the two disjoint bands of dark label background, excluding thin strokes.
        bands = [
            sum(result.pixelColor(x, y).lightness() < 100 for x in range(0, 600, 5)) > 8
            for y in range(1000)
        ]
        self.assertEqual(sum(b and not a for a, b in zip(bands, bands[1:])), 2)

    def test_click_only_at_edges_and_empty_group(self):
        image = frame()
        self.assertEqual(render(image, []), image)
        for edge in (0, 1):
            result = render(
                image, [mark(x=edge, y=edge, nodes=[], anchor=[edge, edge])]
            )
            self.assertEqual(result.size(), image.size())
            self.assertNotEqual(
                result.pixelColor(edge * 599, edge * 999), image.pixelColor(0, 0)
            )

    def test_badges_stay_at_target_when_notes_move(self):
        image = frame()

        def badge(number, x):
            rendered = render(
                image,
                [mark(number=number, rect=[0.2, 0.35, 0.6, 0.1], anchor=[x, 0.12])],
            )
            # Check the ID itself, excluding the moving leader line and frame.
            return rendered.copy(123, 312, 55, 27)

        self.assertEqual(badge(7, 0.45), badge(7, 0.75))
        self.assertNotEqual(badge(7, 0.45), badge(8, 0.45))

    def test_long_note_uses_right_panel_and_renders_its_last_line(self):
        image = frame()
        note = "请把此处的标题改成能自动适应屏幕宽度的多行文字。" * 4 + "\n"
        first = render(image, [mark(note=note + "abc")])
        second = render(image, [mark(note=note + "xyz")])
        self.assertGreater(first.width(), image.width())
        self.assertEqual(first.height(), image.height())
        self.assertEqual(first.copy(image.rect()), second.copy(image.rect()))
        self.assertNotEqual(first, second)
        self.assertNotEqual(first.pixelColor(120, 400), image.pixelColor(120, 400))

    def test_unbroken_text_expands_below_landscape_without_truncation(self):
        image = frame(1000, 600)
        result = render(image, [mark(note="X" * 1500 + "\nend")])
        self.assertEqual(result.width(), image.width())
        self.assertGreater(result.height(), image.height())
        self.assertNotEqual(result, render(image, [mark(note="X" * 1500 + "\nzzz")]))

    def test_dense_group_puts_matching_numbers_on_frame_and_panel(self):
        image = frame()
        rows = [mark(number=n, y=n / 6, nodes=[]) for n in range(1, 6)]
        first = render(image, rows)
        self.assertGreater(first.width(), image.width())
        rows[-1]["number"] = 9
        second = render(image, rows)
        self.assertNotEqual(first.copy(image.rect()), second.copy(image.rect()))
        self.assertNotEqual(
            first.copy(600, 0, first.width() - 600, first.height()),
            second.copy(600, 0, second.width() - 600, second.height()),
        )

    def test_no_inline_room_keeps_click_and_moves_note_off_target(self):
        image = frame(240, 400)
        result = render(image, [mark(rect=[0, 0, 1, 1])])
        self.assertGreater(result.width(), image.width())
        self.assertNotEqual(result.pixelColor(0, 160), image.pixelColor(0, 160))


# The Windows offscreen QPA used by QML tests can render every character as
# the same missing-glyph box. Use the desktop font backend in a fresh process;
# Qt cannot switch platform plugins after QApplication has been created.
def load_tests(loader, tests, pattern):
    if sys.platform != "win32" or __name__ == "__main__":
        return tests

    def run_windows_render_suite():
        subprocess.run(
            [sys.executable, __file__, "-v"],
            env={**os.environ, "QT_QPA_PLATFORM": "windows"},
            check=True,
            timeout=60,
        )

    return unittest.TestSuite([unittest.FunctionTestCase(run_windows_render_suite)])


if __name__ == "__main__":
    unittest.main()
