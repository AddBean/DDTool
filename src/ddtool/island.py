"""macOS notch panel. Only imported by the Cocoa desktop."""
from pathlib import Path

import AppKit as NS
import objc
from PySide6.QtCore import QObject, Property, QSettings, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from ddtool.config import get_config_dir

MODES = ("本机刘海", "电脑远程", "手机远程", "关闭")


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
        self.settings = QSettings(str(get_config_dir() / "workbench.ini"), QSettings.IniFormat)
        self.mode = self.settings.value("island/mode", "local")
        self.targets = []
        self.engine = QQmlApplicationEngine(self)
        context = self.engine.rootContext()
        context.setContextProperty("island", self)
        context.setContextProperty("workbench", desktop.bridge)
        context.setContextProperty("mirrorView", desktop.bridge.mirror_view)
        self.engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Island.qml")))
        self.panel = self.engine.rootObjects()[0]
        view = objc.objc_object(c_void_p=int(self.panel.winId()))
        self.native = view.window()
        self.native.setHasShadow_(False)
        self.native.setHidesOnDeactivate_(False)
        self.native.setLevel_(NS.NSStatusWindowLevel + 1)
        self.native.setCollectionBehavior_(NS.NSWindowCollectionBehaviorCanJoinAllSpaces |
                                           NS.NSWindowCollectionBehaviorFullScreenAuxiliary |
                                           NS.NSWindowCollectionBehaviorIgnoresCycle)
        self.panel.widthChanged.connect(self.position)
        self.panel.heightChanged.connect(self.position)
        self.refresh = QTimer(self, singleShot=True, interval=180, timeout=self.layout)
        desktop.app.screenAdded.connect(self.watch)
        desktop.app.screenRemoved.connect(self.refresh.start)
        desktop.app.primaryScreenChanged.connect(self.refresh.start)
        for screen in desktop.app.screens():
            self.watch(screen)
        self.monitors = []
        self.panel.openedChanged.connect(self.monitor)
        self.layout()
        desktop.app.aboutToQuit.connect(self.close)

    def watch(self, screen):
        screen.geometryChanged.connect(self.refresh.start)
        self.refresh.start()

    def menu(self, menu):
        group = menu.group(self.desktop._icon("panel-left"), "灵动岛")
        for key, title in zip(("local", "remote", "touch", "off"), MODES):
            action = group.addAction(("✓  " if self.mode == key else "　 ") + title)
            action.triggered.connect(lambda checked=False, key=key: self.select(key))

    @Slot(str)
    def select(self, mode):
        self.mode = mode
        self.settings.setValue("island/mode", mode)
        self.layout()
        if mode != "off":
            self.panel.setProperty("opened", True)
        QTimer.singleShot(0, self.desktop._rebuild_menu)

    def layout(self):
        self.panel.dismiss()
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
        self.panel.setProperty("mode", self.mode)
        self.panel.setProperty("page", 0 if self.mode == "local" else 1)
        self.panel.show()
        self.position()

    def position(self):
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
        if tool == "guard":
            if bridge.powerActive:
                bridge.stopPower()
            else:
                bridge.startPower(480, "default", True)
            if not bridge.powerActive:
                self.message.emit(bridge.powerStatus)
        elif tool == "screenshot" and bridge.mirror_view.ready:
            QGuiApplication.clipboard().setImage(bridge.mirror_view.display_image)
            self.message.emit("投屏画面已复制")
        elif tool == "mirror" and bridge.mirror_view.active:
            self.desktop.show("mirror")
        else:
            self.desktop._run_tool(tool)
