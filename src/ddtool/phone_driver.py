"""Device I/O. Only reads may be retried after transport failure."""

from contextlib import suppress
import os
import re
import secrets
import time
from threading import RLock
from .mobile_manager import command
from .annotation_projects import parse_labels
from .resources import app_base_dir, bundled_scrcpy_dir, find_executable

_drivers = {}


def driver(serial):
    return _drivers.setdefault(serial, Driver(serial))


def main_display(raw):
    sections = re.split(r"Display: mDisplayId=(\d+)\b", raw)
    if len(sections) == 1:
        return raw
    return next(
        (block for index, block in zip(sections[1::2], sections[2::2]) if index == "0"),
        "",
    )


class Driver:
    def __init__(self, serial):
        self.serial = serial
        self.lock = RLock()
        self.ui = None
        self.labels = {}
        self.retry_at = 0
        self.last = time.monotonic()

    def shell(self, *args):
        return command(self.serial, "shell", *map(str, args))

    def stop(self):
        if self.ui:
            with suppress(Exception):
                self.ui.stop_uiautomator(wait=False)
            self.ui = None
        self.labels.clear()

    def dump(self):
        with self.lock:
            self.last = time.monotonic()
            if self.last >= self.retry_at:
                try:
                    if not self.ui:
                        os.environ["U2_APK_PATH"] = "/data/local/tmp/ddtool-u2-317.jar"
                        os.environ["ADBUTILS_ADB_PATH"] = str(find_executable("adb"))
                        import uiautomator2

                        self.ui = uiautomator2.connect(self.serial, timeout=6)
                    xml = self.ui.dump_hierarchy(root_in_active=True)
                    if "<hierarchy" in xml:
                        return xml
                except Exception as exc:
                    self.fallback_reason = type(exc).__name__
                self.stop()
                self.retry_at = time.monotonic() + 60
            raw = self.shell("-tt", "uiautomator dump /dev/tty")
            start = raw.find("<hierarchy")
            end = raw.find("</hierarchy>")
            if start < 0 or end < start:
                return "<hierarchy/>"
            return raw[start : end + 12]

    def foreground(self):
        raw = self.shell(
            "dumpsys window displays | grep -E 'Display: mDisplayId=|mCurrentFocus|cur=' || true"
        )
        raw = main_display(raw)
        size = re.search(r"cur=(\d+)x(\d+)", raw)
        self.display_size = tuple(map(int, size.groups())) if size else None
        hits = re.findall(r"\bu\d+\s+([\w.]+)/", raw)
        if not hits:
            raw = self.shell(
                "dumpsys activity activities | grep mResumedActivity || true"
            )
            hits = re.findall(r"\bu\d+\s+([\w.]+)/", raw)
        return hits[0] if hits else ""

    def frame_size(self):
        return getattr(self, "display_size", None) or self.size()

    def size(self):
        if self.ui:
            return self.ui.window_size()
        raw = self.shell("dumpsys window displays; wm size")
        match = re.search(r"cur=(\d+)x(\d+)", main_display(raw))
        if match:
            return tuple(map(int, match.groups()))
        sizes = re.findall(r"size: (\d+)x(\d+)", raw)
        if not sizes:
            raise ValueError("无法读取屏幕尺寸，请检查设备连接和显示状态")
        return tuple(map(int, sizes[-1]))  # wm size lists the override last.

    def launcher(self):
        text = self.shell(
            "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME"
        )
        match = re.search(r"^([\w.]+)/", text, re.M)
        return match[1] if match else None

    def package(self, name):
        if re.fullmatch(r"[a-zA-Z][\w]*(?:\.[\w]+)+", name, re.ASCII):
            return name
        if not self.labels or name not in self.labels.values():
            server = bundled_scrcpy_dir() / "scrcpy-server"
            if not server.exists():
                server = app_base_dir() / "vendor/scrcpy-win64-v4.1/scrcpy-server"
            remote = "/data/local/tmp/ddtool-apps-" + secrets.token_hex(6) + ".jar"
            command(self.serial, "push", str(server), remote)
            try:
                self.labels = parse_labels(
                    self.shell(
                        "CLASSPATH=" + remote,
                        "app_process",
                        "/",
                        "com.genymobile.scrcpy.Server",
                        "4.1",
                        "list_apps=true",
                        "cleanup=false",
                    )
                )
            finally:
                self.shell("rm", "-f", remote)
        hits = [k for k, v in self.labels.items() if v == name]
        if len(hits) != 1:
            raise ValueError("应用名称不唯一或未找到，请传包名 " + ", ".join(hits))
        return hits[0]

    def open_primary(self, pkg):
        if not re.fullmatch(r"[a-zA-Z][\w]*(?:\.[\w]+)+", pkg, re.ASCII):
            raise ValueError("应用包名无效")
        intent = [
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.LAUNCHER",
        ]
        result = self.shell(
            "cmd",
            "package",
            "resolve-activity",
            "--brief",
            "--user",
            0,
            *intent,
            "-p",
            pkg,
        )
        component = result.splitlines()[-1] if result else ""
        if not re.fullmatch(re.escape(pkg) + r"/[.\w]+", component, re.ASCII):
            raise ValueError("无法解析主实例启动入口")
        self.shell("am", "start", "-W", "--user", 0, *intent, "-n", component)

    def is_primary(self, pkg):
        raw = main_display(
            self.shell(
                "dumpsys window displays | grep -E 'Display: mDisplayId=|mCurrentFocus' || true"
            )
        )
        return bool(re.search(r"\bu0 " + re.escape(pkg) + "/", raw))

    def set_text(self, node, value):
        if not self.ui:
            raise ValueError("控件输入不可用，请检查 UIAutomator2")
        field = self.ui(focused=True)
        if not node.focused:
            raise ValueError("输入框未获得焦点")
        if field.set_text(value, timeout=0) is False:
            raise ValueError("输入未确认，请检查页面")
