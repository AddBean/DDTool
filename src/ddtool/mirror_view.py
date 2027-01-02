"""Qt bridge shared by the workbench and the floating mirror window."""
import ipaddress
from pathlib import Path
import struct
import subprocess
import threading
import time

from PySide6.QtCore import QObject, QPoint, QRect, Property, Signal, Slot, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickPaintedItem

from ddtool import airplay_runtime, mirror_components
from ddtool.airplay import AirPlay
from ddtool.iphone_usb import IPhoneUSB
from ddtool.annotations import Annotations
from ddtool.ble_hid import HidControl
from ddtool.mobile_manager import MobileManager
from ddtool.gesture_replay import GestureReplay
from ddtool.mirror_record import Recording
from ddtool.mirror_session import PROFILES, Session, keypress, paste, touch
from ddtool.platform import IS_MACOS, IS_WINDOWS, subprocess_creation_flags


class MirrorSurface(QQuickPaintedItem):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QImage()

    @Slot()
    def refresh(self):
        view = QQmlEngine.contextForObject(self).contextProperty("mirrorView")
        self.image = view.display_image
        self.update()

    def paint(self, painter):
        if not self.image.isNull():
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            if self.window() and self.window().objectName() == "mirrorPopup":
                path = QPainterPath()
                path.addRoundedRect(self.boundingRect(), 14, 14)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setClipPath(path)
            painter.drawImage(self.boundingRect(), self.image)


