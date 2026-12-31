"""ADB operations for the selected mirror, separate from legacy single-phone tools."""
from pathlib import Path
import re
import os
import shutil
import time
import shlex
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from uuid import uuid4
from ddtool import file_tools, mobile_files

from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QMimeData, Qt
from PySide6.QtGui import QDesktopServices, QDrag, QGuiApplication

from ddtool.platform import subprocess_creation_flags
from ddtool.resources import find_executable


def no_clobber(path):
    q = shlex.quote(path)
    return f'if [ -e {q} ] || [ -L {q} ]; then echo "已存在同名项目" >&2; exit 1; fi; '


def compatible(name):
    return (name not in ("", ".", "..") and "/" not in name and "\\" not in name
            and not (os.name == "nt" and (":" in name or Path(name).is_reserved())))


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
    timeout = 1800 if args[0] in {"pull", "push"} else 180
    if args[0] == "shell" and "cp -Rn " not in args[1]:
        timeout = 15
    result = subprocess.run([str(adb), "-s", serial, *args], timeout=timeout,
                            creationflags=subprocess_creation_flags(), capture_output=True)
    out = result.stdout.decode(errors="replace").rstrip("\r\n")
    if result.returncode or out.startswith(("Failure [", "Error:")):
        raise RuntimeError(result.stderr.decode(errors="replace").strip() or out or "设备操作失败")
    return out


