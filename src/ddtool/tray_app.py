from __future__ import annotations

import hashlib
import logging
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QLockFile, QMetaObject, QObject, QTimer, Qt, QUrl
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtNetwork import QLocalServer
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from ddtool import tray_options
from ddtool.tray_menu import TrayMenu, TrayStyle
from ddtool.config import APP_NAME, APP_TITLE, get_config_dir
from ddtool.hotkeys import HotkeyService
from ddtool.local_activation import receive_activations, send_activation
from ddtool.quick_actions import MenuTree
from ddtool.resources import bundled_icon_png
from ddtool.shell_shortcuts import Activation, ShortcutConfig
from ddtool.workbench import Workbench
from ddtool.hotspot import Hotspot
from ddtool.mirror_view import MirrorSurface

qmlRegisterType(MirrorSurface, "DDTool.Mirror", 1, 0, "MirrorSurface")


def _style_workbench_frame(window: QQuickWindow) -> None:
    """Keep macOS traffic lights and round the custom Windows frame."""
    if sys.platform == "darwin" and QApplication.platformName() == "cocoa":
        import AppKit
        import objc

        view = objc.objc_object(c_void_p=int(window.winId()))
        native = view.window()
        if native is not None:
            native.setTitleVisibility_(AppKit.NSWindowTitleHidden)
            native.setTitlebarAppearsTransparent_(True)
            color = window.color()
            appearance = AppKit.NSAppearanceNameDarkAqua if color.lightnessF() < 0.5 else AppKit.NSAppearanceNameAqua
            native.setAppearance_(AppKit.NSAppearance.appearanceNamed_(appearance))
            native.setBackgroundColor_(AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(
                color.redF(), color.greenF(), color.blueF(), 1.0))
        return
    if sys.platform != "win32" or QApplication.platformName() != "windows":
        return
    import ctypes

    try:
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        hwnd = ctypes.c_void_p(int(window.winId()))
        # Windows 11: round the corners and suppress the second, system-colored
        # border. Older versions ignore these attributes.
        for attribute, setting in ((20, int(window.color().lightnessF() < 0.5)), (33, 2), (34, 0xFFFFFFFE)):
            value = ctypes.c_uint32(setting)
            set_attribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
    except (AttributeError, OSError):
        pass  # Native decorations remain available without DWM.


def build_window(bridge: Workbench, warnings: list[str] | None = None) -> tuple[QQmlApplicationEngine, QQuickWindow]:
    QQuickStyle.setStyle("Basic")
    engine = QQmlApplicationEngine()
    if warnings is not None:
        engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    from ddtool.mcp_bridge import McpBridge
    bridge.mcp = McpBridge(bridge)
    bridge.mirror_view.annotations.mcp_bridge = bridge.mcp
    engine.rootContext().setContextProperty("ddMcp", bridge.mcp)
    bridge.hotspot = Hotspot(bridge)
    engine.rootContext().setContextProperty("hotspot", bridge.hotspot)
    engine.rootContext().setContextProperty("workbench", bridge)
    engine.rootContext().setContextProperty("mirrorView", bridge.mirror_view)
    engine.rootContext().setContextProperty("mobile", bridge.mirror_view.manager)
    engine.rootContext().setContextProperty("gestures", bridge.mirror_view.gestures)
    # A previous engine can leave unused QML type caches that hide Python slots.
    engine.clearComponentCache()
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        raise RuntimeError("Could not load the DDTool workbench.")
    roots[0].colorChanged.connect(lambda: _style_workbench_frame(roots[0]))
    _style_workbench_frame(roots[0])
    return engine, roots[0]


