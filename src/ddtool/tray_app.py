from __future__ import annotations

import hashlib
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QLockFile, QMetaObject, QObject, QTimer, Qt, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ddtool.config import APP_NAME, APP_TITLE, get_config_dir
from ddtool.hotkeys import HotkeyService
from ddtool.local_activation import receive_activations, send_activation
from ddtool.quick_actions import MenuTree
from ddtool.resources import bundled_icon_png
from ddtool.shell_shortcuts import Activation, ShortcutConfig
from ddtool.workbench import Workbench


def build_window(bridge: Workbench, warnings: list[str] | None = None) -> tuple[QQmlApplicationEngine, QQuickWindow]:
    QQuickStyle.setStyle("Basic")
    engine = QQmlApplicationEngine()
    if warnings is not None:
        engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    engine.rootContext().setContextProperty("workbench", bridge)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        raise RuntimeError("Could not load the DDTool workbench.")
    return engine, roots[0]


class Desktop:
    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.bridge = Workbench()
        self.engine, self.window = build_window(self.bridge)
        self.menu = QMenu()
        self.tray = QSystemTrayIcon(app.windowIcon(), app)
        self.tray.setToolTip(APP_TITLE)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._activate)
        self.bridge.actionsChanged.connect(self._rebuild_menu)
        self.bridge.actionsChanged.connect(self._sync_hotkeys)
        self.bridge.navigate.connect(self.show)
        self.window.setProperty("canHide", QSystemTrayIcon.isSystemTrayAvailable())
        self.window.quitRequested.connect(app.quit)
        self.hotkeys = None
        try:
            self.hotkeys = HotkeyService(app)
            self.hotkeys.activated.connect(self.bridge.activateKey)
            self.bridge.paletteRequested.connect(self.open_launcher)
            self.bridge.check_hotkey = self.hotkeys.check_available
            self.bridge.hotkeyRecordingChanged.connect(self._pause_hotkeys)
        except OSError:
            self.hotkeys = None
        self._rebuild_menu()
        self._sync_hotkeys()
        if self.window.property("canHide"):
            self.tray.show()

    def open_launcher(self):
        QMetaObject.invokeMethod(self.window, "quickSearch", Qt.QueuedConnection)

    def show(self, page: str = "") -> None:
        if page:
            self.window.setProperty("page", page)
        if self.window.windowState() == Qt.WindowState.WindowMinimized:
            self.window.showNormal()
        else:
            self.window.show()
        self.window.raise_()
        self.window.requestActivate()

    def activate(self, activation: Activation) -> None:
        if activation.scope:
            self.bridge.activate_shell(activation)
        else:
            self.show()

    def _activate(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show()

    def _rebuild_menu(self) -> None:
        self.menu.clear()
        self.menu.addAction("打开工作台", lambda: self.show())
        self.menu.addSeparator()
        phone = self.menu.addMenu("手机工具")
        for label, operation in (("手机镜像", "mirror"), ("快捷截屏", "screenshot"),
                                 ("安装手机 MCP", "mcp"),
                                 ("启动网络共享", "network"), ("停止网络共享", "stop-network")):
            phone.addAction(label, lambda checked=False, value=operation: self._run_device(value))
        self.menu.addAction("防睡眠", lambda: self.show("power"))
        self.menu.addAction("推迟锁屏", self.bridge.postponeLock)
        self.menu.addAction("立即锁屏", self.bridge.lockNow)
        tree = self.bridge.tray_tree()
        if tree.has_items:
            self._add_nodes(self.menu.addMenu("快捷操作"), tree)
        self.menu.addSeparator()
        self.menu.addAction("退出豆荚工具", self.app.quit)

    def _sync_hotkeys(self) -> None:
        if self.hotkeys is None:
            return
        bindings = {item["key"]: item.get("hotkey", "") for item in self.bridge.actionItems}
        bindings[":launcher"] = self.bridge.launcherKey
        errors = self.hotkeys.sync(bindings)
        self.bridge.update_registrations(self.hotkeys.registered)
        for message in errors:
            self.bridge._record("error", f"全局快捷键注册失败：{message}")

    def _pause_hotkeys(self, paused: bool) -> None:
        if self.hotkeys is not None:
            for message in self.hotkeys.set_paused(paused):
                self.bridge._record("error", f"全局快捷键注册失败：{message}")

            if not paused:
                self.bridge.update_registrations(self.hotkeys.registered)

    def _run_device(self, operation: str) -> None:
        self.show("activity")
        self.bridge.runDevice(operation)

    def _add_nodes(self, menu: QMenu, node: MenuTree) -> None:
        for kind, value in node.entries:
            if kind == "menu":
                self._add_nodes(menu.addMenu(value), node.children[value])
            else:
                menu.addAction(value.name, lambda checked=False, key=value.id: self.bridge.runAction(key))


def _socket_name() -> str:
    key = hashlib.sha256(str(get_config_dir().resolve()).encode()).hexdigest()[:20]
    return f"ddtool-{key}"


def main() -> int:
    arguments = sys.argv[1:]
    try:
        activation = Activation.parse(arguments)
    except ValueError:
        return 2
    background = arguments == ["--background"]
    app = QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setWindowIcon(QIcon(str(bundled_icon_png())))
    app.setQuitOnLastWindowClosed(False)
    config_dir = get_config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(config_dir / "workbench.lock"))
    lock.setStaleLockTime(0)
    server_name = _socket_name()
    if not lock.tryLock(0):
        return 0 if background or send_activation(server_name, activation) else 1

    desktop = Desktop(app)
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(server_name)

    receive_activations(server, desktop.activate)
    if not server.listen(server_name):
        desktop.bridge.close()
        raise RuntimeError(server.errorString())
    if not background:
        desktop.activate(activation)
    if not desktop.window.isVisible() and not desktop.window.property("canHide"):
        desktop.show()
    QTimer.singleShot(2500, desktop.bridge.auto_check_updates)
    QTimer.singleShot(3000, desktop.bridge.run_startup_actions)
    try:
        return app.exec()
    finally:
        server.close()
        desktop.tray.hide()
        if desktop.hotkeys is not None:
            desktop.hotkeys.clear()
        QMetaObject.invokeMethod(desktop.window, "persist")
        _dispose_window(desktop.engine, desktop.window)
        desktop.bridge.close()
        lock.unlock()