class MirrorView(QObject):
    changed = Signal()
    frame = Signal()
    statsChanged = Signal()
    profileChanged = Signal()
    componentsChanged = Signal()
    devicesChanged = Signal()
    _message = Signal(str)
    _finished = Signal(str)
    _saved = Signal(str)
    _clipboard = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        from .phone_hub import PhoneHub
        self._phone = PhoneHub(self)
        self.frame_time = 0
        self._profile = parent._settings.value("mirror/profile", 1, type=int)
        if self._profile not in range(len(PROFILES)):
            self._profile = 1
        self._started = self._record_start = self._sample = 0
        self._frames, self._fps = 0, -1
        self._devices = []
        self._selected = ""
        self._switch = ""
        self._annotations = Annotations(self)
        self.manager = MobileManager(self)
        self.gestures = GestureReplay(self)
        self.session = None
        self.worker = None
        self.recorder = None
        self.hid = HidControl()
        self._clipboard.connect(self._copy)
        self._saved.connect(self._recorded)
        self.image = self.latest = QImage()
        self.message = ""
        self._message.connect(self._status)
        self._finished.connect(self._done)
        self.timer = QTimer(self, interval=30)
        self.timer.timeout.connect(self._refresh)

    @Property(QObject, constant=True)
    def phone(self):
        return self._phone

    @Slot(int, int, result=QRect)
    def desktopBounds(self, x, y):
        screen = QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    @Slot(result="QVariantMap")
    def floatingState(self):
        settings = self.parent()._settings
        return {key: settings.value("mirror/float/" + key, value, type=type(value))
                for key, value in dict(x=100, y=80, length=680, pinned=True, autoHide=True).items()}

    @Slot(int, int, int, bool, bool)
    def saveFloatingState(self, x, y, length, pinned, auto_hide):
        settings = self.parent()._settings
        for key, value in dict(x=x, y=y, length=length, pinned=pinned, autoHide=auto_hide).items():
            settings.setValue("mirror/float/" + key, value)

    @Property(QObject, constant=True)
    def annotations(self):
        return self._annotations

    @Property(str, notify=componentsChanged)
    def airplayDescription(self):
        return airplay_runtime.describe()

    @Property(str, notify=componentsChanged)
    def components(self):
        adb = "已就绪" if mirror_components.find_executable("adb") else "待安装"
        try:
            target, _ = mirror_components.decoder_package()
            codec = "已安装" if target.is_dir() else "待下载"
        except (OSError, RuntimeError):
            codec = "不可用"
        return f"ADB {adb}     ·     解码器{codec}"

    @Property(int, notify=profileChanged)
    def profile(self):
        return self._profile

    @profile.setter
    def profile(self, value):
        if not self.active and value in range(len(PROFILES)):
            self._profile = value
            self.parent()._settings.setValue("mirror/profile", value)
            self.profileChanged.emit()

    @Property("QStringList", constant=True)
    def profiles(self):
        return [f"{edge}px · {fps} fps" for edge, fps in PROFILES]

    @Property(str, notify=changed)
    def device(self):
        if isinstance(self.session, IPhoneUSB):
            return "iPhone · USB"
        return self.session.serial if self.android else "iPhone · AirPlay"

    @Property(str, notify=changed)
    def resolution(self):
        return f"{self.image.width()} × {self.image.height()}" if self.ready else ""

    @Property(int, notify=statsChanged)
    def fps(self):
        return self._fps

    @Property(str, notify=statsChanged)
    def elapsed(self):
        if not self.ready:
            return "00:00"
        since = self._record_start if self.recording else self._started
        minutes, seconds = divmod(int(time.monotonic() - since), 60)
        return f"{minutes:02d}:{seconds:02d}"

    @Slot()
    def rotate(self):
        if self.ready and self.android:
            self.session.commands.put(bytes([11]))

    @property
    def display_image(self):
        return self.annotations.frozen if self.annotations.group else self.image

    def _capture(self):
        if self.annotations.group and self.annotations.drafts:
            from ddtool.annotation_render import render
            return render(self.display_image, self.annotations.drafts)
        return self.display_image

    @Slot(QUrl)
    def saveScreenshot(self, url):
        if self.ready and url.isLocalFile():
            ok = self._capture().save(url.toLocalFile(), "PNG")
            self._status("截图已保存" if ok else "无法保存截图，请检查文件路径")

    @Property(bool, notify=changed)
    def active(self):
        return self.session is not None

    @Property(bool, notify=changed)
    def ready(self):
        return not self.image.isNull()

    @Property(float, notify=changed)
    def aspect(self):
        return self.image.width() / self.image.height() if self.ready else .5

    @Property(str, notify=changed)
    def status(self):
        return self.message

    @Property(bool, constant=True)
    def mac(self):
        return IS_MACOS

    @Property(bool, constant=True)
    def usb(self):
        return IS_MACOS or IS_WINDOWS

    @Slot(str)
    def _status(self, text):
        self.message = text
        self.changed.emit()

    @Property(bool, notify=changed)
    def android(self):
        return isinstance(self.session, Session)

    @Property(bool, notify=changed)
    def controllable(self):
        return bool(self.session) and not self.android and self.hid.active

    @Property(bool, notify=changed)
    def hidConnected(self):
        return self.hid.connected

    @Property(str, notify=changed)
    def hidStatus(self):
        if self.hid.connected:
            return self.hid.message + (" · 已连接反控" if self.controllable else " · 请确认是投屏手机")
        return self.hid.message

    @Slot()
    def confirmHid(self):
        if self.ready and not self.android:
            self.hid.confirm()
            self.changed.emit()

    @Slot()
    def toggleHid(self):
        if not self.session or self.android:
            return
        if self.hid.connected:
            self.hid.stop()
            self.hid.message = "蓝牙反控已关闭"
        else:
            self.hid.start(self._hid_changed)
        self._status("")

    def _hid_changed(self, message):
        self.changed.emit()

    @Property(bool, notify=changed)
    def recording(self):
        return self.recorder is not None

    @Slot(QUrl)
    def record(self, url):
        if self.ready and not self.recorder and url.isLocalFile():
            self._record_start = time.monotonic()
            self.recorder = Recording(url.toLocalFile(), self._saved.emit)
            self.recorder.submit(self.image)
            self.changed.emit()
            self.statsChanged.emit()

    @Slot()
    def finishRecording(self):
        if self.recorder:
            self.recorder.stop.set()

    @Slot(str)
    def _recorded(self, message):
        self.recorder = None
        self._status(message)
        self.statsChanged.emit()

    @Slot(bool)
    def airplay(self, require_pin):
        self._launch(AirPlay(require_pin))

    @Property("QVariantList", notify=devicesChanged)
    def devices(self):
        return self._devices

    @Property(int, notify=devicesChanged)
    def selected(self):
        return next((i for i, item in enumerate(self._devices) if item["key"] == self._selected), -1)

    @Slot(object)
    def updateDevices(self, rows):
        self._devices = rows
        if self.selected < 0 and not self.active:
            self._selected = rows[0]["key"] if len(rows) == 1 else ""
        self.devicesChanged.emit()

    @Slot(int)
    def selectDevice(self, index):
        if self.recording or self.gestures.state != "idle" or self.parent().busy or not 0 <= index < len(self._devices):
            return
        target = self._devices[index]["key"]
        if self.active:
            if self.ready and self.android and target != self.device:
                self._switch = target
                self.stop()
            return
        self._selected = target
        self.devicesChanged.emit()

    @Slot()
    def start(self):
        session = Session(self._clipboard.emit, self.profile)
        session.serial = self._selected
        self._launch(session)

    @Slot()
    def iphoneUsb(self):
        if IS_MACOS or IS_WINDOWS:
            self._launch(IPhoneUSB())

    def _launch(self, session):
        if self.active or self.parent().mirroring or self.parent().busy or self.recording:
            return
        self.session = session
        self._status("正在检测设备…")
        self.timer.start()
        self.worker = threading.Thread(target=self._run, args=(self.session,), daemon=True)
        self.worker.start()
        if not isinstance(session, Session):
            self.hid.start(self._hid_changed)
            self.changed.emit()

    def _run(self, session):
        message = "镜像已停止"
        try:
            session.run(self._message.emit, self._receive)
        except Exception as exc:
            if not session.stop.is_set():
                message = str(exc) or "连接失败，请重试"
        self._finished.emit(message)

    def _receive(self, image):
        self.latest = image

    def _refresh(self):
        image = self.latest
        if self.recorder and not image.isNull():
            self.recorder.submit(image)
        now = time.monotonic()
        if self.ready and now - self._sample >= 1:
            self._fps = round(self._frames / (now - self._sample))
            self._frames = 0
            self._sample = now
            self.statsChanged.emit()
        if image is self.image:
            return
        if not self.ready:
            self._started = self._sample = now
            self._frames, self._fps = 0, -1
        self._frames += 1
        resized = image.size() != self.image.size()
        self.frame_time = now
        self.image = image
        if resized:
            self.gestures.clear()
            self._selected = self.device if self.android else ""
            self.devicesChanged.emit()
            self._status("")
            self.statsChanged.emit()
        self.frame.emit()

    @Slot(str)
    def _done(self, message):
        self.annotations.finish_session()
        self.finishRecording()
        self.timer.stop()
        self.manager.reset()
        self.gestures.clear()
        self.hid.stop()
        self.session = None
        self.componentsChanged.emit()
        self.image = self.latest = QImage()
        self.frame.emit()
        self._status(message)
        self.statsChanged.emit()

        if self._switch:
            self._selected, self._switch = self._switch, ""
            self.devicesChanged.emit()
            self.start()

    @Slot()
    def stop(self):
        self.phone.control("stop")
        self.gestures.stop()
        if self.session:
            self.session.cancel()
            self._status("正在断开…")

    def close(self):
        self.annotations.finish_session()
        self._switch = ""
        self.hid.stop()
        self.stop()
        if self.recorder:
            self.finishRecording()
            self.recorder.worker.join(timeout=5)
        if self.worker:
            self.worker.join(timeout=4)

    @Slot(int, float, float)
    def pointer(self, action, x, y):
        self.phone.control("pause")
        if self.ready and self.android:
            if self.gestures.state == "playing":
                self.gestures.stop()
            self.annotations.invalidate()
            self.gestures.capture(action, x, y)
            self.session.commands.put(touch(action, x, y, self.image.width(), self.image.height()))
        elif self.ready and self.controllable:
            self.annotations.invalidate()
            self.hid.pointer(action, x, y)

    @Slot(int)
    def wheel(self, delta):
        if self.ready and self.controllable and delta:
            self.annotations.invalidate()
            self.hid.wheel(delta)

    @Slot(int)
    def key(self, code):
        self.phone.control("pause")
        if self.ready and self.android:
            self.annotations.invalidate()
            self.session.commands.put(keypress(code))
        elif self.ready and self.controllable:
            self.annotations.invalidate()
            if code == 3:
                self.hid.home()
            elif code == 67:
                self.hid.key(0x01000003)
            elif code == 66:
                self.hid.key(0x01000004)

    @Slot(str)
    def typeText(self, text):
        self.phone.control("pause")
        if self.ready and self.controllable and text:
            self.annotations.invalidate()
            self._status(self.hid.type_text(text) or "")
            return
        if self.ready and self.android and text:
            data = text.encode("utf8")
            if text.isascii() and len(data) <= 300:
                self.session.commands.put(struct.pack(">BI", 1, len(data)) + data)
            else:
                self.insert(text)

    @Slot(QUrl)
    def push(self, url):
        if not self.ready or not self.android or not url.isLocalFile():
            return
        path = Path(url.toLocalFile())
        serial = self.session.serial
        if not path.is_file():
            self._status("请选择单个文件")
            return

        def send():
            adb = mirror_components.find_executable("adb")
            subprocess.run([str(adb), "-s", serial, "push", str(path), "/sdcard/Download/"],
                           timeout=180, check=True, capture_output=True,
                           creationflags=subprocess_creation_flags())
            self._message.emit("已发送至手机 Download 文件夹")

        self.parent()._submit("发送文件", send)

    @Slot(str)
    def insert(self, text):
        self.phone.control("pause")
        if self.ready and self.controllable:
            self.typeText(text)
            return
        if self.ready and self.android and text:
            try:
                self.session.commands.put(paste(text))
            except ValueError as exc:
                self._status(str(exc))

    @Slot()
    def copyClipboard(self):
        if self.ready and self.android:
            self.session.commands.put(bytes((8, 0)))

    @Slot(str)
    def _copy(self, text):
        if self.ready and self.android and text:
            QGuiApplication.clipboard().setText(text)
            self._status("已复制手机剪贴板文字")

    @Slot()
    def pasteClipboard(self):
        self.insert(QGuiApplication.clipboard().text())

    @Slot()
    def screenshot(self):
        if self.ready:
            QGuiApplication.clipboard().setImage(self._capture())
            self._status("已复制截图")

    @Slot()
    def uninstall(self):
        if not self.active and not self.recording and not self.parent().busy:
            try:
                mirror_components.uninstall()
                self.componentsChanged.emit()
                self._status("已移除下载的镜像组件")
            except (OSError, RuntimeError) as exc:
                self._status(str(exc))

    @Slot()
    def iphone(self):
        if IS_MACOS:
            try:
                subprocess.run(["/usr/bin/open", "-a", "iPhone Mirroring"], check=True, timeout=4)
            except (OSError, subprocess.SubprocessError):
                self._status("无法打开 iPhone 镜像，请检查系统版本与设备支持情况")

    @Property(str, constant=True)
    def lastAddress(self):
        return self.parent()._settings.value("mirror/address", "")

    @Slot(str, str)
    def wireless(self, address, pin):
        try:
            host, port = address.strip().rsplit(":", 1)
            endpoint = f"{ipaddress.IPv4Address(host)}:{int(port)}"
            if not 0 < int(port) < 65536 or (pin and (not pin.isdigit() or len(pin) != 6)):
                raise ValueError
        except ValueError:
            self._status("请填入手机上显示的 IPv4 地址和端口，配对码为六位数字")
            return

        def connect():
            adb = mirror_components.ensure_adb(threading.Event(), self._message.emit)
            self.componentsChanged.emit()
            result = subprocess.run([str(adb), "pair" if pin else "connect", endpoint],
                                    input=(pin + "\n").encode(), capture_output=True, timeout=20,
                                    creationflags=subprocess_creation_flags())
            self._message.emit((result.stdout + result.stderr).decode(errors="replace").strip())

        if not self.active and not self.parent().busy:
            if not pin:
                self.parent()._settings.setValue("mirror/address", endpoint)
            self.parent()._submit("无线调试", connect)
