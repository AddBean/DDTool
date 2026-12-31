"""Screen edge menu and native macOS notch panel."""
import sys
from pathlib import Path

if sys.platform == "darwin":
    import AppKit as NS
    import objc
from PySide6.QtCore import QObject, Property, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine


def in_hot_edge(rect, point, edge="top"):
    if not rect.contains(point):
        return False
    if edge in ("left", "right"):
        x = rect.left() if edge == "left" else rect.right()
        return abs(point.x() - x) < 4 and abs(point.y() - rect.center().y()) <= 100
    y = rect.top() if edge == "top" else rect.bottom()
    return abs(point.y() - y) < 4 and abs(point.x() - rect.center().x()) <= 100


def on_screen_edge(screen, point, side):
    bounds = screen.geometry()
    if in_hot_edge(bounds, point, side):
        return True
    if sys.platform != "darwin":
        return False
    # A visible Dock or menu bar separates the usable edge from the display edge.
    area = screen.availableGeometry()
    return area != bounds and in_hot_edge(area, point, side)


def panel_origin(area, width, height, edge, anchor=None):
    x = area.left() + (area.width() - width) // 2
    y = area.top() + (area.height() - height) // 2
    if edge in ("left", "right"):
        if anchor is not None:
            y = max(area.top(), min(anchor, area.bottom() + 1 - height))
        x = area.left() if edge == "left" else area.right() + 1 - width
    else:
        # Top and bottom menus stay centered on the display. Anchoring to the
        # trigger would slide the whole panel sideways under the cursor.
        y = area.top() if edge == "top" else area.bottom() + 1 - height
    return x, y


MODES = ("本机菜单", "电脑远程", "手机远程", "关闭")


def screen_metrics(screen):
    frame = screen.frame()
    center = frame.origin.x + frame.size.width / 2
    height = screen.safeAreaInsets().top if hasattr(screen, "safeAreaInsets") else 0
    if height:
        left = screen.auxiliaryTopLeftArea()
        right = screen.auxiliaryTopRightArea()
        if left and right:
            start = left.origin.x + left.size.width
            return (start + right.origin.x) / 2, right.origin.x - start, height
    return center, 96, 24


def applications():
    workspace = NS.NSWorkspace.sharedWorkspace()
    apps = [app for app in workspace.runningApplications()
            if app.activationPolicy() == NS.NSApplicationActivationPolicyRegular and not app.isTerminated()]
    return sorted(apps, key=lambda a: (not a.isActive(), a.isHidden(), a.localizedName() or ""))


def windows(app):
    import ApplicationServices as ax
    if not ax.AXIsProcessTrusted():
        return []
    target = ax.AXUIElementCreateApplication(app.processIdentifier())
    ax.AXUIElementSetMessagingTimeout(target, 0.15)
    error, items = ax.AXUIElementCopyAttributeValue(target, "AXWindows", None)
    if error or not items:
        return []
    result = []
    for item in items:
        error, title = ax.AXUIElementCopyAttributeValue(item, "AXTitle", None)
        if not error:
            result.append((title or f"窗口 {len(result) + 1}", item))
    return result