def _dispose_window(engine: QQmlApplicationEngine, window: QQuickWindow) -> None:
    window.hide()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)


def ui_smoke_test() -> int:
    from unittest.mock import patch

    from PySide6.QtCore import QPointF
    from PySide6.QtTest import QTest

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QUICK_BACKEND", "software")
    app = QApplication(sys.argv)
    with (
        tempfile.TemporaryDirectory() as directory,
        patch("ddtool.config.get_config_dir", return_value=Path(directory)),
        patch("ddtool.quick_actions.get_config_dir", return_value=Path(directory)),
        patch("ddtool.workbench.get_config_dir", return_value=Path(directory)),
    ):
        bridge = Workbench()
        warnings: list[str] = []
        engine, window = build_window(bridge, warnings)
        window.resize(1000, 620)
        window.show()
        test_action = bridge.saveAction("", "冒烟/测试操作", "echo DDTool", "zsh" if bridge.mac else "cmd", "auto", False)
        if not test_action:
            warnings.append("Could not add the smoke-test action.")
        for page in ("shortcuts", "automation", "actions", "devices", "power", "activity", "settings", "context"):
            window.setProperty("page", page)
            app.processEvents()
        save_button = window.findChild(QObject, "saveShellShortcuts")
        with patch("ddtool.workbench.apply_integration") as register:
            if save_button is not None:
                QMetaObject.invokeMethod(save_button, "click")
            if not register.called:
                warnings.append("The shortcut form did not submit valid settings.")
            bridge.saveShellConfig(ShortcutConfig(True).values())
            bridge.activate_shell(Activation("finder" if bridge.mac else "directory", directory))
            app.processEvents()
            if bridge.shellDirectory != directory:
                warnings.append("The shortcut did not receive the folder context.")
        window.setProperty("page", "actions")
        app.processEvents()
        if window.findChild(QObject, "automationDialog") is None:
            warnings.append("The automation dialog was not created.")
        library = window.findChild(QObject, "library")
        library.setProperty("organizing", True)
        app.processEvents()
        group_key = bridge.editGroup("", "拖拽目标", "create")
        app.processEvents()

        def visual_child(parent, name):
            if parent.objectName() == name:
                return parent
            for child in parent.childItems():
                if found := visual_child(child, name):
                    return found
            return None

        def point_for(name, fraction=0.5):
            item = visual_child(window.contentItem(), name)
            return item.mapToScene(QPointF(item.width() / 2, item.height() * fraction)).toPoint() if item is not None else None

        source_name = f"treeDrag:a:{test_action}"
        action_key = f"a:{test_action}"
        target_name = f"treeDrop:{group_key}"
        tree_list = visual_child(window.contentItem(), "actionTreeList")
        initial_order = [item["treeKey"] for item in bridge.actionTree]
        for fraction, placement, cancel in ((0.1, "before", True), (0.9, "after", False), (0.1, "before", False), (0.5, "inside", False)):
            source = point_for(source_name)
            target = point_for(target_name, fraction)
            if source is None or target is None or tree_list is None:
                warnings.append("Could not locate the tree drag handle or drop target.")
                break
            if placement == "inside":
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=target)
                app.processEvents()
            QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=source)
            QTest.mouseMove(window, target, 30)
            if tree_list.property("placement") != placement:
                warnings.append(f"The action tree did not show the {placement} drop indicator.")
            if cancel:
                QTest.keyClick(window, Qt.Key.Key_Escape)
            QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=target)
            app.processEvents()
            order = [item["treeKey"] for item in bridge.actionTree]
            if cancel:
                if tree_list.property("dragging") or order != initial_order:
                    warnings.append("Escape did not cancel the pending move.")
            elif placement in {"before", "after"}:
                offset = -1 if placement == "before" else 1
                if order.index(action_key) != order.index(group_key) + offset:
                    warnings.append(f"The action was not dropped {placement} the target group.")
            elif placement == "inside" and not (
                any(item["treeKey"] == action_key and item["parentKey"] == group_key for item in bridge.actionTree)
                and point_for(source_name) is not None
            ):
                warnings.append("Dropping into a collapsed group did not move and reveal the action.")

        if tree_list is not None:
            scroll_groups = [bridge.editGroup("", f"滚动测试 {index + 1}", "create") for index in range(32)]
            app.processEvents()
            source = point_for(source_name)
            edge = tree_list.mapToScene(QPointF(tree_list.width() / 2, tree_list.height() - 6)).toPoint()
            original_y = tree_list.property("contentY")
            if source is None:
                warnings.append("Could not locate the action for the auto-scroll drag.")
            else:
                QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=source)
                QTest.mouseMove(window, edge, 30)
                for _ in range(60):
                    QTest.qWait(50)
                    scroll_distance = tree_list.property("contentY") - original_y
                    target_key = tree_list.property("targetKey")
                    if scroll_distance > 320 and target_key in scroll_groups:
                        break
                placement = tree_list.property("placement")
                QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=edge)
                app.processEvents()
                if scroll_distance <= 320 or target_key not in scroll_groups:
                    warnings.append(f"Dragging near the bottom did not reach a distant drop target (scrolled {scroll_distance:.0f}px, target {target_key!r}).")
                else:
                    order = [item["treeKey"] for item in bridge.actionTree]
                    offset = -1 if placement == "before" else 1
                    if order.index(action_key) != order.index(target_key) + offset:
                        warnings.append("Releasing after auto-scroll did not drop at the indicated location.")
        # Exercise the same focus and shortcut routing as a click in the editor.
        def click_control(name):
            button = visual_child(window.contentItem(), name)
            if button is None:
                raise RuntimeError(f"Missing control {name}")
            # Popup and ScrollView content may still be moving after opening.
            QTest.qWait(120)
            point = button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point)
            QTest.qWait(80)
            if name == "recordChord" and not bridge.recorder.active:
                warnings.append(f"Recorder did not start on click at {point}, button visible={button.isVisible()}.")

        library.setProperty("organizing", False)
        window.resize(900, 560)
        QTest.qWait(80)
        click_control("newAction")
        editor = window.findChild(QObject, "actionEditor")
        command = window.findChild(QObject, "draftCommand")
        command.setProperty("text", "echo draft")
        click_control("recordChord")
        QTest.keyClick(window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
        expected = "Meta+K" if bridge.mac else "Ctrl+K"
        if editor.property("hotkey") != expected or bridge.recorder.active:
            warnings.append(f"Expected {expected}, got {editor.property('hotkey')!r}, recording={bridge.recorder.active}.")
        click_control("recordChord")
        QTest.keyClick(window, Qt.Key.Key_Escape)
        if bridge.recorder.active or editor.property("hotkey") != expected or command.property("text") != "echo draft":
            warnings.append("Canceling recording changed the draft or left the recorder active.")
        # Exercise manual input and persistence at a short window height.
        if sys.platform == "win32":
            service = HotkeyService(app)
            service.activated.connect(bridge.activateKey)
            bridge.check_hotkey = service.check_available

            def sync_bindings():
                errors = service.sync({item["key"]: item["hotkey"] for item in bridge.actionItems})
                warnings.extend(errors)
                bridge.update_registrations(service.registered)

            bridge.actionsChanged.connect(sync_bindings)
            bridge.hotkeyRecordingChanged.connect(service.set_paused)
        window.findChild(QObject, "draftName").setProperty("text", "键盘测试")
        click_control("recordChord")
        QTest.keyClick(window, Qt.Key.Key_F8, Qt.ControlModifier | Qt.ShiftModifier | Qt.AltModifier)
        expected = "Meta+Alt+Shift+F8" if bridge.mac else "Ctrl+Alt+Shift+F8"
        if editor.property("hotkey") != expected:
            warnings.append("Function key chord was not captured.")
        click_control("saveDraft")
        bridge.refresh_actions()
        saved = next((item for item in bridge.actionItems if item["name"] == "键盘测试"), None)
        if not saved or saved["hotkey"] != expected or editor.property("visible"):
            warnings.append("Saved shortcut was missing after reloading the action store.")
        else:
            window.setProperty("page", "shortcuts")
            QTest.qWait(100)
            click_control("bind:" + saved["key"])
            click_control("managermanualChord")
            click_control("managershift")
            click_control("saveBinding")
            bridge.refresh_actions()
            updated = next(item for item in bridge.actionItems if item["key"] == saved["key"])
            if updated["hotkey"] != expected.replace("Shift+", ""):
                warnings.append("Manual shortcut change was not persisted.")
            if sys.platform == "win32":
                if saved["key"] not in bridge.registered:
                    warnings.append("Windows did not register the saved shortcut.")
                else:
                    import ctypes
                    from ctypes import wintypes
                    message = wintypes.MSG()
                    message.message = 0x0312
                    message.wParam = service._bindings[saved["key"]].native_id
                    feedback = []
                    bridge.tested.connect(feedback.append)
                    bridge.beginTest(saved["key"])
                    service._backend._filter.nativeEventFilter(b"windows_dispatcher_MSG", ctypes.addressof(message))
                    if not feedback or "成功" not in feedback[0]:
                        warnings.append("Windows hotkey message did not reach the test handler.")
            bridge.deleteAction(saved["key"])
        if sys.platform == "win32":
            service.clear()
        # Add both kinds of automation without leaving the schedule page.
        window.setProperty("page", "automation")
        app.processEvents()
        click_control("addSchedule")
        schedule_editor = window.findChild(QObject, "scheduleEditor")
        if not schedule_editor.property("visible") or window.property("page") != "automation":
            warnings.append("Adding automation did not open an in-place editor.")
        choices = [item for item in bridge.actionItems if not item["schedule"] and not item["runOnStartup"]]
        target = next(i for i, item in enumerate(choices, 1) if item["key"] == test_action)
        schedule_editor.findChild(QObject, "scheduleTarget").setProperty("currentIndex", target)
        click_control("commitSchedule")
        existing = next(item for item in bridge.actionItems if item["key"] == test_action)
        if existing["schedule"] != "0 9 * * *" or existing["command"] != "echo DDTool":
            warnings.append("Scheduling an existing tool failed or changed its command.")
        click_control("addSchedule")
        click_control("writeAutomationCode")
        schedule_editor.findChild(QObject, "scheduleName").setProperty("text", "自动化测试")
        script = "echo first\necho second"
        schedule_editor.findChild(QObject, "scheduleCode").setProperty("text", script)
        click_control("commitSchedule")
        bridge.refresh_actions()
        created = next((item for item in bridge.actionItems if item["name"] == "自动化测试"), None)
        if not created or created["schedule"] != "0 9 * * *" or created["command"] != script:
            warnings.append("The inline script and its schedule did not persist together.")
        if created:
            window.setProperty("page", "actions")
            QTest.qWait(150)
            tile = visual_child(window.contentItem(), "toolTile:" + created["key"])
            if not tile or tile.height() > 80 or not visual_child(window.contentItem(), "toolGroup:g:自动化"):
                warnings.append("The new automation was not shown in the compact grouped grid.")
            bridge.deleteAction(created["key"])
        if "kjjp" not in bridge.searchTerms("快捷截屏", ""):
            warnings.append("Pinyin initials were not indexed.")
        window.setProperty("page", "actions")
        app.processEvents()
        QMetaObject.invokeMethod(window, "openPalette")
        app.processEvents()
        palette = window.findChild(QObject, "commandPalette")
        if palette is None or not palette.property("visible"):
            warnings.append("The command palette did not open.")
        QTest.keyClick(window, Qt.Key.Key_Escape)
        bridge.deleteAction(test_action)
        if tree_list is not None:
            for key in scroll_groups:
                bridge.editGroup(key, "", "remove")
        bridge.setAppearance("light", "blue", True)
        app.processEvents()
        bridge.setAppearance("dark", "mint", False)
        snapshot = os.environ.get("DDTOOL_UI_SNAPSHOT")
        if snapshot:
            window.resize(1120, 740)
            app.processEvents()
            window.grabWindow().save(snapshot)
        _dispose_window(engine, window)
        bridge.close()
        marker = os.environ.get("DDTOOL_UI_SMOKE_RESULT")
        if marker:
            Path(marker).write_text("\n".join(warnings) if warnings else "OK", encoding="utf-8")
        if warnings and sys.stderr is not None:
            print("\n".join(warnings), file=sys.stderr)
        return int(bool(warnings) or not bridge.actionItems)
