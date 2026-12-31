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

    def test_dock_and_menu_bar_edges_on_secondary_display(self):
        from PySide6.QtCore import QPoint, QRect
        from ddtool.island import on_screen_edge

        screen = Mock()
        screen.geometry.return_value = QRect(-1920, -250, 1920, 1080)
        screen.availableGeometry.return_value = QRect(-1850, -217, 1780, 960)
        for side, point in [
            ("top", QPoint(-960, -217)), ("bottom", QPoint(-960, 742)),
            ("left", QPoint(-1850, 262)), ("right", QPoint(-71, 262)),
        ]:
            with self.subTest(side=side):
                self.assertTrue(on_screen_edge(screen, point, side))
                self.assertFalse(on_screen_edge(screen, QPoint(-960, 262), side))

    def test_guard_uses_existing_session_and_keeps_display_awake(self):
        from ddtool.island import Island
        panel = Mock()
        bridge = panel.desktop.bridge
        bridge.powerActive = False
        Island.run(panel, "guard")
        bridge.startPower.assert_called_once_with(480, "default", False)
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

    def test_top_and_bottom_stay_centered_even_with_trigger_anchor(self):
        from ddtool.island import panel_origin
        from PySide6.QtCore import QRect
        area = QRect(0, 33, 1512, 858)
        width, height = 632, 314
        centered = area.left() + (area.width() - width) // 2
        self.assertEqual(panel_origin(area, width, height, "top", anchor=40)[0], centered)
        self.assertEqual(panel_origin(area, width, height, "bottom", anchor=1400)[0], centered)
        self.assertEqual(panel_origin(area, width, height, "top")[0], centered)


@unittest.skipUnless(sys.platform == "darwin", "macOS only")
class IslandLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _walk(self, window, name):
        pending = [window.contentItem()]
        while pending:
            item = pending.pop()
            if item.objectName() == name:
                return item
            pending.extend(item.childItems())
        self.fail(f"Missing menu control: {name}")

    def test_mac_edge_polling_after_notch_and_reentry(self):
        import tempfile
        from pathlib import Path
        from PySide6.QtCore import QEvent, QPoint
        from ddtool.island import Island
        from ddtool.workbench import Workbench

        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in ("config", "quick_actions", "workbench"):
            self.enterContext(patch(f"ddtool.{module}.get_config_dir", return_value=directory))
        bridge = Workbench()
        menu = Island(SimpleNamespace(app=self.app, bridge=bridge, _rebuild_menu=Mock()))
        try:
            screen = self.app.primaryScreen()
            with patch("ddtool.island.QCursor") as cursor:
                for area in (screen.geometry(), screen.availableGeometry()):
                    x, y = area.center().toTuple()
                    for edge, point in [
                        ("top", QPoint(x, area.top())), ("bottom", QPoint(x, area.bottom())),
                        ("left", QPoint(area.left(), y)), ("right", QPoint(area.right(), y)),
                    ]:
                        with self.subTest(edge=edge, area=area):
                            bridge.setIslandEdge("notch")
                            bridge.setIslandEdge(edge)
                            self.assertTrue(menu.poll.isActive())
                            for _ in range(2):
                                cursor.pos.return_value = point
                                menu.edge()
                                self.assertFalse(menu.panel.isVisible())
                                menu.edge()
                                self.assertTrue(menu.panel.isVisible())
                                cursor.pos.return_value = menu.panel.geometry().center()
                                menu.edge()
                                menu.panel.dismiss()
        finally:
            menu.close()
            self.app.sendPostedEvents(menu.engine, QEvent.DeferredDelete)
            menu.deleteLater()
            self.app.sendPostedEvents(menu, QEvent.DeferredDelete)
            bridge.close()

    def test_mac_top_menu_centers_under_notch_without_border(self):
        import tempfile
        from pathlib import Path
        from PySide6.QtCore import QEvent, QPoint
        from PySide6.QtTest import QTest
        from ddtool.island import Island
        from ddtool.workbench import Workbench

        directory = Path(tempfile.mkdtemp())
        with patch("ddtool.config.get_config_dir", return_value=directory), \
                patch("ddtool.quick_actions.get_config_dir", return_value=directory), \
                patch("ddtool.workbench.get_config_dir", return_value=directory):
            bridge = Workbench()
            desktop = SimpleNamespace(app=self.app, bridge=bridge, _rebuild_menu=Mock(),
                                      _run_tool=Mock(), show=Mock(), _icon=Mock())
            menu = Island(desktop)
            try:
                bridge.setIslandEdge("top")
                QTest.qWait(80)
                screen = self.app.primaryScreen()
                area = screen.geometry()
                menu.show_edge(screen, QPoint(area.center().x(), area.top()))
                menu.poll.stop()
                QTest.qWait(280)
                window = menu.panel
                self.assertTrue(window.property("opened"))
                self.assertEqual(window.y(), area.top())
                self.assertAlmostEqual(window.x() + window.width() / 2, area.center().x(), delta=1)
                from PySide6.QtCore import QPointF
                tab = self._walk(window, "island-tab-0")
                self.assertGreaterEqual(round(tab.mapToScene(QPointF()).y()), window.safeAreaMargins().top())
                shell = self._walk(window, "islandShell")
                from PySide6.QtQml import QQmlProperty
                self.assertEqual(QQmlProperty(shell, "border.width").read(), 0)
                window.setProperty("page", 3)
                window.setProperty("searching", True)
                QTest.qWait(80)
                field = self._walk(window, "islandSearchField")
                self.assertGreaterEqual(field.property("height"), 36)
                self.assertGreaterEqual(field.property("radius"), 16)
                window.dismiss()
            finally:
                menu.close()
                bridge.close()
                self.app.sendPostedEvents(menu.engine, QEvent.DeferredDelete)
                menu.deleteLater()
                self.app.sendPostedEvents(menu, QEvent.DeferredDelete)
