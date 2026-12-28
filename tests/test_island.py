import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch


@unittest.skipUnless(sys.platform == "darwin", "macOS only")
class IslandTests(unittest.TestCase):
    def test_notch_uses_screen_origin_and_both_safe_regions(self):
        from ddtool.island import screen_metrics

        def area(x, width):
            return SimpleNamespace(origin=SimpleNamespace(x=x), size=SimpleNamespace(width=width))

        screen = Mock()
        screen.frame.return_value = area(-1512, 1512)
        screen.safeAreaInsets.return_value.top = 32
        screen.auxiliaryTopLeftArea.return_value = area(-1512, 663)
        screen.auxiliaryTopRightArea.return_value = area(-664, 664)
        self.assertEqual(screen_metrics(screen), (-756.5, 185, 32))
        screen.safeAreaInsets.return_value.top = 0
        self.assertEqual(screen_metrics(screen), (-756, 96, 24))

    def test_guard_uses_existing_session_and_allows_display_sleep(self):
        from ddtool.island import Island
        panel = Mock()
        bridge = panel.desktop.bridge
        bridge.powerActive = False
        Island.run(panel, "guard")
        bridge.startPower.assert_called_once_with(480, "default", True)
        bridge.powerActive = True
        Island.run(panel, "guard")
        bridge.stopPower.assert_called_once_with()

    def test_window_picker_only_raises_selected_window(self):
        from ddtool.island import Island
        app = Mock()
        app.isTerminated.return_value = False
        panel = Mock(targets=[(app, None)])
        with patch("ddtool.island.windows", return_value=[("A", 1), ("B", 2)]), \
                patch("ApplicationServices.AXUIElementSetAttributeValue"), \
                patch("ApplicationServices.AXUIElementPerformAction", return_value=0) as raise_window:
            self.assertEqual(Island.activate(panel, 0), ["A", "B"])
            app.activateWithOptions_.assert_not_called()
            self.assertEqual(Island.activate(panel, 1), [])
            raise_window.assert_called_once_with(2, "AXRaise")

    def test_zoom_without_permission_does_not_post_keys(self):
        from ddtool.island import Island
        panel = Mock()
        with patch("ApplicationServices.AXIsProcessTrusted", return_value=False), \
                patch("Quartz.CGEventPostToPid") as post:
            self.assertFalse(Island.zoom(panel, True))
            post.assert_not_called()
            panel.message.emit.assert_called_once()


class HotEdgeTests(unittest.TestCase):
    def test_trigger_uses_top_center_of_each_screen(self):
        from ddtool.island import in_hot_edge
        from PySide6.QtCore import QRect, QPoint
        screen = QRect(-1920, -250, 1920, 1080)
        self.assertTrue(in_hot_edge(screen, QPoint(-960, -250)))
        self.assertFalse(in_hot_edge(screen, QPoint(-960, -240)))
        self.assertFalse(in_hot_edge(screen, QPoint(-1900, -250)))

    def test_edges_on_offset_display_with_reserved_space(self):
        from ddtool.island import in_hot_edge, panel_origin
        from PySide6.QtCore import QRect, QPoint
        screen = QRect(-1920, -250, 1920, 1080)
        area = screen.adjusted(10, 20, -30, -40)
        for edge, point, origin in [
            ("left", QPoint(-1920, 290), (-1910, 80)),
            ("right", QPoint(-1, 290), (-330, 80)),
            ("top", QPoint(-960, -250), (-1120, -230)),
            ("bottom", QPoint(-960, 829), (-1120, 390)),
        ]:
            self.assertTrue(in_hot_edge(screen, point, edge))
            self.assertFalse(in_hot_edge(screen, screen.topLeft(), edge))
            self.assertEqual(panel_origin(area, 300, 400, edge), origin)
