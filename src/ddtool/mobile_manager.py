"""ADB operations for the selected mirror, separate from legacy single-phone tools."""
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl

from ddtool.platform import subprocess_creation_flags
from ddtool.resources import find_executable


def devices(rows):
    result = []
    for row in rows:
        if len(row) >= 2 and row[1] == "device":
            model = next((s[6:].replace("_", " ") for s in row if s.startswith("model:")), "Android")
            result.append(dict(key=row[0], label=f"{model} · {row[0]}", model=model))
    return result


def command(serial, *args):
    adb = find_executable("adb")
    if not adb or not serial:
        raise RuntimeError("请先连接手机")
    result = subprocess.run([str(adb), "-s", serial, *args], timeout=180 if args[0] != "shell" else 15,
                            creationflags=subprocess_creation_flags(), capture_output=True)
    out = result.stdout.decode(errors="replace").rstrip("\r\n")
    if result.returncode or out.startswith(("Failure [", "Error:")):
        raise RuntimeError(result.stderr.decode(errors="replace").strip() or out or "设备操作失败")
    return out


def information(serial):
    # One shell round trip even on Wi-Fi.
    out = command(serial, "shell", "getprop ro.product.model; getprop ro.build.version.release; "
                  "dumpsys battery; df -k /data; ip -o -4 addr show scope global")
    lines = out.splitlines()
    battery = re.search(r"\blevel:\s*(\d+)", out)
    disk = re.search(r"^\S+\s+(\d+)\s+\d+\s+(\d+)\s+\d+%", out, re.M)
    ips = re.findall(r"^\d+:\s+(\S+)\s+inet\s+([\d.]+)", out, re.M)
    return [{"label": key, "value": value} for key, value in [
        ("设备型号", lines[0] if lines else "未知"), ("序列号", serial),
        ("Android 版本", lines[1] if len(lines) > 1 else "未知"),
        ("电池电量", battery[1] + "%" if battery else "未知"),
        ("数据分区", f"可用 {int(disk[2])/1048576:.1f} / {int(disk[1])/1048576:.1f} GiB" if disk else "未知"),
        ("网络地址", "   ·   ".join(f"{name}  {ip}" for name, ip in ips) or "无 IPv4 地址"),
    ]]


def entries(serial, folder):
    raw = command(serial, "shell", "ls -1p " + shlex.quote(folder + "/"))
    items = []
    for line in raw.splitlines():
        name = line.removesuffix("/")
        if name not in ("", ".", "..") and "/" not in name:
            items.append(dict(label=name, directory=line.endswith("/")))
    return sorted(items, key=lambda item: (not item["directory"], item["label"].casefold()))


def packages(serial):
    raw = command(serial, "shell", "pm list packages -3 --user 0")
    return [{"label": name} for name in sorted(re.findall(r"^package:([\w.]+)$", raw, re.M))]


class MobileManager(QObject):
    changed = Signal()
    _result = Signal(int, object, str, str)

    def __init__(self, view):
        super().__init__(view)
        self._generation = 0
        self._result.connect(self._apply)
        self.reset()

    def reset(self):
        self._generation += 1
        self._folder = "/sdcard"
        self._section = ""
        self._rows = []
        self._note = ""
        self.changed.emit()

    @Property("QVariantList", notify=changed)
    def rows(self):
        return self._rows

    @Property(str, notify=changed)
    def folder(self):
        return self._folder

    @Property(str, notify=changed)
    def note(self):
        return self._note

    @Slot(int, object, str, str)
    def _apply(self, generation, rows, folder, note):
        if generation != self._generation:
            return
        if rows is not None:
            self._rows = rows
            self._folder = folder
        self._note = note
        self.changed.emit()

    def _run(self, section, folder, action=None):
        view = self.parent()
        if not view.ready or not view.android or view.parent().busy:
            return
        serial = view.device
        generation = self._generation
        if section != self._section:
            self._section = section
            self._rows = []
        self._note = "处理中…"
        self.changed.emit()

        def work():
            message = ""
            try:
                if action:
                    message = action(serial)
                if section == "files":
                    rows = entries(serial, folder)
                elif section == "apps":
                    rows = packages(serial)
                else:
                    rows = information(serial)
                self._result.emit(generation, rows, folder, message)
            except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                self._result.emit(generation, None, folder, (message + " " + str(exc)).strip())

        view.parent()._submit("手机管理", work, quiet=True)

    @Slot(str)
    def load(self, section):
        self._run(section, self._folder)

    @Slot(str)
    def enter(self, name):
        if name == "..":
            folder = self._folder.rpartition("/")[0] or "/sdcard"
        elif self._section == "files" and {"label": name, "directory": True} in self._rows:
            folder = self._folder + "/" + name
        else:
            return
        self._run("files", folder)

    @Slot(str, bool)
    def application(self, package, remove):
        if self._section != "apps" or {"label": package} not in self._rows:
            return

        def act(serial):
            if remove:
                command(serial, "shell", f"pm uninstall --user 0 {package}")
                return "已为主用户卸载 " + package
            activity = command(serial, "shell", "cmd package query-activities --brief --components --user 0 "
                               f"-a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p {package}")
            component = next((line for line in activity.splitlines() if line.startswith(package + "/")), "")
            if not component:
                raise RuntimeError("此应用没有可启动的桌面入口")
            command(serial, "shell", "am start --user 0 -n " + shlex.quote(component))
            return "已请求启动 " + package

        self._run("apps", self._folder, act)

    @Slot(QUrl)
    def upload(self, url):
        path = Path(url.toLocalFile())
        folder, section = self._folder, self._section
        if not url.isLocalFile() or not path.is_file():
            return

        def act(serial):
            if section == "apps" and path.suffix.lower() == ".apk":
                command(serial, "install", "-r", str(path))
                return "已安装 " + path.name
            if section == "files":
                command(serial, "push", str(path), folder + "/")
                return "已发送 " + path.name
            raise RuntimeError("请选择 APK 文件")

        self._run(section, folder, act)

    @Slot(str, QUrl)
    def download(self, name, url):
        if self._section != "files" or not url.isLocalFile() or {"label": name, "directory": False} not in self._rows:
            return
        remote = self._folder + "/" + name
        destination = Path(url.toLocalFile())

        def act(serial):
            with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
                target = Path(tmp) / "download"
                command(serial, "pull", remote, str(target))
                if not target.is_file() or target.is_symlink():
                    raise RuntimeError("仅支持下载单个普通文件")
                target.replace(destination)
            return "已保存到 " + str(destination)

        self._run("files", self._folder, act)