class Desktop:
    island = None

    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.bridge = Workbench()
        self.engine, self.window = build_window(self.bridge)
        self.menu_style = TrayStyle(self.bridge)
        self.menu = TrayMenu(self.menu_style)
        self.tray = QSystemTrayIcon(app.windowIcon(), app)
        self.tray.setToolTip(APP_TITLE)
        self.tray.activated.connect(self._activate)
        self._click = QTimer(app, singleShot=True, timeout=self.open_launcher)
        self._notifying = False
        self.bridge.trayChanged.connect(self._rebuild_menu)
        self.bridge.powerChanged.connect(self._update_status)
        self.bridge.phoneChanged.connect(self._update_status)
        self.bridge.busyChanged.connect(self._notify_finished)
        self.menu.aboutToShow.connect(self._update_status)
        self.tray.messageClicked.connect(lambda: self.show("activity"))
        self._status_timer = QTimer(app, interval=10000, timeout=self._update_status)
        self._status_timer.start()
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
        if app.platformName() in ("cocoa", "windows"):
            try:
                from ddtool.island import Island
                self.island = Island(self)
            except Exception:
                logging.exception("无法启动灵动岛")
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
        if not page:
            QTimer.singleShot(0, self.bridge.offer_menu_trust)

    def activate(self, activation: Activation) -> None:
        if activation.scope:
            self.bridge.activate_shell(activation)
        else:
            self.show()

    def _activate(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # A native context menu bypasses the custom painter on macOS.
        if reason == QSystemTrayIcon.ActivationReason.Context or (
            sys.platform == "darwin" and reason == QSystemTrayIcon.ActivationReason.Trigger
        ):
            self._click.stop()
            self.menu.popup(QCursor.pos())
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._click.stop()
            self.show()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._click.start(self.app.doubleClickInterval())
        else:
            self._click.stop()

    def _rebuild_menu(self) -> None:
        for action in self.menu.actions():
            if action.menu():
                action.menu().deleteLater()
        self.menu.clear()
        header = self.menu.addAction("管理常用操作", lambda: self.show("tray"))
        header.setProperty("trayHeader", True)
        if self.island:
            self.island.menu(self.menu)
        self._status_items = []
        pins = self.bridge.trayPins
        names = {"action:" + a["key"]: a["name"] for a in self.bridge.actionItems}
        for key in pins:
            if key in names:
                self._add_tool(self.menu, key, names[key], "terminal")
            else:
                self._add_tool(self.menu, key, *tray_options.TOOLS[key])
        if pins:
            self.menu.addSeparator()
        for title, icon, tools in (("手机工具", "smartphone", tray_options.PHONE),
                                   ("电源与锁屏", "power", tray_options.POWER)):
            group = self.menu.group(self._icon(icon), title)
            for key, (name, glyph) in tools.items():
                self._add_tool(group, key, name, glyph)
        tree = self.bridge.tray_tree()
        if tree.has_items:
            self._add_nodes(self.menu.group(self._icon("terminal"), "快捷操作"), tree)
        if "hotspot" in tray_options.TOOLS and "hotspot" not in pins:
            self._add_tool(self.menu, "hotspot", *tray_options.TOOLS["hotspot"])
        if "search" not in pins:
            self._add_tool(self.menu, "search", *tray_options.TOOLS["search"])
        self.menu.addSeparator()
        self.menu.addAction(self._icon("library"), "打开工作台", lambda: self.show())
        self.menu.addAction(self._icon("settings"), "设置", lambda: self.show("settings"))
        self.menu.addSeparator()
        self.menu.addAction(self._icon("power"), "退出豆荚工具", self.app.quit)
        self._update_status()

    @staticmethod
    def _icon(name):
        return QIcon(str(Path(__file__).parent / "qml" / "icons" / (name + ".svg")))

    def _add_tool(self, menu, key, name, icon):
        label = name.replace("&", "&&")
        item = menu.addAction(self._icon(icon), label, lambda checked=False: self._run_tool(key))
        if key in ("power", "mirror", "network"):
            self._status_items.append((menu, item, key))

    def _update_status(self):
        status = {"power": self.bridge.tray_power_status(),
                  "mirror": "运行中" if self.bridge.mirroring else "",
                  "network": "共享中" if self.bridge.sharing else ""}
        for menu, item, key in self._status_items:
            if item.property("trayStatus") != status[key]:
                item.setProperty("trayStatus", status[key])
                menu.update()
        lines = [APP_TITLE]
        if self.bridge.connected:
            lines.append("上次检测：" + self.bridge.phoneStatus)
        lines.extend(tray_options.TOOLS[k][0] + " · " + v for k, v in status.items() if v)
        self.tray.setToolTip("\n".join(lines))

    def _run_tool(self, key):
        if key == "search":
            self.open_launcher()
        elif key == "mirror":
            self.show("mirror")
            self.bridge.mirror_view.start()
        elif key == "shutdown":
            self.show("power")
            self.bridge.showShutdown.emit()
        elif key in ("power", "hotspot"):
            self.show(key)
        elif key == "lock":
            self.bridge.lockNow()
        elif key == "postpone":
            self.bridge.postponeLock()
        elif self.bridge.busy:
            self.tray.showMessage(APP_TITLE, "请等待当前操作完成。")
        else:
            self._notifying = True
            if key.startswith("action:"):
                self.bridge.runAction(key.removeprefix("action:"))
            else:
                self.bridge.runDevice(key)
            self._notify_finished()

    def _notify_finished(self):
        if self._notifying and not self.bridge.busy:
            self._notifying = False
            icon = QSystemTrayIcon.MessageIcon
            if self.bridge.latestError:
                self.tray.showMessage(APP_TITLE, "操作失败，点击查看运行动态。", icon.Warning)
            else:
                message = self.bridge.latest
                if message.startswith("正在处理"):
                    message = "操作已结束，点击查看运行动态。"
                self.tray.showMessage(APP_TITLE, message, icon.Information, 2000)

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

    def _add_nodes(self, menu: TrayMenu, node: MenuTree) -> None:
        for kind, value in node.entries:
            if kind == "menu":
                self._add_nodes(menu.group(self._icon("folder"), value.replace("&", "&&")), node.children[value])
            else:
                self._add_tool(menu, "action:" + value.id, value.name, "terminal")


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
    desktop.bridge.mcp.start()
    app.aboutToQuit.connect(desktop.bridge.mcp.shutdown)
    app.aboutToQuit.connect(desktop.bridge.run_exit_actions)
    QTimer.singleShot(0, desktop.bridge.update_started)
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
        patch("ddtool.workbench.apply_integration", return_value=None),
    ):
        bridge = Workbench()
        warnings: list[str] = []
        # Exercise the installed SVG plugin and custom menu paint path on both platforms.
        style = TrayStyle(bridge)
        popup = TrayMenu(style)
        sample = popup.addAction(Desktop._icon("smartphone"), "移动开发")
        popup.ensurePolished()
        popup.resize(popup.sizeHint())
        popup.setActiveAction(sample)
        for theme, highlight in (("light", "#e4edfa"), ("dark", "#314665")):
            bridge.setAppearance(theme, "blue", False)
            image = popup.grab().toImage()
            rect = popup.actionGeometry(sample)
            point = rect.center() * image.devicePixelRatio()
            if image.pixelColor(point).name() != highlight or sample.icon().pixmap(18, 18).isNull():
                warnings.append(f"Tray menu rendering failed: {theme}")
            edge = image.pixelColor(round(8 * image.devicePixelRatio()), image.height() // 2)
            if (not popup.windowFlags() & Qt.FramelessWindowHint
                    or image.pixelColor(0, 0).alpha() or not 0 < edge.alpha() < 255):
                warnings.append(f"Expected a transparent tray corner and translucent shadow: {theme}")
        bridge.setAppearance("system", "mint", False)
        engine, window = build_window(bridge, warnings)
        window.resize(800, 535)
        window.show()
        QTest.qWait(180)
        toggle = window.findChild(QObject, "toggleRail")
        if sys.platform in ("darwin", "win32"):
            header = window.findChild(QObject, "workspaceHeader")
            back = window.findChild(QObject, "headerBack")
            search = window.findChild(QObject, "headerSearch")
            center_y = header.mapToScene(header.boundingRect().center()).y()
            for control in (back, search):
                center = control.mapToScene(control.boundingRect().center())
                if abs(center.y() - center_y) > 1:
                    warnings.append(f"Misaligned title bar control: {control.objectName()}")
            if sys.platform == "darwin":
                if not window.flags() & Qt.ExpandedClientAreaHint or back.mapToScene(QPointF()).x() < 80:
                    warnings.append("Missing clearance for macOS window controls.")
            else:
                if not window.flags() & Qt.FramelessWindowHint or header.height() < 44:
                    warnings.append("Expected a custom Windows title bar.")
                row = window.findChild(QObject, "captionButtons")
                buttons = [item for item in row.childItems() if item.objectName().startswith("caption-")]
                if [item.objectName() for item in buttons] != ["caption-minimize", "caption-maximize", "caption-close"]:
                    warnings.append("Missing Windows caption buttons.")
                right = search.mapToScene(search.boundingRect().topRight()).x()
                for button in buttons:
                    if button.mapToScene(QPointF()).x() <= right:
                        warnings.append("Windows caption controls overlap.")
                    right = button.mapToScene(button.boundingRect().topRight()).x()
                if right > window.width():
                    warnings.append("Close button extends beyond the window.")
        for mini in (False, True, False):
            toggle.click()
            QTest.qWait(180)
            if window.property("mini") != mini or not toggle.isVisible():
                warnings.append("The sidebar toggle failed in the narrow layout.")
        window.resize(1000, 620)
        test_action = bridge.saveAction("", "冒烟/测试操作", "echo DDTool", "zsh" if bridge.mac else "cmd", "auto", False)
        if not test_action:
            warnings.append("Could not add the smoke-test action.")
        for page in ("mcp", "shortcuts", "automation", "actions", "devices", "mirror", "power", "activity", "settings", "context"):
            window.setProperty("page", page)
            app.processEvents()
        save_button = window.findChild(QObject, "saveShellShortcuts")
        with patch("ddtool.workbench.apply_integration", return_value=None) as register:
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

        window.setProperty("page", "tray")
        QTest.qWait(150)
        click_control("trayAdd")
        if len(bridge.trayPins) != 5:
            warnings.append("Pinning from the tray picker failed.")
        click_control("trayUp:lock")
        if bridge.trayPins[2] != "lock":
            warnings.append("Moving a tray item up failed.")
        start = point_for("trayGrip:mirror")
        end = point_for("trayGrip:screenshot")
        QTest.mousePress(window, Qt.LeftButton, pos=start)
        for step in range(1, 11):
            QTest.mouseMove(window, start + (end - start) * (step / 10), 15)
        QTest.mouseRelease(window, Qt.LeftButton, pos=end)
        QTest.qWait(100)
        if bridge.trayPins[0] != "screenshot":
            warnings.append("Dragging a tray item failed.")
        bridge.resetTrayPins()
        window.setProperty("page", "actions")
        library.setProperty("organizing", False)
        window.resize(900, 560)
        QTest.qWait(80)
        click_control("newAction")
        editor = window.findChild(QObject, "actionEditor")
        command = window.findChild(QObject, "draftCommand")
        command.setProperty("text", "echo draft")
        publication = window.findChild(QObject, "mcpPublication")
        spec = dict(name="smoke", description="测试", params=[
            dict(key="MODE", kind="enum", options="Debug,Release", hint="构建类型")])
        if bridge.mcp.publish(test_action, spec) != dict(tool="custom", action="smoke"):
            warnings.append("New tools should default to custom.")
        spec["independent"] = False
        publication.load(test_action)
        QTest.qWait(30)
        if publication.save(test_action) or bridge.mcp.state["published"].get(test_action) != spec:
            warnings.append("MCP publication round trip failed.")
        publication.load("")
        bridge.mcp.publish(test_action, {})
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
        choices = [item for item in bridge.actionItems if not item["schedule"] and not item["runOnStartup"] and not item["events"]]
        target = next(i for i, item in enumerate(choices, 1) if item["key"] == test_action)
        schedule_editor.findChild(QObject, "scheduleTarget").setProperty("currentIndex", target)
        click_control("event_unlock")
        click_control("event_lock")
        click_control("commitSchedule")
        existing = next(item for item in bridge.actionItems if item["key"] == test_action)
        if existing["events"] != ["lock", "unlock"] or existing["schedule"] or existing["command"] != "echo DDTool":
            warnings.append("Scheduling an existing tool failed or changed its command.")
        click_control("addSchedule")
        click_control("writeAutomationCode")
        click_control("scheduleToggle")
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
            with patch.object(bridge, "_run_action") as execute:
                prompt = window.findChild(QObject, "toolRunConfirm")
                click_control("toolTile:" + created["key"])
                if not prompt.property("visible") or execute.called:
                    warnings.append("A tool card did not wait for confirmation.")
                QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(100)
                if prompt.property("visible") or execute.called:
                    warnings.append("Cancelling a tool card failed.")
                click_control("toolTile:" + created["key"])
                QMetaObject.invokeMethod(prompt, "accept")
                if execute.call_count != 1 or execute.call_args.args[0].id != created["key"]:
                    warnings.append("Confirming a card did not run the selected tool exactly once.")
            bridge.deleteAction(created["key"])
        with patch.object(bridge, "_run_action") as execute:
            QTest.qWait(150)
            click_control("toolTile:preset-phone-screenshot")
            if execute.call_count != 1 or execute.call_args.args[0].id != "preset-phone-screenshot":
                warnings.append("The screenshot tile did not run directly.")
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
            QTest.qWait(300)
            window.grabWindow().save(snapshot)
        from ddtool.updates import Release

        window.hide()
        bridge._receive_update("check", Release("v1.2.3", "test", 1024, "", "更新说明"), "")
        app.processEvents()
        update_window = window.findChild(QQuickWindow, "updateWindow")
        if not update_window or not update_window.isVisible() or window.isVisible():
            warnings.append("Update prompt is unavailable in tray mode.")
        if update_window:
            bridge._receive_update("download", None, "下载失败 " * 500)
            QTest.qWait(100)
            if update_window.height() > update_window.screen().availableGeometry().height():
                warnings.append("Long update errors push dialog controls off screen.")
            update_window.hide()
        _dispose_window(engine, window)
        bridge.close()
        marker = os.environ.get("DDTOOL_UI_SMOKE_RESULT")
        if marker:
            Path(marker).write_text("\n".join(warnings) if warnings else "OK", encoding="utf-8")
        if warnings and sys.stderr is not None:
            print("\n".join(warnings), file=sys.stderr)
        return int(bool(warnings) or not bridge.actionItems)
