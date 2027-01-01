from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QByteArray, QUrl
from PySide6.QtWidgets import QApplication

from ddtool.shell_shortcuts import Activation, ShortcutConfig, entry_token
from ddtool.workbench import Workbench


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        # Each test creates fresh context objects for the same QML files.
        cls.enterClassContext(patch.dict(os.environ, QML_DISABLE_DISK_CACHE="1"))
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        stack = self.enterContext(ExitStack())
        self.directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for module in ("config", "quick_actions", "workbench"):
            stack.enter_context(patch(f"ddtool.{module}.get_config_dir", return_value=self.directory))
        self.bridge = Workbench()
        self.addCleanup(self.bridge.close)

    def test_shutdown_plan_calendar_and_validation(self):
        from ddtool.shutdown_plan import ShutdownPlan
        friday = datetime(2026, 1, 2, 23, 30)
        for mode, day in [("once", 3), ("daily", 3), ("weekdays", 5), ("weekend", 3),
                          ("5", 9), ("7", 4)]:
            plan = ShutdownPlan.create(mode, "23:30", friday)
            self.assertEqual(datetime.fromtimestamp(plan.due), friday.replace(day=day))
            self.assertEqual(bool(plan.repeat), mode != "once")
        for mode, value in [("timer", "0"), ("timer", "43201"), ("daily", "24:00"), ("8", "12:30")]:
            with self.assertRaises(ValueError):
                ShutdownPlan.create(mode, value, friday)

    @patch("ddtool.workbench.request_shutdown")
    @patch("ddtool.workbench.datetime")
    def test_shutdown_restore_cancel_and_skip_missed(self, clock, request):
        now = datetime(2026, 1, 2, 13)
        clock.now.return_value = now
        bridge = self.bridge
        self.assertEqual(bridge.scheduleShutdown("timer", "90"), "")
        bridge._restore_shutdown()
        self.assertEqual(bridge.shutdownCountdown, "01:30:00")
        self.assertTrue(bridge.scheduleShutdown("timer", "0"))
        clock.now.return_value = now.replace(hour=14, minute=30)
        bridge._tick_shutdown()
        bridge._tick_shutdown()
        request.assert_called_once_with()
        self.assertFalse(bridge.shutdownActive)
        bridge.scheduleShutdown("daily", "15:00")
        clock.now.return_value = now.replace(hour=15)
        bridge._tick_shutdown()
        self.assertEqual(request.call_count, 2)
        self.assertEqual(bridge.shutdownCountdown, "24:00:00")
        clock.now.return_value = now.replace(day=3, hour=16)
        bridge._tick_shutdown()
        self.assertEqual(bridge.shutdownCountdown, "23:00:00")
        bridge.cancelShutdown()
        bridge._restore_shutdown()
        self.assertFalse(bridge.shutdownActive)
        bridge.scheduleShutdown("timer", "1")
        clock.now.return_value = now.replace(day=4)
        bridge._restore_shutdown()
        self.assertFalse(bridge.shutdownActive)
        self.assertEqual(request.call_count, 2)

    def test_shutdown_menu_opens_editor_without_arming(self):
        from PySide6.QtCore import QObject
        from PySide6.QtTest import QTest
        from ddtool.tray_app import Desktop, build_window, _dispose_window
        from types import SimpleNamespace

        warnings = []
        engine, window = build_window(self.bridge, warnings)
        self.addCleanup(_dispose_window, engine, window)
        desktop = SimpleNamespace(bridge=self.bridge, show=lambda key: window.setProperty("page", key))
        window.show()
        Desktop._run_tool(desktop, "shutdown")
        QTest.qWait(50)
        self.assertTrue(window.findChild(QObject, "shutdownSettings").property("visible"))
        self.assertFalse(self.bridge.shutdownActive)
        self.assertEqual(warnings, [])

    def test_mirror_quality_persists_and_applies_to_new_sessions(self):
        from ddtool.mirror_session import Session
        view = self.bridge.mirror_view
        self.assertEqual(view.profile, 1)
        for index, caps in enumerate(((960, 24), (1280, 30), (1920, 30))):
            view.profile = index
            with patch.object(view, "_launch") as launch:
                view.start()
                session = launch.call_args.args[0]
                self.assertEqual((session.max_size, session.max_fps), caps)
        view.profile = -1
        self.assertEqual(view.profile, 2)
        self.assertEqual(self.bridge._settings.value("mirror/profile", type=int), 2)
        view.session = Session()
        view.profile = 0
        self.assertEqual(view.profile, 2)

    def test_mirror_live_controls_and_stats(self):
        from PySide6.QtGui import QImage
        from ddtool.mirror_session import Session
        view = self.bridge.mirror_view
        view.session = Session()
        image = QImage(120, 240, QImage.Format_RGB888)
        image.fill(0)
        with patch("ddtool.mirror_view.time.monotonic", side_effect=[10, 11, 12]):
            view._receive(image)
            view._refresh()
            view._refresh()
            self.assertEqual(view.elapsed, "00:02")
        self.assertEqual(view.fps, 1)
        self.assertEqual(view.resolution, "120 × 240")
        view.rotate()
        self.assertEqual(view.session.commands.get_nowait(), bytes([11]))
        path = self.directory / "screen.png"
        view.saveScreenshot(QUrl.fromLocalFile(str(path)))
        self.assertEqual(QImage(str(path)).size(), image.size())
        view._done("停止")
        self.assertEqual(view.elapsed, "00:00")
        self.assertFalse(view.ready)

    def test_draft_conflicts_do_not_commit_other_changes(self):
        draft = dict(key="", name="示例", group="工具", command="echo ok", shell="cmd",
                     terminal="auto", keep=False, startup=True, schedule="0 8 * * *", hotkey="Ctrl+Shift+9")
        self.bridge.check_hotkey = lambda key, chord: None
        key = self.bridge.saveDraft(draft)["key"]
        original = self.bridge.actionItems
        self.assertIn("error", self.bridge.saveDraft(dict(draft, name="重复")))
        self.assertIn("error", self.bridge.saveDraft(dict(draft, key=key, schedule="invalid")))
        def conflict(key, chord):
            raise OSError("冲突")
        self.bridge.check_hotkey = conflict
        self.assertIn("error", self.bridge.saveDraft(dict(draft, key=key, name="更改", hotkey="Ctrl+F7")))
        self.bridge.refresh_actions()
        self.assertEqual(self.bridge.actionItems, original)
        self.bridge.deleteAction(key)
        self.bridge.undoDelete()
        self.assertEqual(self.bridge.actionItems, original)

    def test_record_windows_shift_digit_and_cancel(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        captured = []
        self.bridge.captured.connect(captured.append)
        self.bridge.setHotkeyRecording(True)
        with patch("ddtool.hotkeys.sys.platform", "win32"):
            event = QKeyEvent(QEvent.KeyPress, Qt.Key_Exclam, Qt.ControlModifier | Qt.ShiftModifier,
                              2, 0x31, 0, "!")
            self.app.sendEvent(self.bridge, event)
        self.assertEqual(captured, ["Ctrl+Shift+1"])
        self.bridge.setHotkeyRecording(True)
        self.app.sendEvent(self.bridge, QEvent(QEvent.ApplicationDeactivate))
        self.assertFalse(self.bridge.recorder.active)

    def test_shortcut_manager_conflict_and_safe_test(self):
        key = self.bridge.actionItems[0]["key"]
        self.bridge.check_hotkey = lambda key, seq: None
        self.bridge.update_registrations([key, ":launcher"])
        self.assertEqual(self.bridge.bindKey(key, "Ctrl+Alt+3"), "")
        self.assertIn("绑定", self.bridge.bindKey(":launcher", "Ctrl+Alt+3"))
        self.assertEqual(self.bridge.bindKey(":launcher", "Ctrl+Alt+4"), "")
        self.assertIn("快速搜索", self.bridge.bindKey(key, "Ctrl+Alt+4"))
        feedback = []
        self.bridge.tested.connect(feedback.append)
        with patch.object(self.bridge, "runAction") as run:
            self.bridge.beginTest(key)
            self.bridge.activateKey(key)
            run.assert_not_called()
            self.assertIn("成功", feedback[0])
            self.bridge.activateKey(key)
            run.assert_called_once_with(key)

    def test_bulk_delete_undo_does_not_remove_presets(self):
        keys = [self.bridge.saveAction("", name, "echo ok", "cmd", "auto", False) for name in ("甲", "乙")]
        previous = self.bridge.actionItems
        self.bridge.deleteMany(keys + ["preset-lock-now"])
        self.assertEqual(previous, self.bridge.actionItems)
        self.bridge.deleteMany(keys)
        self.assertEqual(len(previous) - 2, len(self.bridge.actionItems))
        self.bridge.undoDelete()
        self.assertEqual(previous, self.bridge.actionItems)

    def test_generated_launch_commands_quote_user_paths(self):
        with patch("ddtool.workbench.IS_MACOS", False):
            self.assertEqual(self.bridge.launchCommand("file", "a'b & c"), "Start-Process -FilePath 'a''b & c'")
            self.assertFalse(self.bridge.launchCommand("url", "file:///bad"))
            self.assertFalse(self.bridge.launchCommand("file", "a\nb"))
        with patch("ddtool.workbench.IS_MACOS", True):
            self.assertEqual(self.bridge.launchCommand("folder", "/a b"), "open '/a b'")

    def test_favorite_order_is_persistent(self):
        self.bridge.favorite("custom")
        self.bridge.reorderFavorite("custom", self.bridge.favorites[0])
        self.assertEqual(self.bridge.favorites[0], "custom")
        self.bridge.favorite("custom")
        self.assertNotIn("custom", self.bridge.favorites)

    def test_tray_pins_persist_and_follow_tools(self):
        defaults = ["mirror", "screenshot", "power", "lock"]
        self.assertEqual(self.bridge.trayPins, defaults)
        key = self.bridge.saveAction("", "开发/编译", "echo ok", "zsh", "auto", False)
        pin = "action:" + key
        self.bridge.setTrayPins(["lock", pin, "lock", "missing", "mirror"])
        other = Workbench()
        self.addCleanup(other.close)
        self.assertEqual(other.trayPins, ["lock", pin, "mirror"])
        self.bridge.deleteAction(key)
        self.assertEqual(self.bridge.trayPins, ["lock", "mirror"])
        self.bridge.undoDelete()
        self.assertIn(pin, self.bridge.trayPins)
        self.bridge.setTrayPins([])
        self.assertEqual(self.bridge.trayPins, [])
        self.bridge.resetTrayPins()
        self.assertEqual(self.bridge.trayPins, defaults)

    def test_top_menu_preferences_and_favorites(self):
        self.bridge.configureIsland("off", "pine")
        self.assertEqual(self.bridge.islandMode, "off")
        self.assertEqual(self.bridge.islandStyle, "pine")
        self.bridge.configureIsland("local", "pearl")
        self.assertEqual(self.bridge.islandMode, "local")
        items = self.bridge.islandActions
        self.assertEqual(items[0]["key"], self.bridge.favorites[0])
        self.assertEqual(len(items), len(self.bridge.actionItems))

    def test_island_order_and_pins_survive_restart(self):
        bridge = self.bridge
        favorites = list(bridge.favorites)
        first, second, third = [r["key"] for r in bridge.islandActions[:3]]
        bridge.moveIslandAction(third, first)
        self.assertEqual(bridge.islandSort, "manual")
        bridge.toggleIslandPin(second)
        bridge.toggleIslandPin(first)
        bridge.moveIslandAction(second, first)
        other = Workbench()
        self.addCleanup(other.close)
        self.assertEqual([r["key"] for r in other.islandActions[:3]], [second, first, third])
        self.assertEqual(other.favorites, favorites)
        other.setIslandSort("name")
        rows = other.islandActions
        self.assertEqual([r["key"] for r in rows if r["pinned"]], [second, first])
        names = [r["name"].casefold() for r in rows[2:]]
        self.assertEqual(names, sorted(names))
        other.toggleIslandPin(first)
        other.toggleIslandPin(second)
        other.setIslandSort("manual")
        self.assertEqual([r["key"] for r in other.islandActions[:3]], [third, first, second])

    def test_island_default_persists_and_aligns_to_trigger(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from PySide6.QtCore import QEvent, QPoint
        from PySide6.QtTest import QTest
        from ddtool.island import Island

        self.bridge.setIslandDefault("commands")
        other = Workbench()
        self.addCleanup(other.close)
        self.assertEqual(other.islandDefault, "commands")
        if self.app.platformName() == "cocoa":
            self.skipTest("Uses the offscreen display geometry")
        menu = Island(SimpleNamespace(app=self.app, bridge=self.bridge, _rebuild_menu=Mock()))
        window = menu.panel
        self.assertEqual(window.property("defaultPage"), 3)
        screen = self.app.primaryScreen()
        area = screen.geometry()
        center = area.center()
        try:
            for edge, point in [("top", QPoint(center.x(), area.top())),
                                ("bottom", QPoint(center.x(), area.bottom())),
                                ("left", QPoint(area.left(), center.y())),
                                ("right", QPoint(area.right(), center.y()))]:
                self.bridge.setIslandEdge(edge)
                for default, page in [("commands", 3), ("home", 0)]:
                    self.bridge.setIslandDefault(default)
                    menu.show_edge(screen, point)
                    menu.poll.stop()
                    QTest.qWait(250)
                    self.assertEqual(window.property("page"), page, (edge, default, window.property("defaultPage"), window.property("opened")))
                    pending = [window.contentItem()]
                    while pending:
                        item = pending.pop()
                        if item.objectName() == f"island-tab-{page}":
                            break
                        pending.extend(item.childItems())
                    else:
                        self.fail("Default tab missing")
                    if edge in ("top", "bottom"):
                        self.assertAlmostEqual(window.x() + window.width() / 2, area.center().x(), delta=1)
                    else:
                        local = item.mapFromScene(window.mapFromGlobal(point))
                        self.assertTrue(item.contains(local), (edge, default, local))
                    window.dismiss()
                    window.hide()
        finally:
            menu.close()
            self.app.sendPostedEvents(menu.engine, QEvent.DeferredDelete)
            menu.deleteLater()
            self.app.sendPostedEvents(menu, QEvent.DeferredDelete)

    def test_hidden_top_edge_and_command_launch(self):
        from ddtool.island import Island
        from types import SimpleNamespace
        from unittest.mock import Mock
        from PySide6.QtCore import QEvent, QPoint, Qt, QObject
        from PySide6.QtTest import QTest
        if self.app.platformName() == "cocoa":
            self.skipTest("Windows layout uses the offscreen plugin in CI")
        desktop = SimpleNamespace(app=self.app, bridge=self.bridge, _run_tool=Mock(), _rebuild_menu=Mock())
        panel = Island(desktop)
        try:
            self.assertFalse(panel.panel.isVisible())
            with patch("ddtool.island.QCursor") as cursor:
                cursor.pos.return_value = QPoint(self.app.primaryScreen().geometry().center().x(), 0)
                panel.edge()
                self.assertFalse(panel.panel.isVisible())
                panel.edge()
                self.assertTrue(panel.panel.isVisible())
                cursor.pos.return_value = panel.panel.geometry().center()
                body = panel.panel.findChild(QObject, "topMenuBody")
                for _ in range(100):
                    if body.property("enabled"):
                        break
                    QTest.qWait(20)
                self.assertTrue(body.property("enabled"))
                window = panel.panel

                def click_control(name):
                    pending = [window.contentItem()]
                    while pending:
                        item = pending.pop()
                        if item.objectName() == name:
                            break
                        pending.extend(item.childItems())
                    else:
                        self.fail(f"Missing menu control: {name}")
                    point = item.mapToScene(item.boundingRect().center()).toPoint()
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
                    QTest.qWait(50)

                initial_height = window.height()
                click_control("island-tab-3")
                self.assertEqual(window.property("page"), 3)
                self.assertEqual(window.height(), initial_height)
                click_control("islandSort")
                click_control("island-name")
                self.assertEqual(self.bridge.islandSort, "name")
                click_control("islandSort")
                click_control("island-smart")
                click_control("islandSearch")
                self.assertEqual(window.height(), initial_height)
                search = window.findChild(QObject, "islandSearchField")
                self.assertIsNotNone(search)
                self.assertGreaterEqual(search.property("height"), 36)
                self.assertGreaterEqual(search.property("radius"), 16)
                QTest.keyClick(window, Qt.Key_I)
                QTest.keyClick(window, Qt.Key_P)
                QTest.qWait(40)
                count = window.findChild(QObject, "islandCommands").property("count")
                self.assertGreater(count, 0)
                self.assertLess(count, len(self.bridge.islandActions))
                QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(50)
                self.assertFalse(window.property("searching"))
                first, second = [row["key"] for row in self.bridge.islandActions[:2]]
                row_y = int(body.property("y")) + 20
                QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, QPoint(42, row_y))
                QTest.mouseMove(window, QPoint(420, row_y), 30)
                QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, QPoint(420, row_y))
                QTest.qWait(40)
                self.assertEqual(self.bridge.islandActions[0]["key"], second)
                QTest.mouseMove(window, QPoint(580, row_y))
                QTest.qWait(60)
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, QPoint(580, row_y))
                QTest.qWait(40)
                self.assertEqual(self.bridge.islandActions[0]["key"], first)
                self.assertTrue(self.bridge.islandActions[0]["pinned"])
                height = window.height()
                click_control("island-expand")
                QTest.qWait(60)
                self.assertGreater(window.height(), height)
                desktop._run_tool.assert_not_called()
                QTest.mouseClick(panel.panel, Qt.LeftButton, Qt.NoModifier, QPoint(82, row_y))
                desktop._run_tool.assert_called_once_with("action:" + self.bridge.favorites[0])
                self.assertFalse(panel.panel.isVisible())
                screen = self.app.primaryScreen().geometry()
                for edge, point in [("left", QPoint(screen.left(), screen.center().y())),
                                    ("right", QPoint(screen.right(), screen.center().y())),
                                    ("bottom", QPoint(screen.center().x(), screen.bottom()))]:
                    self.bridge.setIslandEdge(edge)
                    cursor.pos.return_value = point
                    panel.edge()
                    panel.edge()
                    self.assertTrue(panel.panel.isVisible())
                    self.assertEqual(panel.panel.width() < panel.panel.height(), edge != "bottom")
                    self.assertTrue(panel.panel.geometry().contains(point))
                    if edge in ("top", "bottom"):
                        self.assertAlmostEqual(
                            panel.panel.x() + panel.panel.width() / 2, screen.center().x(), delta=1)
                    if edge == "left":
                        QTest.qWait(180)
                        click_control("island-tab-3")
                        self.assertEqual(panel.panel.property("page"), 3)
                self.bridge.configureIsland("off", "ink")
                self.assertFalse(panel.poll.isActive())
                QTest.qWait(10)
        finally:
            panel.close()
            self.app.sendPostedEvents(panel.engine, QEvent.DeferredDelete)
            panel.deleteLater()
            self.app.sendPostedEvents(panel, QEvent.DeferredDelete)

    def test_tray_menu_dispatch(self):
        from unittest.mock import Mock
        from ddtool.tray_menu import TrayMenu, TrayStyle
        from ddtool.tray_app import Desktop

        desktop = Desktop.__new__(Desktop)
        desktop.bridge = self.bridge
        desktop.menu_style = TrayStyle(self.bridge)
        desktop.menu = TrayMenu(desktop.menu_style)
        desktop.tray = Mock()
        desktop.app = self.app
        desktop.show = Mock()
        desktop._rebuild_menu()
        desktop.menu.actions()[0].trigger()
        desktop.show.assert_called_once_with("tray")
        desktop.show.reset_mock()
        items = desktop.menu.actions()[1:5]
        self.assertEqual([item.text() for item in items], ["移动开发", "快捷截屏", "防睡眠", "立即锁屏"])
        with patch.object(self.bridge, "runDevice") as device, patch.object(self.bridge, "lockNow") as lock:
            items[1].trigger()
            device.assert_called_once_with("screenshot")
            desktop.show.assert_not_called()
            items[2].trigger()
            desktop.show.assert_called_once_with("power")
            items[3].trigger()
            lock.assert_called_once()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSystemTrayIcon
        desktop._click = Mock()
        desktop._activate(QSystemTrayIcon.ActivationReason.Context)
        menu = desktop.menu
        self.assertTrue(menu.isVisible())
        phone = next(action for action in menu.actions() if action.text() == "手机工具")
        menu.setActiveAction(phone)
        QTest.keyClick(menu, Qt.Key_Right)
        self.assertTrue(phone.menu().isVisible())
        self.assertIs(phone.menu().style(), menu.style())
        QTest.keyClick(phone.menu(), Qt.Key_Escape)
        menu.close()
        self.bridge.trayChanged.connect(desktop._rebuild_menu)
        self.bridge.setTrayPins(["lock"])
        self.assertEqual(desktop.menu.actions()[1].text(), "立即锁屏")

    def test_action_crud_order_and_tray_tree(self) -> None:
        first = self.bridge.saveAction("", "开发/甲", "echo first", "zsh", "ghostty", True)
        second = self.bridge.saveAction("", "开发/乙", "echo second", "zsh", "auto", False)
        self.assertTrue(first and second)
        self.bridge.moveAction(first, -1)
        node = self.bridge.tray_tree().children["开发"]
        self.assertEqual([action.id for kind, action in node.entries], [first, second])
        self.assertEqual(self.bridge.saveAction(first, "开发/新名称", "echo updated", "zsh", "ghostty", True), first)
        action = next(item for item in self.bridge.actionItems if item["key"] == first)
        self.assertEqual((action["name"], action["terminal"], action["keepTerminal"]), ("新名称", "ghostty", True))
        self.bridge.deleteAction(second)
        self.assertNotIn(second, [item["key"] for item in self.bridge.actionItems])

    def test_app_managed_actions_cannot_be_overwritten_with_custom_commands(self) -> None:
        self.assertEqual(self.bridge.saveAction("preset-keep-awake", "防睡眠", "echo test", "zsh", "auto", False), "")
        self.assertEqual(self.bridge.saveAction("", "测试", "ddtool:postpone-lock", "zsh", "auto", False), "")
        self.assertTrue(self.bridge.latestError)

    def test_legacy_import_export_keeps_action_ids_and_preferences_separate(self) -> None:
        legacy = self.directory / "legacy.json"
        legacy.write_text(json.dumps([{"id": "legacy", "location": "开发/旧操作", "command": "echo test"}]), encoding="utf-8")
        self.bridge.setAppearance("light", "blue", True)
        self.bridge.importConfig(QUrl.fromLocalFile(str(legacy)))
        export = self.directory / "export.json"
        self.bridge.exportConfig(QUrl.fromLocalFile(str(export)))
        data = json.loads(export.read_text(encoding="utf-8"))
        self.assertTrue(any(action["id"] == "legacy" for action in data["quick_actions"]["actions"]))
        self.assertEqual(set(data), {"app", "config", "quick_actions"})
        self.assertEqual((self.bridge.theme, self.bridge.accent, self.bridge.compact), ("light", "blue", True))

    def test_device_result_returns_through_queued_signals(self) -> None:
        with patch("ddtool.phone_mirror.resolve_scrcpy_path", return_value=None):
            self.bridge.runDevice("mirror")
            self.assertTrue(self.bridge.busy)
            deadline = time.monotonic() + 2
            while self.bridge.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.005)
        self.assertFalse(self.bridge.busy)
        self.assertTrue(self.bridge.latestError)
        self.assertIn("scrcpy", self.bridge.latest)

    def test_builtin_routes_to_power_without_running_a_shell_command(self) -> None:
        destinations = []
        self.bridge.navigate.connect(destinations.append)
        self.bridge.runAction("preset-keep-awake")
        self.assertEqual(destinations, ["power"])
        self.assertFalse(self.bridge.busy)

    def test_lock_now_builtin_routes_to_immediate_lock(self) -> None:
        with patch.object(self.bridge, "lockNow") as lock_now:
            self.bridge.runAction("preset-lock-now")
        lock_now.assert_called_once()

    def test_action_hotkey_can_be_set_on_custom_and_preset(self) -> None:
        action = self.bridge.saveAction("", "开发/截图测试", "echo hi", "zsh", "auto", False)
        self.assertEqual(self.bridge.setActionHotkey(action, "Ctrl+Shift+S"), "")
        item = next(entry for entry in self.bridge.actionItems if entry["key"] == action)
        self.assertEqual(item["hotkey"], "Ctrl+Shift+S")
        self.assertEqual(self.bridge.setActionHotkey("preset-phone-screenshot", "Meta+Shift+1"), "")
        preset = next(entry for entry in self.bridge.actionItems if entry["key"] == "preset-phone-screenshot")
        self.assertEqual(preset["hotkey"], "Meta+Shift+1")
        self.assertIn("重复", self.bridge.setActionHotkey(action, "Meta+Shift+1"))
        self.assertEqual(self.bridge.setActionHotkey(action, ""), "")

    def test_multiple_events_persist_coalesce_and_clear(self):
        key = self.bridge.saveAction("", "自动任务", "echo auto", "zsh", "auto", False)
        self.assertEqual(self.bridge.setActionAutomation(key, False, "", ["wake", "unlock", "exit"]), "")
        self.bridge.refresh_actions()
        self.assertEqual(self.bridge.monitor.events, {"wake", "unlock", "exit"})
        with patch.object(self.bridge, "_run_action") as run:
            self.bridge.monitor.notify("lock")
            run.assert_not_called()
            self.bridge.monitor.notify("wake")
            self.bridge.monitor.notify("unlock")
            run.assert_called_once()
            self.assertTrue(run.call_args.kwargs["automatic"])
            self.bridge.run_exit_actions()
            self.assertEqual(run.call_count, 2)
            self.assertEqual(self.bridge.setActionAutomation(key, False, "", []), "")
            self.bridge.monitor.notify("wake")
            self.assertEqual(run.call_count, 2)
            self.assertFalse(self.bridge.monitor.events)

    def test_automation_settings_persist_and_trigger_runs(self) -> None:
        action = self.bridge.saveAction("", "开发/自动任务", "echo auto", "zsh", "auto", False)
        self.bridge.setActionHotkey(action, "Ctrl+Shift+A")
        self.assertIn("5 段", self.bridge.setActionAutomation(action, True, "0 9 * *"))
        self.assertEqual(self.bridge.setActionAutomation(action, True, " 0  9 * * 1-5 "), "")
        item = next(entry for entry in self.bridge.actionItems if entry["key"] == action)
        self.assertEqual((item["runOnStartup"], item["schedule"], item["hotkey"]), (True, "0 9 * * 1-5", "Ctrl+Shift+A"))
        self.bridge.saveAction(action, "开发/自动任务", "echo changed", "zsh", "auto", False)
        item = next(entry for entry in self.bridge.actionItems if entry["key"] == action)
        self.assertEqual(item["schedule"], "0 9 * * 1-5")
        self.assertTrue(self.bridge._schedule_timer.isActive())
        self.assertTrue(self.bridge.cronPreview("*/5 * * * *")["valid"])
        self.assertFalse(self.bridge.cronPreview("99 * * * *")["valid"])

        with patch.object(self.bridge, "_run_action") as run:
            self.bridge.run_startup_actions()
            self.assertEqual([call.args[0].id for call in run.call_args_list], [action])
            run.reset_mock()
            monday = datetime(2026, 12, 21, 9, 0, 20)
            with patch("ddtool.workbench.datetime") as clock:
                clock.now.return_value = monday
                self.bridge._last_schedule_minute = None
                self.bridge._tick_schedule()
                self.bridge._tick_schedule()
            self.assertEqual([call.args[0].id for call in run.call_args_list], [action])
            self.assertTrue(run.call_args.kwargs["automatic"])

        self.assertEqual(self.bridge.setActionAutomation(action, False, ""), "")
        self.assertFalse(self.bridge._schedule_timer.isActive())

    def test_direct_run_requires_original_preset_command(self):
        from dataclasses import replace
        from ddtool.quick_actions import DEFAULT_QUICK_ACTIONS
        capture = next(a for a in DEFAULT_QUICK_ACTIONS if a.id == "preset-phone-screenshot")
        self.bridge._actions = [capture, replace(capture, id="custom"), replace(capture, command="echo changed")]
        self.assertEqual([a["direct"] for a in self.bridge.actionItems], [True, False, False])

    def test_phone_screenshot_accepts_qt_byte_array(self):
        with patch("ddtool.workbench.copy_png_to_clipboard") as copy:
            self.bridge._apply_phone_screenshot(QByteArray(b"png"))
            copy.assert_called_once_with(b"png")

    def test_phone_screenshot_copies_on_gui_thread(self) -> None:
        png = b"\x89PNG\r\n\x1a\n" + b"x"
        with patch("ddtool.workbench.capture_phone_png", return_value=png) as capture, patch(
            "ddtool.workbench.copy_png_to_clipboard"
        ) as copy:
            self.bridge.runAction("preset-phone-screenshot")
            deadline = time.monotonic() + 2
            while self.bridge.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.005)
            for _ in range(20):
                self.app.processEvents()
                if copy.called:
                    break
                time.sleep(0.005)
        capture.assert_called_once()
        copy.assert_called_once_with(png)
        self.assertFalse(self.bridge.latestError)
        self.assertIn("剪贴板", self.bridge.latest)

    def test_download_hands_off_to_worker_and_keeps_manual_fallback(self) -> None:
        package = self.directory / "DDTool-macOS-arm64.dmg"
        package.write_bytes(b"installer")
        with patch("ddtool.workbench.QDesktopServices.openUrl", return_value=True) as open_url:
            with patch.object(self.bridge._update_executor, "submit") as start:
                self.bridge._receive_update("download", package, "")
                start.assert_called_once()
                self.assertEqual(self.bridge.updateState["phase"], "prepare")
            open_url.assert_not_called()
            self.bridge._receive_update("prepare", None, "磁盘空间不足")
            self.bridge.revealUpdate()
        open_url.assert_called_once_with(QUrl.fromLocalFile(str(package)))
        self.assertTrue(self.bridge.updateState["downloaded"])
        self.assertIn("磁盘空间不足", self.bridge.updateState["message"])

    def test_auto_check_only_once_but_manual_check_reopens_prompt(self):
        from ddtool.updates import Release

        prompts = []
        self.bridge.updatePrompt.connect(lambda: prompts.append(True))
        release = Release("v2.0.0", "DDTool-Windows-x64.zip", 20, "f" * 64)
        with patch("ddtool.workbench.sys.frozen", True, create=True), \
                patch("ddtool.updates.current_version", return_value="1.0.0"), \
                patch("ddtool.updates.check_release", return_value=release) as check:
            self.bridge.setAutoUpdates(False)
            self.bridge.auto_check_updates()
            check.assert_not_called()
            self.bridge.setAutoUpdates(True)
            for action in (self.bridge.auto_check_updates, self.bridge.auto_check_updates, self.bridge.checkUpdates):
                action()
                limit = time.monotonic() + 2
                while self.bridge.updateState["busy"] and time.monotonic() < limit:
                    self.app.processEvents()
                    time.sleep(.005)
            self.assertEqual(check.call_count, 2)
            self.assertEqual(prompts, [True, True])

    def test_cancel_cleanup_failure_notifies_dialog(self):
        self.bridge._update_phase = "download"
        self.bridge._update_busy = True
        self.bridge.cancelUpdate()
        states = []
        self.bridge.updateChanged.connect(lambda: states.append(self.bridge.updateState))
        with patch.object(Path, "unlink", side_effect=PermissionError("文件被占用")):
            self.bridge._receive_update("download", self.directory / "update.zip", "")
        self.assertFalse(states[-1]["busy"])
        self.assertEqual(states[-1]["phase"], "error")
        self.assertIn("文件被占用", states[-1]["message"])

    def test_update_prompt_and_cancel(self):
        from ddtool.updates import Release

        prompts = []
        self.bridge.updatePrompt.connect(lambda: prompts.append(True))
        release = Release("v4.5.6", "DDTool-macOS-arm64.dmg", 100, "a" * 64, "修复问题")
        self.bridge._receive_update("check", release, "")
        self.assertEqual(prompts, [True])
        self.assertEqual(self.bridge.updateState["notes"], release.notes)
        self.bridge._update_phase = "download"
        self.bridge._receive_progress(20, 100, 123)
        self.assertEqual(self.bridge.updateState["received"], 20)
        self.bridge.cancelUpdate()
        self.bridge._receive_update("download", None, "cancelled")
        self.assertEqual(self.bridge.updateState["phase"], "offer")
        self.assertFalse(self.bridge.updateState["busy"])
        self.bridge._receive_update("check", None, "")
        self.assertEqual(prompts, [True])

    def test_device_result_collects_worker_reports_without_duplicate_toasts(self):
        results, toasts, progress = [], [], []
        self.bridge.toolResult.connect(results.append)
        self.bridge.toastRequested.connect(lambda: toasts.append(True))
        self.bridge.toolProgress.connect(lambda name, queued: progress.append(name))

        def install():
            self.bridge.forward.reporter.info("设备已连接")
            self.bridge.forward.reporter.error("安装失败")

        with patch.object(type(self.bridge.forward), "install", side_effect=install):
            self.bridge.runDevice("mcp")
            deadline = time.monotonic() + 3
            while self.bridge.busy and time.monotonic() < deadline:
                time.sleep(0.01)
                self.app.processEvents()
        self.assertEqual(progress, ["安装手机 MCP", ""])
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["error"])
        self.assertEqual(results[0]["message"], "设备已连接\n安装失败")
        self.assertFalse(toasts)

    def test_quick_action_reports_launch_only(self):
        key = self.bridge.saveAction("", "测试启动", "echo ok", "zsh", "auto", False)
        results = []
        self.bridge.toolResult.connect(results.append)
        with patch("ddtool.workbench.actions.run_quick_action"):
            self.bridge.runAction(key)
            deadline = time.monotonic() + 3
            while self.bridge.busy and time.monotonic() < deadline:
                time.sleep(0.01)
                self.app.processEvents()
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["brief"])
        self.assertIn("已发起", results[0]["message"])

    def test_tool_results_without_workbench_navigation(self):
        from PIL import Image
        from PySide6.QtCore import QObject
        from ddtool.tray_app import build_window, _dispose_window

        warnings, pages, results, toasts = [], [], [], []
        engine, window = build_window(self.bridge, warnings)
        self.addCleanup(_dispose_window, engine, window)
        dialog = window.findChild(QObject, "toolResultWindow")
        self.bridge.navigate.connect(pages.append)
        self.bridge.toolResult.connect(results.append)
        self.bridge.toastRequested.connect(lambda: toasts.append(True))
        image = self.directory / "照片.png"
        Image.new("RGB", (36, 24)).save(image)
        broken = self.directory / "broken.png"
        broken.write_bytes(b"broken")
        with patch("ddtool.workbench.apply_integration", return_value=None):
            config = ShortcutConfig(True, mode="pinned", targets=("tool:dimensions",))
            self.assertEqual(self.bridge.saveShellConfig(config.values()), "")
        toasts.clear()
        scope = "finder" if self.bridge.mac else "file"
        with self.assertLogs("ddtool.workbench", "ERROR"):
            for path in (image, broken):
                self.bridge.activate_shell(Activation(scope, str(path), entry_token("tool:dimensions")))
            for _ in range(250):
                time.sleep(0.015)
                self.app.processEvents()
                if not self.bridge.busy:
                    break
        self.assertEqual(pages, [])
        self.assertEqual(toasts, [])
        self.assertFalse(window.isVisible())
        self.assertTrue(dialog.property("visible"))
        self.assertEqual(dialog.property("index"), 1)
        self.assertIn("36 × 24", results[0]["message"])
        self.assertTrue(results[1]["error"])
        self.assertEqual(self.bridge.activity[0]["level"], "error")
        self.assertEqual(warnings, [])

    def test_prompt_long_text_fits_small_windows_and_escape_rejects(self):
        from PySide6.QtCore import QObject, Qt
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtTest import QTest
        from ddtool.tray_app import _dispose_window

        engine = QQmlApplicationEngine()
        url = Path(__file__).resolve().parents[1] / "src/ddtool/qml/Test.qml"
        engine.loadData(b"""
            import QtQuick
            Window {
                visible: true; width: 340; height: 320
                property bool cancelled: false
                Prompt {
                    id: prompt; objectName: "testPrompt"; title: "Delete?"
                    danger: true; message: "/long/path".repeat(200)
                    onRejected: parent.Window.window.cancelled = true
                }
                Component.onCompleted: { Theme.dark = true; prompt.open() }
            }
        """, QUrl.fromLocalFile(str(url)))
        window = engine.rootObjects()[0]
        self.addCleanup(_dispose_window, engine, window)
        QTest.qWait(60)
        popup = window.findChild(QObject, "testPrompt")
        self.assertTrue(popup.property("visible"))
        self.assertLess(popup.property("height"), window.height())
        self.assertLess(popup.property("width"), window.width())
        QTest.keyClick(window, Qt.Key_Escape)
        self.assertTrue(window.property("cancelled"))

    def test_tool_progress_background_and_auto_dismiss(self):
        from PySide6.QtCore import QObject
        from PySide6.QtTest import QTest
        from ddtool.tray_app import build_window, _dispose_window

        warnings = []
        engine, window = build_window(self.bridge, warnings)
        self.addCleanup(_dispose_window, engine, window)
        dialog = window.findChild(QObject, "toolResultWindow")
        self.bridge.toolProgress.emit("压缩图片", 0)
        QTest.qWait(750)
        self.assertTrue(dialog.property("visible"))
        dialog.dismiss()
        self.assertFalse(dialog.property("visible"))
        self.bridge.toolResult.emit(dict(title="压缩图片", message="已保存", brief=True))
        self.bridge.toolProgress.emit("", 0)
        self.assertTrue(dialog.property("visible"))
        QTest.qWait(3250)
        self.assertFalse(dialog.property("visible"))
        self.assertFalse(window.isVisible())
        self.assertEqual(warnings, [])

    def test_context_page_shows_matching_file_tools(self):
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtTest import QTest
        from ddtool.tray_app import _dispose_window

        apk = self.directory / "测试.APK"
        apk.touch()
        with patch("ddtool.workbench.apply_integration", return_value=None):
            self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True).values()), "")
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("workbench", self.bridge)
        qml = Path(__file__).resolve().parents[1] / "src/ddtool/qml/Test.qml"
        engine.loadData(b"import QtQuick\nWindow { visible: true; width: 900; height: 700;"
                        b" ContextPage { anchors.fill: parent } }", QUrl.fromLocalFile(str(qml)))
        window = engine.rootObjects()[0]
        self.addCleanup(_dispose_window, engine, window)
        self.bridge.activate_shell(Activation("finder" if self.bridge.mac else "file", str(apk)))
        QTest.qWait(50)

        def names(item):
            yield item.objectName()
            for child in item.childItems():
                yield from names(child)

        buttons = set(names(window.contentItem()))
        self.assertIn("shell-apk", buttons)
        self.assertNotIn("shell-compress", buttons)

    def test_file_tools_require_confirmation_and_current_selection(self):
        path = self.directory / "测试 apk.APK"
        path.touch()
        with patch("ddtool.workbench.apply_integration", return_value=None), patch.object(self.bridge, "_run_tool") as run:
            self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True).values()), "")
            scope = "finder" if self.bridge.mac else "file"
            self.bridge.activate_shell(Activation(scope, str(path)))
            self.assertIn("apk", [item["key"] for item in self.bridge.shellTools])
            self.bridge.runShellTool("apk")
            self.bridge.confirmShellRun(False)
            run.assert_not_called()
            self.bridge.runShellTool("apk")
            self.bridge.confirmShellRun(True)
            run.assert_called_once_with("apk", path)
            self.bridge.runShellTool("apk")
            self.bridge.activate_shell(Activation(scope, str(path) + ".missing"))
            self.bridge.confirmShellRun(True)
            self.assertEqual(run.call_count, 1)

    def test_system_shortcut_routes_only_to_configured_destinations(self) -> None:
        destinations = []
        self.bridge.navigate.connect(destinations.append)
        with patch("ddtool.workbench.IS_MACOS", False), patch("ddtool.workbench.apply_integration", return_value=None), \
                patch("ddtool.workbench.QDesktopServices.openUrl", return_value=True) as open_url:
            self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True, mode="power").values()), "")
            request = Activation("directory", str(self.directory))
            self.bridge.activate_shell(request)
            self.assertEqual(destinations, ["power"])
            self.assertEqual(self.bridge.shellDirectory, str(self.directory))
            config = ShortcutConfig(True, targets=("devices", "folder"))
            self.assertEqual(self.bridge.saveShellConfig(config.values()), "")
            self.bridge.activate_shell(request)
            self.bridge.openShellTarget("settings")
            self.bridge.openShellTarget("devices")
            self.bridge.openShellTarget("folder")
            self.assertEqual(destinations, ["power", "context", "devices"])
            open_url.assert_called_once_with(QUrl.fromLocalFile(str(self.directory)))

    def test_system_registration_failure_restores_previous_configuration(self) -> None:
        with patch("ddtool.workbench.apply_integration", side_effect=[PermissionError("denied"), None]):
            self.assertIn("denied", self.bridge.saveShellConfig(ShortcutConfig(True).values()))
        self.assertFalse(self.bridge.shellConfig["enabled"])
        self.assertEqual(ShortcutConfig.load(self.directory / "shell-shortcuts.json"), ShortcutConfig())

    def test_tree_persists_empty_groups_and_moves_and_renames_nested_actions(self) -> None:
        root = self.bridge.editGroup("", "开发", "create")
        child = self.bridge.editGroup(root, "安卓", "create")
        empty = self.bridge.editGroup("", "空分组", "create")
        action = self.bridge.saveAction("", "编译", "echo build", "zsh", "auto", False)
        self.assertEqual(self.bridge.moveTree(f"a:{action}", child, "inside"), f"a:{action}")
        self.assertEqual(self.bridge.moveTree(root, child, "inside"), "")
        self.assertEqual(self.bridge.editGroup(root, "新开发", "rename"), "g:新开发")
        self.assertEqual(self.bridge.editGroup("g:新开发", "", "remove"), "")
        self.assertEqual(self.bridge.moveTree("g:新开发", empty, "inside"), "g:空分组/新开发")
        second = Workbench()
        self.addCleanup(second.close)
        row = next(item for item in second.actionTree if item["key"] == action)
        self.assertEqual(row["parentKey"], "g:空分组/新开发/安卓")
        builtin = next(item for item in second.actionTree if item["key"] == "preset-keep-awake")
        self.assertEqual(builtin["parentKey"], "b:电源与锁屏")
        lock_now = next(item for item in second.actionTree if item["key"] == "preset-lock-now")
        self.assertEqual(lock_now["parentKey"], "b:电源与锁屏")

    def test_finder_pinned_file_tool_and_custom_command_skip_chooser(self):
        action = self.bridge.saveAction("", "编译", "echo build", "zsh", "auto", False)
        path = self.directory / "image.png"
        path.touch()
        destinations = []
        self.bridge.navigate.connect(destinations.append)
        target = f"action:{action}"
        config = ShortcutConfig(True, mode="pinned", targets=("tool:compress", target), direct_run=True)
        with patch("ddtool.workbench.IS_MACOS", True), patch("ddtool.workbench.apply_integration", return_value=None), \
                patch.object(self.bridge, "_run_tool") as tool, patch.object(self.bridge, "_run_action") as execute:
            self.assertEqual(self.bridge.saveShellConfig(config.values()), "")
            self.bridge.activate_shell(Activation("finder", str(path), entry_token("tool:compress")))
            tool.assert_called_once_with("compress", path)
            self.bridge.activate_shell(Activation("finder", str(path), entry_token(target)))
            execute.assert_called_once()
            self.assertEqual(execute.call_args.args[1], self.directory)
            self.assertEqual(destinations, [])

    def test_pin_enables_windows_menu_without_direct_run(self):
        action = self.bridge.saveAction("", "编译", "echo build", "zsh", "auto", False)
        with patch("sys.platform", "win32"), patch("ddtool.workbench.IS_MACOS", False), \
                patch("ddtool.workbench.apply_integration", return_value=None) as register:
            self.assertEqual(self.bridge.toggleShellPin(action), "")
            config = register.call_args.args[0]
            self.assertTrue(config.enabled)
            self.assertEqual(config.mode, "pinned")
            self.assertFalse(config.direct_run)
            self.assertEqual(config.targets, ("action:" + action,))
            self.assertEqual(self.bridge.toggleShellPin(action), "")
            self.assertTrue(self.bridge.shellConfig["enabled"])
            self.assertEqual(self.bridge.shellConfig["targets"], [])

    def test_unpinned_image_tool_checks_selection_before_running(self):
        jpg = self.directory / "照片.JPG"
        txt = self.directory / "说明.txt"
        jpg.touch()
        txt.touch()
        with patch("ddtool.workbench.IS_MACOS", False), patch("ddtool.workbench.apply_integration", return_value=None), \
                patch.object(self.bridge, "_run_tool") as execute:
            self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True, mode="pinned", targets=()).values()), "")
            token = entry_token("tool:compress")
            self.bridge.activate_shell(Activation("file", str(txt), token))
            execute.assert_not_called()
            self.bridge.activate_shell(Activation("file", str(jpg), token))
            execute.assert_called_once_with("compress", jpg)

    def test_repair_windows_menu_on_startup_only_when_enabled(self):
        from unittest.mock import PropertyMock
        with patch.object(Workbench, "shellCanInstall", new_callable=PropertyMock, return_value=True), \
                patch("ddtool.workbench.IS_MACOS", False), \
                patch("ddtool.windows_shortcuts.register_classic") as repair:
            with patch("ddtool.workbench.apply_integration", return_value=None) as register:
                first = Workbench()
                self.addCleanup(first.close)
                self.assertEqual(first.shellConfig["mode"], "pinned")
                register.assert_called_once()
            ShortcutConfig().save(self.directory / "shell-shortcuts.json")
            disabled = Workbench()
            self.addCleanup(disabled.close)
            repair.assert_not_called()
            config = ShortcutConfig(True, mode="pinned", targets=("power",))
            config.save(self.directory / "shell-shortcuts.json")
            enabled = Workbench()
            self.addCleanup(enabled.close)
            repair.assert_called_once()
            self.assertEqual(repair.call_args.args[0], config)
            self.assertIn("power", repair.call_args.kwargs["labels"])

    def test_menu_trust_offered_once_and_manual_retry_requires_confirmation(self):
        from unittest.mock import PropertyMock

        prompts = []
        self.bridge.menuTrustRequested.connect(lambda: prompts.append(True))
        with patch.object(Workbench, "shellCanInstall", new_callable=PropertyMock, return_value=True), \
                patch("ddtool.windows_menu.needs_trust", return_value=True), \
                patch("ddtool.windows_menu.trust_certificate") as install, \
                patch("ddtool.windows_menu.restart_explorer") as restart, \
                patch("ddtool.workbench.apply_integration", return_value=None) as register:
            self.bridge.offer_menu_trust()
            self.assertFalse(prompts)
            self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True).values()), "")
            self.bridge.offer_menu_trust()
            self.bridge.offer_menu_trust()
            self.assertEqual(len(prompts), 1)
            self.bridge.requestMenuTrust()
            self.assertEqual(len(prompts), 2)
            install.assert_not_called()
            self.bridge.confirmMenuTrust()
            self.bridge.confirmMenuTrust()
            self.bridge._executor.submit(lambda: None).result(timeout=3)
            self.app.processEvents()
            install.assert_called_once()
            self.assertEqual(register.call_count, 2)
            restart.assert_called_once()

    def test_windows_modern_failure_keeps_classic_registration(self):
        import sys
        from unittest.mock import MagicMock
        registry = MagicMock()
        registry.OpenKey.side_effect = FileNotFoundError
        with patch.dict(sys.modules, winreg=registry), patch.object(sys, "platform", "win32"), \
                patch.object(sys, "frozen", True, create=True), patch("ddtool.workbench.IS_MACOS", False), \
                patch("ddtool.windows_menu.supported", return_value=True), \
                patch("ddtool.windows_menu.synchronize", side_effect=ValueError("MSIX failed")):
            self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True).values()), "")
            self.assertTrue(self.bridge.shellConfig["enabled"])
            self.assertIn("MSIX failed", self.bridge.shellWarning)
            self.assertEqual(sum(call.args[1] == "MUIVerb" for call in registry.SetValueEx.call_args_list), 4)
            with patch("ddtool.windows_menu.synchronize", return_value=None):
                pins = ("folder", "tool:zip")
                self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True, mode="pinned", targets=pins).values()), "")
                entries = [c.args[4] for c in registry.SetValueEx.call_args_list if c.args[1] == "Entries"]
                rows = entries[-1]
                self.assertIn(".jpg", rows[0])
                self.assertEqual(rows[1][:24], entry_token("tool:compress"))
                generic = rows[rows.index(":file") + 1:rows.index(":directory")]
                self.assertEqual([row[:24] for row in generic],
                                 [entry_token(key) for key in ("tool:sha256", "tool:zip")])
                pins = [c.args[4] for c in registry.SetValueEx.call_args_list if c.args[1] == "PinEntries"][-1]
                self.assertIn(entry_token("folder"), "".join(pins))
                self.assertNotIn(entry_token("tool:compress"), "".join(pins))
                icons = [c.args[4] for c in registry.SetValueEx.call_args_list if c.args[1] == "Icon"]
                self.assertGreater(len(icons), 20)
                self.assertEqual(set(icons), {f'"{sys.executable}",0'})

    def test_pinned_command_requires_confirmation_and_uses_clicked_directory(self) -> None:
        action = self.bridge.saveAction("", "编译", "echo build", "zsh", "auto", False)
        target = f"action:{action}"
        requests = []
        self.bridge.shellRunRequested.connect(lambda name, folder: requests.append((name, folder)))
        with patch("ddtool.workbench.IS_MACOS", False), patch("ddtool.workbench.apply_integration", return_value=None), \
                patch.object(self.bridge, "_run_action") as execute:
            self.assertEqual(self.bridge.saveShellConfig(ShortcutConfig(True, mode="pinned", targets=(target,)).values()), "")
            self.bridge.activate_shell(Activation("directory", str(self.directory), entry_token("settings")))
            self.assertEqual(requests, [])
            request = Activation("directory", str(self.directory), entry_token(target))
            self.assertEqual(Activation.decode(request.encode()), request)
            self.bridge.activate_shell(request)
            self.assertEqual(requests, [("编译", str(self.directory))])
            execute.assert_not_called()
            self.bridge.confirmShellRun(False)
            execute.assert_not_called()
            self.bridge.activate_shell(request)
            self.bridge.confirmShellRun(True)
            execute.assert_called_once()
            self.assertEqual(execute.call_args.args[1], self.directory)
            self.bridge.deleteAction(action)
            self.assertTrue(self.bridge.shellConfig["enabled"])
            self.assertEqual(self.bridge.shellConfig["targets"], [])

    def test_pinned_direct_run_uses_folder_without_opening_workbench(self) -> None:
        action = self.bridge.saveAction("", "编译", "echo build", "zsh", "auto", False)
        target = f"action:{action}"
        request = Activation("directory", str(self.directory), entry_token(target))
        config = ShortcutConfig(True, mode="pinned", targets=(target,), direct_run=True)
        destinations, requests = [], []
        self.bridge.navigate.connect(destinations.append)
        self.bridge.shellRunRequested.connect(lambda *args: requests.append(args))
        with patch("ddtool.workbench.IS_MACOS", False), patch("ddtool.workbench.apply_integration", return_value=None), \
                patch.object(self.bridge, "_run_action") as execute:
            self.assertEqual(self.bridge.saveShellConfig(config.values()), "")
            self.assertTrue(ShortcutConfig.load(self.directory / "shell-shortcuts.json").direct_run)
            self.bridge.activate_shell(request)
            execute.assert_called_once()
            self.assertEqual(execute.call_args.args[1], self.directory)
            self.assertEqual((destinations, requests), ([], []))
            self.bridge.activate_shell(Activation("directory", str(self.directory), entry_token("power")))
            self.bridge.activate_shell(Activation("directory", str(self.directory / "missing"), entry_token(target)))
            self.assertEqual(execute.call_count, 1)
            self.assertEqual(self.bridge.saveAction(action, "编译", "echo changed", "zsh", "auto", False), action)
            self.assertFalse(self.bridge.shellConfig["direct_run"])
            self.bridge.activate_shell(request)
            self.assertEqual(execute.call_count, 1)
            self.assertEqual(requests, [("编译", str(self.directory))])
