"""Keep the device worker and the desktop mirror on their respective threads."""

from concurrent.futures import Future
from threading import Lock
import time
from PySide6.QtCore import QObject, Signal, Slot, Property, QTimer
from PIL.ImageQt import fromqimage
from .phone_driver import driver
from .phone_ocr import backend, INSTALL_HINT
from .phone_control import Session, validate, ACTIONS
from .mirror_session import keypress, paste

MODES = ("balanced", "fast", "testing")
MIRRORS = ("auto", "manual", "off")


class PhoneHub(QObject):
    request = Signal(object)
    changed = Signal()
    highlight = Signal(float, float, float, float)

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.settings = view.parent()._settings
        self.sessions = {}
        self.bindings = {}
        self.lock = Lock()
        self.progress = {}
        self.request.connect(self.dispatch)
        self.timer = QTimer(self, interval=30000)
        self.timer.timeout.connect(self.expire)
        self.timer.start()

    @Property(str, notify=changed)
    def status(self):
        serial = self.view.device
        task = self.sessions.get(serial)
        if task and task.running and task.paused.is_set():
            return "已暂停"
        return self.progress.get(serial, "")

    @Property(int, notify=changed)
    def profile(self):
        return self.settings.value("phone/profile", 0, type=int) % len(MODES)

    @Property(int, notify=changed)
    def mirror(self):
        return self.settings.value("phone/mirror", 0, type=int) % len(MIRRORS)

    @Slot(str, int)
    def configure(self, key, index):
        if key in ("mirror", "profile"):
            self.settings.setValue("phone/" + key, index)
            self.changed.emit()

    @Slot(str)
    def control(self, op):
        s = self.sessions.get(self.view.device)
        if s and s.running:
            if op == "stop":
                s.cancel.set()
            elif op == "resume":
                s.paused.clear()
            else:
                s.paused.set()
            self.changed.emit()

    def expire(self):
        for key, s in list(self.sessions.items()):
            if s.d.lock.acquire(False):
                try:
                    if s.ocr.last and time.monotonic() - s.ocr.last > 60:
                        s.ocr.close()
                        s.ocr.last = 0
                        s.draft.clear()
                        s.history.clear()
                        if s.page.source != "ui":
                            s.page.replace("", [])
                    if time.monotonic() - s.last > 300:
                        s.d.stop()
                        with self.lock:
                            self.sessions.pop(key, None)
                finally:
                    s.d.lock.release()

    @Slot(object)
    def dispatch(self, msg):
        future, serial, op, data = msg
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(self.handle(serial, op, data))
        except Exception as exc:
            future.set_exception(exc)

    def handle(self, serial, op, data):
        v = self.view
        if op == "progress":
            self.progress[serial] = data
            self.changed.emit()
            return
        if (
            op == "start"
            and not v.active
            and not v.parent().busy
            and not v.parent().mirroring
            and not v.recording
        ):
            v.updateDevices(data)
            v.selectDevice(next(i for i, r in enumerate(data) if r["key"] == serial))
            if v.selected >= 0 and v.devices[v.selected]["key"] == serial:
                v.start()
                v.parent().navigate.emit("mirror")
        ready = v.android and v.ready and v.device == serial
        if op in ("start", "status"):
            return (MODES[self.profile], MIRRORS[self.mirror], ready)
        if not ready:
            return
        if op == "preview":
            if v.frame_time >= data and not v.image.isNull():
                return fromqimage(v.image.scaled(64, 96)).convert("L").tobytes()
            return None
        if op == "image":
            return (
                fromqimage(v.image)
                if v.frame_time >= (data or 0) and time.monotonic() - v.frame_time < 0.6
                else None
            )
        if v.gestures.state != "idle" or not v.annotations.frozen.isNull():
            raise ValueError("请先停止手势或标注")
        if op == "point":
            self.highlight.emit(*data)
            return v.session.commands, v.image.width(), v.image.height()
        if op == "key":
            v.session.commands.put(keypress(data))
        if op == "paste":
            v.session.commands.put(paste(data))
        return True

    def call(self, serial, op, data=None):
        future = Future()
        self.request.emit((future, serial, op, data))
        try:
            return future.result(timeout=5)
        except TimeoutError:
            future.cancel()
            raise

    def run(self, kind, args, rows):
        client = args.get("_client", "local")
        with self.lock:
            keys = [r["key"] for r in rows]
            serial = args.get("serial") or self.bindings.get(client)
            if not serial and len(keys) == 1:
                serial = keys[0]
            if (
                serial not in keys
                and kind == "session"
                and args.get("action") == "disconnect"
            ):
                self.bindings.pop(client, None)
                if serial in self.sessions:
                    self.sessions[serial].cancel.set()
                return dict(disconnected=serial)
            if serial not in keys:
                if serial in self.sessions:
                    self.sessions[serial].cancel.set()
                raise ValueError("请指定在线 serial：" + ", ".join(keys))
            if serial not in self.sessions:
                self.sessions[serial] = Session(
                    driver(serial), lambda op, data: self.call(serial, op, data)
                )
            s = self.sessions[serial]
            if not s.d.lock.acquire(False):
                raise ValueError("设备正在执行任务")
        try:
            s.last = time.monotonic()
            op = args.get("action", "status")
            if kind == "session":
                if op == "disconnect":
                    with self.lock:
                        self.bindings.pop(client, None)
                        self.sessions.pop(serial, None)
                    s.ocr.close()
                    s.d.stop()
                    return dict(disconnected=serial)
                if op == "connect":
                    with self.lock:
                        self.bindings[client] = serial
                if "mirror" in args:
                    s.mirror = args["mirror"]
                if "profile" in args:
                    if "package" in args:
                        s.profiles[args["package"]] = args["profile"]
                    else:
                        s.profile = args["profile"]
            steps = []
            if kind == "act":
                if ("steps" in args) == ("action" in args):
                    raise ValueError("action 和 steps 二选一")
                steps = args.get("steps", [args])
                validate(steps)
            disabled = args.get("_disabled", ())
            if args.get("return") == "image" and "screenshot" in disabled:
                raise PermissionError("截图工具已禁用")
            for step in steps:
                if {"open": "launch_app", "close": "stop_app"}.get(
                    step["action"]
                ) in disabled:
                    raise PermissionError("应用管理工具已禁用")
            defaults = self.call(serial, "status")
            mirror = s.mirror or defaults[1]
            s.use_mirror = mirror != "off"
            if (
                "start_mirror" not in args.get("_disabled", ())
                and mirror == "auto"
                and (steps or op == "connect")
                and not defaults[2]
            ):
                defaults = self.call(serial, "start", rows)
            if kind == "session":
                if op in ("connect", "capabilities", "status"):
                    s.source = "ui"
                    s.refresh()
                    defaults = self.call(serial, "status")
                return dict(
                    serial=serial,
                    profile=s.profile or defaults[0],
                    profiles=s.profiles,
                    ocr=(backend() or INSTALL_HINT)
                    if "screenshot" not in disabled
                    else "disabled",
                    sources=["auto", "ui", "ocr", "hybrid"]
                    if backend() and "screenshot" not in disabled
                    else ["auto", "ui"],
                    mirror=mirror,
                    ready=defaults[2] and mirror != "off",
                    backend="UIAutomator2"
                    if s.d.ui
                    else ("ADB" if s.d.retry_at else "按需初始化"),
                    app=s.page.package,
                    actions=[
                        a
                        for a in ACTIONS
                        if (a != "type" or (defaults[2] and s.use_mirror))
                        and (a not in ("fill", "clear") or s.d.ui)
                        and {"open": "launch_app", "close": "stop_app"}.get(a)
                        not in disabled
                        and "phone_act" not in disabled
                    ],
                    hint="act 可传 steps，按文字或 @编号定位。type 追加需镜像，fill 使用控件输入。",
                )
            return s.run(args, steps, client, defaults)
        finally:
            s.d.lock.release()