class Island(QObject):
    changed = Signal()
    outside = Signal()
    message = Signal(str)

    def __init__(self, desktop):
        super().__init__(desktop.app)
        self.desktop = desktop
        desktop.bridge.powerChanged.connect(self.changed)
        self.windows = desktop.app.platformName() != "cocoa"
        self.mode = desktop.bridge.islandMode
        desktop.bridge.islandChanged.connect(self.configure)
        self.targets = []
        self.engine = QQmlApplicationEngine(self)
        context = self.engine.rootContext()
        context.setContextProperty("island", self)
        context.setContextProperty("workbench", desktop.bridge)
        context.setContextProperty("mirrorView", desktop.bridge.mirror_view)
        # A previous engine can leave unused QML type caches that hide Python slots.
        self.engine.clearComponentCache()
        self.engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Island.qml")))
        self.panel = self.engine.rootObjects()[0]
        self.panel.setProperty("windows", self.windows)
        self.poll = QTimer(self, interval=80, timeout=self.edge)
        self.panel.openedChanged.connect(self.visibility)
        if not self.windows:
            self.setup_mac()
            # Qt reapplies the standard tool-window level when focus flags change.
            self.panel.searchingChanged.connect(self.restore_mac_panel)
            self.panel.safeAreaMarginsChanged.connect(self.update_safe_area)
            self.update_safe_area()
        self.panel.widthChanged.connect(self.position)
        self.panel.heightChanged.connect(self.position)
        self.refresh = QTimer(self, singleShot=True, interval=180, timeout=self.layout)
        desktop.app.screenAdded.connect(self.watch)
        desktop.app.screenRemoved.connect(self.refresh.start)
        desktop.app.primaryScreenChanged.connect(self.refresh.start)
        for screen in desktop.app.screens():
            self.watch(screen, refresh=False)
        self.monitors = []
        if not self.windows:
            self.panel.openedChanged.connect(self.monitor)
        self.layout()
        desktop.app.aboutToQuit.connect(self.close)

    def setup_mac(self):
        view = objc.objc_object(c_void_p=int(self.panel.winId()))
        self.native = view.window()
        self.native.setHasShadow_(False)
        self.native.setHidesOnDeactivate_(False)
        self.native.setLevel_(NS.NSStatusWindowLevel + 1)
        self.native.setCollectionBehavior_(NS.NSWindowCollectionBehaviorCanJoinAllSpaces |
                                           NS.NSWindowCollectionBehaviorFullScreenAuxiliary |
                                           NS.NSWindowCollectionBehaviorIgnoresCycle)

    def update_safe_area(self):
        self.panel.setProperty("safeTop", self.panel.safeAreaMargins().top())

    def restore_mac_panel(self):
        self.setup_mac()
        if self.panel.property("searching"):
            self.native.makeKeyAndOrderFront_(None)

    def visibility(self):
        if self.poll.isActive() and not self.panel.property("opened"):
            self.panel.hide()

    def edge(self):
        point = QCursor.pos()
        if self.panel.isVisible():
            screen = self.panel.screen()
            on_trigger = screen and on_screen_edge(screen, point, self.side)
            self.edge_armed = not on_trigger
            if self.edge_armed:
                self.hover_screen = None
            if not on_trigger and not self.panel.geometry().contains(point):
                if self.desktop.app.mouseButtons() != Qt.NoButton:
                    self.panel.dismiss()
                elif not self.panel.property("pinned") and not self.panel.property("searching"):
                    self.outside_ticks += 1
                    if self.outside_ticks >= 5:
                        self.panel.autoHide()
            else:
                self.outside_ticks = 0
                self.panel.cancelHide()
            return
        screen = self.desktop.app.screenAt(point)
        if not screen or not on_screen_edge(screen, point, self.side) or self.desktop.app.mouseButtons() != Qt.NoButton:
            self.hover_screen = None
            self.edge_armed = True
        elif self.edge_armed:
            if self.hover_screen == screen:
                self.edge_armed = False
                self.show_edge(screen, point)
            else:
                self.hover_screen = screen

    def show_edge(self, screen, point):
        self.outside_ticks = 0
        # Left and right rails keep the default tab under the trigger after resize.
        axis = point.y() if self.side in ("left", "right") else point.x()
        self.anchor = axis - self.panel.property("triggerOffset")
        self.panel.setScreen(screen)
        self.panel.setProperty("opened", True)
        self.position()
        origin = self.panel.y() if self.side in ("left", "right") else self.panel.x()
        shift = self.anchor - origin if self.side in ("left", "right") else 0
        self.panel.setProperty("triggerShift", shift)
        self.panel.show()
        self.panel.raise_()

    def watch(self, screen, refresh=True):
        screen.geometryChanged.connect(self.refresh.start)
        screen.availableGeometryChanged.connect(self.refresh.start)
        if refresh:
            self.refresh.start()

    def menu(self, menu):
        if self.windows:
            menu.addAction(self.desktop._icon("panel-left"), "边缘菜单设置", lambda: self.desktop.show("settings"))
            return
        group = menu.group(self.desktop._icon("panel-left"), "灵动岛")
        for key, title in zip(("local", "remote", "touch", "off"), MODES):
            action = group.addAction(("✓  " if self.mode == key else "　 ") + title)
            action.triggered.connect(lambda checked=False, key=key: self.select(key))

    @Slot(str)
    def select(self, mode):
        self.desktop.bridge.configureIsland(mode, self.desktop.bridge.islandStyle)
        if mode != "off" and not self.windows and not self.poll.isActive():
            self.panel.setProperty("opened", True)

    def configure(self):
        self.mode = self.desktop.bridge.islandMode
        self.layout()
        QTimer.singleShot(0, self.desktop._rebuild_menu)

    def layout(self):
        self.panel.dismiss()
        self.poll.stop()
        self.side = self.desktop.bridge.islandEdge
        use_edge = self.mode == "local" and self.side != "notch"
        self.panel.setProperty("edge", self.side if use_edge else "")
        self.panel.setProperty("mode", self.mode)
        if use_edge:
            self.panel.setProperty("page", 0)
            self.anchor = None
            self.edge_armed = True
            self.hover_screen = None
            self.panel.hide()
            self.panel.setProperty("cutHeight", 36)
            self.poll.start()
            return
        if self.mode == "off":
            self.panel.hide()
            return
        screens = NS.NSScreen.screens()
        if not screens:
            return
        self.screen = screens[0]
        if self.mode == "local":
            self.screen = max(screens, key=lambda s: screen_metrics(s)[2])
        self.center, width, height = screen_metrics(self.screen)
        self.panel.setProperty("cutWidth", int(width))
        self.panel.setProperty("cutHeight", int(height))
        self.panel.setProperty("page", 0 if self.mode == "local" else 1)
        self.panel.show()
        self.position()

    def position(self):
        if self.poll.isActive():
            screen = self.panel.screen()
            if screen:
                # On Mac the top edge sits in the menu-bar/notch band so the
                # open panel can meet the hardware cutout.
                area = screen.geometry() if sys.platform == "darwin" and self.side == "top" else screen.availableGeometry()
                anchor = self.anchor if self.side in ("left", "right") else None
                self.panel.setPosition(*panel_origin(area, self.panel.width(),
                                                     self.panel.height(), self.side, anchor))
            return
        if not hasattr(self, "screen"):
            return
        frame = self.screen.frame()
        x = self.center - self.panel.width() / 2
        y = frame.origin.y + frame.size.height
        if self.mode == "touch":
            x = frame.origin.x + frame.size.width - self.panel.width() - 6
            y = frame.origin.y + (frame.size.height + self.panel.height()) / 2
        self.native.setFrameTopLeftPoint_((round(x), round(y)))

    def monitor(self):
        for token in self.monitors:
            NS.NSEvent.removeMonitor_(token)
        self.monitors.clear()
        if self.panel.property("opened"):
            mask = NS.NSLeftMouseDownMask | NS.NSRightMouseDownMask
            self.monitors = [
                NS.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(mask, self.clicked),
                NS.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(mask, self.clicked),
            ]

    def clicked(self, event):
        if not NS.NSPointInRect(NS.NSEvent.mouseLocation(), self.native.frame()):
            self.outside.emit()
        return event

    def close(self):
        self.refresh.stop()
        self.poll.stop()
        self.panel.dismiss()
        self.panel.hide()
        self.engine.deleteLater()

    @Property(str, notify=changed)
    def remaining(self):
        return self.desktop.bridge.tray_power_status()

    @Slot(result="QStringList")
    def items(self):
        self.targets = [(a, None) for a in applications()]
        return [a.localizedName() or "应用" for a, _ in self.targets]

    @Slot(int, result="QStringList")
    def activate(self, index):
        if not 0 <= index < len(self.targets):
            return []
        app, window = self.targets[index]
        if app.isTerminated():
            self.message.emit("应用已退出")
            return []
        try:
            if window is None:
                options = windows(app)
                if len(options) > 1:
                    self.targets = [(app, w) for _, w in options]
                    return [title for title, _ in options]
                if options:
                    window = options[0][1]
            app.activateWithOptions_(NS.NSApplicationActivateIgnoringOtherApps)
            if window is not None:
                import ApplicationServices as ax
                ax.AXUIElementSetAttributeValue(window, "AXMinimized", False)
                if ax.AXUIElementPerformAction(window, "AXRaise"):
                    self.message.emit("无法置顶该窗口")
        except ImportError:
            app.activateWithOptions_(NS.NSApplicationActivateIgnoringOtherApps)
        return []

    @Slot(bool, result=bool)
    def zoom(self, enlarge):
        try:
            import ApplicationServices as ax
            import Quartz as cg
        except ImportError:
            self.message.emit("请安装新版豆荚依赖")
            return False
        if not ax.AXIsProcessTrusted():
            self.message.emit("请在系统设置 → 隐私与安全 → 辅助功能中允许豆荚")
            return False
        app = NS.NSWorkspace.sharedWorkspace().frontmostApplication()
        if not app:
            return False
        for down in (True, False):
            event = cg.CGEventCreateKeyboardEvent(None, 24 if enlarge else 27, down)
            cg.CGEventSetFlags(event, cg.kCGEventFlagMaskCommand)
            cg.CGEventPostToPid(app.processIdentifier(), event)
        return True

    @Slot(str)
    def run(self, tool):
        bridge = self.desktop.bridge
        if tool == "settings":
            self.desktop.show("settings")
        elif tool == "guard":
            if bridge.powerActive:
                bridge.stopPower()
            else:
                bridge.startPower(480, "default", False)
            if not bridge.powerActive:
                self.message.emit(bridge.powerStatus)
        elif tool == "screenshot" and bridge.mirror_view.ready:
            QGuiApplication.clipboard().setImage(bridge.mirror_view.display_image)
            self.message.emit("投屏画面已复制")
        elif tool == "mirror" and bridge.mirror_view.active:
            self.desktop.show("mirror")
        else:
            self.desktop._run_tool(tool)