def information(serial):
    # One shell round trip even on Wi-Fi.
    props = {"品牌": "ro.product.brand", "制造商": "ro.product.manufacturer", "设备代号": "ro.product.device",
             "API 等级": "ro.build.version.sdk", "安全补丁": "ro.build.version.security_patch",
             "系统构建": "ro.build.display.id", "处理器": "ro.soc.model", "架构": "ro.product.cpu.abilist",
             "硬件平台": "ro.hardware", "启动加载器": "ro.bootloader"}
    probe = "; ".join(f"echo {prop}=$(getprop {prop})" for prop in props.values())
    out = command(serial, "shell", "getprop ro.product.model; getprop ro.build.version.release; "
                  "dumpsys battery; df -k /data; ip -o -4 addr show scope global; "
                  "wm size; wm density; head -3 /proc/meminfo; uname -r | sed 's/^/kernel=/'; " + probe)
    lines = out.splitlines()
    battery = re.search(r"\blevel:\s*(\d+)", out)
    disk = re.search(r"^\S+\s+(\d+)\s+\d+\s+(\d+)\s+\d+%", out, re.M)
    ips = re.findall(r"^\d+:\s+(\S+)\s+inet\s+([\d.]+)", out, re.M)
    fields = dict(re.findall(r"^([a-z._]+)=(.+)$", out, re.M))
    extra = [(label, fields.get(prop, "不可用")) for label, prop in props.items()]
    for label, pattern, unit, divisor in [
        ("屏幕分辨率", r"Physical size: (\S+)", "", 0), ("屏幕密度", r"Physical density: (\d+)", " dpi", 0),
        ("电池温度", r"temperature: (-?\d+)", " °C", 10), ("电压", r"voltage: (\d+)", " mV", 0),
        ("总内存", r"MemTotal:\s+(\d+)", " GiB", 1048576), ("可用内存", r"MemAvailable:\s+(\d+)", " GiB", 1048576),
        ("内核", r"kernel=(.+)", "", 0),
    ]:
        match = re.search(pattern, out)
        value = (str(round(int(match[1]) / divisor, 2)) if divisor else match[1]) + unit if match else "不可用"
        extra.append((label, value))
    return [{"label": key, "value": value} for key, value in [
        ("设备型号", lines[0] if lines else "未知"), ("序列号", serial),
        ("Android 版本", lines[1] if len(lines) > 1 else "未知"),
        ("电池电量", battery[1] + "%" if battery else "未知"),
        ("数据分区", f"可用 {int(disk[2])/1048576:.1f} / {int(disk[1])/1048576:.1f} GiB" if disk else "未知"),
        *extra,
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


def file_rows(serial, folder):
    # Use a single directory listing, with a fallback for old toybox implementations.
    raw = command(serial, "shell", "ls -lan " + shlex.quote(folder + "/"))
    rows = []
    for line in raw.splitlines():
        match = re.match(r"^([-d])\S*\s+\d+\s+\S+\s+\S+\s+(\d+)\s+(\d{4}-\d\d-\d\d \d\d:\d\d) (.+)$", line)
        if not match:
            continue
        kind, size, date, name = match.groups()
        if name not in (".", "..") and "/" not in name:
            rows.append(dict(label=name, directory=kind == "d", bytes=int(size), date=date))
    return sorted(rows, key=lambda r: (not r["directory"], r["label"].casefold())) or entries(serial, folder)


def app_rows(serial, labels, system):
    option = "-s" if system else "-3"
    out = command(serial, "shell", f"pm list packages {option} --user 0 -f -U -i --show-versioncode; echo DDPROCESSES; ps -A -o NAME")
    raw, _, processes = out.partition("DDPROCESSES")
    active = {name.strip().partition(":")[0] for name in processes.splitlines()}
    rows = []
    for line in raw.splitlines():
        m = re.match(r"package:(?:(/.*?\.apk)=)?([\w.]+)(?:\s|$)", line)
        if not m:
            continue
        path, package = m.groups()
        fields = dict(re.findall(r"(uid|versionCode|installer)[:=](\S+)", line))
        rows.append(dict(label=package, title=(labels.lookup(package) if labels else "") or package,
                         path=path or "", system=system, running=package in active, **fields))
    if not rows and not system:
        return packages(serial)
    return sorted(rows, key=lambda r: r["title"].casefold())


def packages(serial):
    raw = command(serial, "shell", "pm list packages -3 --user 0")
    return [{"label": name} for name in sorted(re.findall(r"^package:([\w.]+)$", raw, re.M))]


class MobileManager(QObject):
    changed = Signal()
    noteChanged = Signal()
    previewReady = Signal(str, str, str)
    _prepared = Signal(int, str, str, str)
    _result = Signal(int, object, str, str)

    def __init__(self, view):
        super().__init__(view)
        self._generation = 0
        self._temp = None
        self._cached = {}
        self._prepared.connect(self._present)
        self._system = False
        self._result.connect(self._apply)
        self.changed.connect(self.noteChanged.emit)
        self.reset()

    def close(self):
        if self._temp:
            self._temp.cleanup()
            self._temp = None

    def reset(self):
        self._generation += 1
        self._staged = []
        self._cut = False
        self._cached.clear()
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

    @Property(str, notify=noteChanged)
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
        labels = getattr(view.session, "app_labels", None)
        system = self._system
        self._cached.clear()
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
                    rows = file_rows(serial, folder)
                    for item in rows:
                        item["kind"] = "文件夹" if item["directory"] else mobile_files.category(item["label"])
                        item["external"] = not item["directory"] and Path(item["label"]).suffix.lower() in mobile_files.EXTERNAL
                elif section == "apps":
                    rows = app_rows(serial, labels, system)
                else:
                    rows = information(serial)
                self._result.emit(generation, rows, folder, message or "")
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile, ET.ParseError) as exc:
                self._result.emit(generation, None, folder, (message + " " + str(exc)).strip())

        view.parent()._submit("手机管理", work, quiet=True)

    @Slot(str)
    def load(self, section):
        self._run(section, self._folder)

    @Slot(bool)
    def showSystem(self, system):
        self._system = system
        self.load("apps")

    @Slot(int)
    def ancestor(self, depth):
        if self._section == "files" and depth >= 1:
            self._run("files", "/".join(self._folder.split("/")[:depth+1]))

    def _item(self, name):
        return next((row for row in self._rows if row["label"] == name), {})

    @Slot(str)
    def enter(self, name):
        if name == "..":
            folder = self._folder.rpartition("/")[0] or "/sdcard"
        elif self._section == "files" and self._item(name).get("directory"):
            folder = self._folder + "/" + name
        else:
            return
        self._run("files", folder)

    @Slot(str, bool)
    def application(self, package, remove):
        if self._section != "apps" or not self._item(package) or (remove and self._item(package).get("system")):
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
        if self._section != "files" or not url.isLocalFile() or self._item(name).get("directory") is not False:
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

    @Slot(str, str)
    def appTool(self, package, operation):
        row = self._item(package)
        if not row or self._section != "apps" or not re.fullmatch(r"[\w.]+", package):
            return
        if operation == "details":
            view = self.parent()
            if not view.ready or not view.android or view.parent().busy:
                return
            serial = view.device
            generation = self._generation
            info = [row.get("title", package), package, "版本代码 " + row.get("versionCode", "—"),
                    "UID " + row.get("uid", "—"), "安装来源 " + row.get("installer", "—"),
                    row.get("path", ""), "进程运行中" if row.get("running") else "未检测到进程"]

            def details():
                try:
                    raw = command(serial, "shell", f"dumpsys package {package}")
                    for key, label in (("versionName", "版本"), ("targetSdk", "目标 SDK"), ("minSdk", "最低 SDK"),
                                       ("firstInstallTime", "首次安装"), ("lastUpdateTime", "上次更新")):
                        found = re.search(r"\b" + key + r"=([^\n]+)" if key.endswith("Time") else
                                          r"\b" + key + r"=(\S+)", raw)
                        if found:
                            info.append(label + " " + found[1])
                    permissions = sorted(set(re.findall(r"android\.permission\.[A-Z_]+", raw)))
                    if permissions:
                        info.append("相关权限（含未授权）\n" + "\n".join(permissions))
                except (RuntimeError, OSError, subprocess.SubprocessError):
                    info.append("当前设备无法读取详细权限")
                self._prepared.emit(generation, "details", package, "\n".join(info))

            view.parent()._submit("应用详情", details, quiet=True)
            return
        if operation == "settings":
            self._run("apps", self._folder, lambda serial: command(
                serial, "shell", "am start --user 0 -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:" + package))
        elif operation == "stop" and not row.get("system"):
            self._run("apps", self._folder, lambda serial: command(serial, "shell", "am force-stop --user 0 " + package))

    @Slot("QVariantList")
    def uploadMany(self, urls):
        paths = [Path(QUrl(url).toLocalFile()) for url in urls if QUrl(url).isLocalFile()]
        if self._temp and any(p.is_relative_to(self._temp.name) for p in paths):
            self._set_note("请拖到电脑上的文件夹")
            return
        if not paths or self._section not in ("files", "apps"):
            return
        folder, section = self._folder, self._section

        def send(serial):
            for index, path in enumerate(paths, 1):
                if path.is_symlink() or not path.exists():
                    raise RuntimeError(f"第 {index} 项无效或为符号链接")
                if section == "apps":
                    if not path.is_file() or path.suffix.lower() != ".apk":
                        raise RuntimeError("只能安装 APK 文件")
                    command(serial, "install", "-r", str(path))
                else:
                    if path.is_dir() and any(p.is_symlink() for p in path.rglob("*")):
                        raise RuntimeError("文件夹包含符号链接，请移除后重试")
                    command(serial, "push", str(path), folder + "/")
            return f"已处理 {len(paths)} 项"

        self._run(section, folder, send)

    @Property(int, notify=changed)
    def stagedCount(self):
        return len(self._staged)

    @Slot(str)
    def jump(self, name):
        if self._section == "files" and name in {"Download", "DCIM", "Pictures", "Movies", "Music", "Documents", ".DDToolTrash"}:
            self._run("files", "/sdcard/" + name)

    @Slot("QStringList", result="QVariantList")
    def toolsFor(self, names):
        if self._section != "files" or not names:
            return []
        files = {row["label"] for row in self._rows if not row.get("directory")}
        if not files.issuperset(names):
            return []
        keys = file_tools.file_keys(Path(names[0]))
        if len(names) > 1:
            common = set(keys) - {"apk", "vinfo", "dimensions", "lines", "verify"}
            for name in names[1:]:
                common.intersection_update(file_tools.file_keys(Path(name)))
            keys = [key for key in keys if key in common]
        return [dict(key=k, label=file_tools.LABELS[k]) for k in keys]

    @Slot(str, "QStringList", str)
    def manage(self, op, names, value):
        if self._section != "files" or self.parent().parent().busy:
            return
        folder = self._folder
        if any(not self._item(n) or n in ("", ".", "..") or "/" in n or "\0" in n for n in names):
            self._set_note("选择已失效，请刷新")
            return
        if op == "cancel":
            self._staged = []
            self._note = ""
            self.changed.emit()
            return
        paths = [folder + "/" + n for n in names]
        if op in {"copy", "cut"}:
            self._staged = paths
            self._cut = op == "cut"
            self._set_note(f"已选择 {len(paths)} 项，请进入目标目录粘贴")
            self.changed.emit()
            return
        if op in {"mkdir", "rename", "new"}:
            if not value.strip() or value in (".", "..") or re.search(r'[/\\\x00-\x1f:*?"<>|]', value):
                self._set_note("请输入有效名称，不能包含路径分隔符")
                return
            if op == "rename" and len(paths) != 1:
                return
        elif op == "paste":
            paths = self._staged
            op = "move" if self._cut else "duplicate"
            if self._cut:
                self._staged = []
            if not paths:
                return
        elif op != "trash" or not paths:
            return
        trash = "/sdcard/.DDToolTrash"
        target = trash if op == "trash" else folder
        quote = shlex.quote

        def act(serial):
            def shell(script):
                return command(serial, "shell", script)

            if op == "mkdir":
                shell("mkdir " + quote(folder + "/" + value))
                return "已创建文件夹"
            if op == "new":
                shell("set -C; : > " + quote(folder + "/" + value))
                return "已创建文件"
            if op == "trash":
                shell("mkdir -p " + quote(trash))
            for index, src in enumerate(paths):
                dest = target + "/" + (value if op == "rename" else src.rsplit("/", 1)[1])
                if dest == src or dest.startswith(src + "/"):
                    raise RuntimeError("不能放入原位置或自身子目录")
                tool = "cp -Rn" if op == "duplicate" else "mv -n"
                try:
                    shell(no_clobber(dest) + f"{tool} {quote(src)} {quote(dest)}")
                except RuntimeError as error:
                    raise RuntimeError(f"已完成 {index} 项，{src}：{error}") from error
            return f"已处理 {len(paths)} 项" + ("，可在回收站剪切还原" if op == "trash" else "")

        self._run("files", folder, act)

    @Slot("QStringList", str)
    def processFiles(self, names, key):
        if key not in {item["key"] for item in self.toolsFor(names)}:
            return
        folder = self._folder
        generation = self._generation
        if not all(compatible(name) for name in names):
            self._set_note("文件名不适用于本机，请先重命名")
            return

        def process(serial, name):
            remote = folder + "/" + name
            with tempfile.TemporaryDirectory(prefix="ddtool-process-") as tmp:
                source = Path(tmp) / name
                command(serial, "pull", remote, str(source))
                if source.is_symlink() or not source.is_file():
                    raise RuntimeError("只支持普通文件")
                result = file_tools.run(source, key, serial)
                outputs = [p for p in Path(tmp).iterdir() if p != source]
                if not outputs:
                    if key in {"vinfo", "dimensions", "lines", "verify"}:
                        self._prepared.emit(generation, "content", name, result)
                    return result
                output, = outputs
                dest = folder + "/" + output.name
                staging = folder + "/.ddtool-" + uuid4().hex
                command(serial, "shell", no_clobber(dest) + ":")
                try:
                    command(serial, "push", str(output), staging)
                    command(serial, "shell", no_clobber(dest) + f"mv -n {shlex.quote(staging)} {shlex.quote(dest)}")
                finally:
                    command(serial, "shell", "rm -f " + shlex.quote(staging))
                return "已保存到 " + dest

        def act(serial):
            if len(names) == 1:
                return process(serial, names[0])
            report = []
            failures = 0
            for name in names:
                try:
                    result = process(serial, name)
                except (RuntimeError, OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
                    failures += 1
                    result = "失败：" + str(exc)
                report.append(f"{name}  ·  {result}")
            self._prepared.emit(generation, "content", "批量处理结果", "\n".join(report))
            return f"批量处理结束，共 {len(names)} 项，失败 {failures} 项"

        self._run("files", folder, act)

    @Slot(str, str)
    def inspectFile(self, name, mode):
        if mode in {"hex", "text", "external"} and self._item(name).get("directory") is False:
            if mode == "external" and Path(name).suffix.lower() not in mobile_files.EXTERNAL:
                return
            self._fetch(name, mode)

    @Slot(str, bool)
    def prepare(self, name, drag):
        self._fetch(name, "drag" if drag else "preview")

    def _fetch(self, name, mode):
        drag = mode == "drag"
        view = self.parent()
        row = self._item(name)
        if not row or not view.ready or not view.android or self._section != "files" or view.parent().busy:
            return
        if row["directory"] and not drag:
            self.enter(name)
            return
        if not compatible(name):
            self._set_note("此文件名不适用于本机，请使用另存为")
            return
        if mode == "preview":
            mode = mobile_files.open_mode(name)
        cache = self._cached.get(name)
        if mode in {"image", "external", "drag"} and cache and time.monotonic() - cache[0] < 60 and Path(cache[1]).exists():
            self._present(self._generation, mode, name, cache[1])
            return
        generation, serial = self._generation, view.device
        remote = self._folder + "/" + name
        self._set_note("正在准备拖出，请按住鼠标…" if drag else "正在读取预览…")

        if self._temp is None:
            self._temp = tempfile.TemporaryDirectory(prefix="ddtool-files-", ignore_cleanup_errors=True)

        def fetch():
            folder = Path(tempfile.mkdtemp(dir=self._temp.name))
            local = folder / name
            try:
                if row.get("bytes", 0) > shutil.disk_usage(folder).free:
                    raise RuntimeError("本机空间不足")
                command(serial, "pull", remote, str(local))
                if local.is_symlink() or not (local.is_file() or (row["directory"] and local.is_dir())):
                    raise RuntimeError("未获取到有效文件")
                if local.is_dir() and any(p.is_symlink() for p in local.rglob("*")):
                    raise RuntimeError("不支持拖出含符号链接的目录")
                kind = mobile_files.sniff(local) if mode == "preview" else mode
                if kind in {".pdf", ".mp3", ".mp4", ".m4a", ".flac", ".ogg"}:
                    # Only rename the temporary copy; never cache it as a drag source.
                    renamed = local.rename(local.with_name(local.name + kind))
                    self._prepared.emit(generation, "detected", name, str(renamed))
                elif kind == "raster":
                    rendered = mobile_files.raster(local)
                    self._prepared.emit(generation, "raster", name, str(rendered))
                elif kind in {"text", "hex", "preview"}:
                    text = mobile_files.preview(local, kind)
                    shutil.rmtree(folder, ignore_errors=True)
                    self._prepared.emit(generation, "content", name, text)
                else:
                    self._prepared.emit(generation, kind, name, str(local))
            except Exception as exc:
                # Third-party image, archive and document parsers raise different errors.
                shutil.rmtree(folder, ignore_errors=True)
                self._prepared.emit(generation, "error" if drag else "unavailable", name, str(exc) or "格式不受支持")

        view.parent()._submit("准备文件", fetch, quiet=True)

    def _set_note(self, text):
        self._note = text
        self.noteChanged.emit()

    @Slot(int, str, str, str)
    def _present(self, generation, mode, name, path):
        if generation == self._generation and mode == "details" and self._section == "apps":
            self.previewReady.emit("应用详情", path, "")
            return
        if generation != self._generation or self._section != "files":
            return
        if mode == "content":
            self.previewReady.emit(name, path, "")
            self._set_note("已读取 " + name)
            return
        if mode == "unavailable":
            self.previewReady.emit(name, "无法预览：" + path + "\n可另存到电脑，或右键选择文本、十六进制查看。", "")
            self._set_note("无法预览 " + name)
            return
        if mode == "error":
            self._set_note(path)
            return
        if mode not in {"raster", "detected"}:
            self._cached[name] = (time.monotonic(), path)
        url = QUrl.fromLocalFile(path)
        if mode == "drag":
            window = QGuiApplication.focusWindow()
            if not window or not QGuiApplication.mouseButtons() & Qt.LeftButton:
                self._set_note("文件已就绪，请再次拖出")
                return
            drag = QDrag(window)
            mime = QMimeData()
            mime.setUrls([url])
            drag.setMimeData(mime)
            self._set_note("拖到电脑文件夹后松开")
            result = drag.exec(Qt.CopyAction)
            drag.deleteLater()
            self._set_note("已拖出 " + name if result == Qt.CopyAction else "已取消拖出")
            return
        if mode in {"image", "raster"}:
            self.previewReady.emit(name, "", url.toString())
        elif mode in {"external", "detected"} and not QDesktopServices.openUrl(url):
            self.previewReady.emit(name, "电脑没有可用的默认应用，请另存后选择应用打开。", "")
            self._set_note("请先设置电脑上的默认应用")
            return
        self._set_note("已打开 " + name)
