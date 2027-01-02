"""Local mirror annotations with optional Android hierarchy snapshots."""
from collections import Counter
from contextlib import suppress
from pathlib import Path
import json
import subprocess
import threading
import time
import uuid
import xml.etree.ElementTree as ET

from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QRect, QSize, QPoint
from PySide6.QtGui import QGuiApplication, QImage

from ddtool.agent_launch import (
    build_fix_prompt,
    detect_agents,
    launch_agent_in_terminal,
    write_task_file,
)
from ddtool.annotation_images import data_url, image_for, original_path, thumbnail_url
from ddtool.annotation_screen import _locate, parse_screen
from ddtool.annotation_model import STATUSES, group_key, project_name as _project, compact_prompt, locator as locator, prompt
from ddtool.config import get_config_dir
from ddtool.mobile_manager import command


def collect(serial, x, y, landscape):
    focus = "dumpsys window | grep mCurrentFocus"
    # ADB without a PTY can report success while discarding /dev/tty XML.
    from .phone_driver import driver
    device = driver(serial)
    with device.lock:
        if device.ui:
            info = command(serial, "shell", f"{focus}; wm size; wm density")
            xml = device.dump()
            return parse_screen(info + "\n" + xml + "\n" + command(serial, "shell", focus), x, y, landscape)
        raw = command(serial, "shell", "-tt", f"{focus}; wm size; wm density; uiautomator dump /dev/tty; {focus}")
    return parse_screen(raw, x, y, landscape)


class Annotations(QObject):
    changed = Signal()
    _received = Signal(str, object)
    _detected = Signal(object, str, str, int)

    def __init__(self, parent):
        super().__init__(parent)
        self.folder = get_config_dir() / "annotations"
        self.rows = []
        self.pending = {}
        self.awaiting_groups = set()
        self.group = ""
        self.frozen = QImage()
        self.session_android = False
        self.snapshot = None
        self.drafts = []
        self.undo_stack = []
        self.android_projects = {}
        self.project_map = self.folder / "android-projects"
        self.foreground = self.display_name = self.unbound_project = ""
        self._probe = None
        self._generation = 0
        self._latest_capture = ""
        self._detected.connect(self._on_detected)
        try:
            projects = json.loads(self.project_map.read_text(encoding="utf8"))
            if isinstance(projects, dict):
                self.android_projects = {k:v for k,v in projects.items() if isinstance(v,str)}
        except (OSError, ValueError):
            pass
        self.project_file = self.folder / "last-project"
        try:
            self.project = self.project_file.read_text(encoding="utf8").strip()
        except (OSError, ValueError):
            self.project = ""
        self.mcp_bridge = None
        self.agent_prefs_file = self.folder / "agent-prefs"
        self.project_dirs = {}
        self.install_projects = set()
        self.last_agent = ""
        self._agents = []
        try:
            prefs = json.loads(self.agent_prefs_file.read_text(encoding="utf8"))
            if isinstance(prefs, dict):
                projects = prefs.get("installProjects")
                if isinstance(projects, list):
                    self.install_projects = {k for k in projects if isinstance(k, str)}
                dirs = prefs.get("projectDirs")
                if isinstance(dirs, dict):
                    self.project_dirs = {k: v for k, v in dirs.items() if isinstance(k, str) and isinstance(v, str)}
                if isinstance(prefs.get("lastAgent"), str):
                    self.last_agent = prefs["lastAgent"]
        except (OSError, ValueError):
            pass
        self.current = self.app = self.message = ""
        self._last_annotation_ns = 0
        self.last_saved = ""
        self._received.connect(self._finish)
        for path in sorted(self.folder.glob("*.json"), reverse=True):
            try:
                row = json.loads(path.read_text(encoding="utf8"))
                if isinstance(row, dict) and row.get("key") == path.stem and "package" in row:
                    original_path(self.folder, row)
                    self.rows.append(row)
            except (OSError, ValueError):
                continue
        self.counter = self.folder / "last-number"
        self.number = max((r.get("number", 0) for r in self.rows), default=0)
        try:
            self.number = max(self.number, int(self.counter.read_text()))
        except (OSError, ValueError):
            pass
        for row in reversed(self.rows):
            row.setdefault("status", STATUSES[0])
            if "number" not in row:
                try:
                    self._assign(row)
                    self._write(row)
                except OSError:
                    self.message = "编号保存失败，请检查目录权限"
        if self.rows:
            self.app = _project(self.rows[0])

    def _assign(self, row):
        self.number += 1
        row["number"] = self.number
        temp = self.counter.with_suffix(".tmp")
        temp.write_text(str(self.number))
        temp.replace(self.counter)

    @Property("QVariantMap", notify=changed)
    def state(self):
        draft = self.pending.get(self.current, {})
        counts = Counter(map(group_key, self.rows))
        latest = next((r for r in self.rows if r["key"] == self.last_saved), None)
        android = getattr(self.parent(), "android", False)
        manual = self.android_projects.get(self.foreground, self.unbound_project) if android else self.project
        automatic = (self.display_name or self.foreground) if android else ""
        return dict(message=self.message, app=self.app, statuses=list(STATUSES),
                    latestKey=latest["key"] if latest else "",
                    latestNumber=f"#{latest['number']:03d}" if latest else "",
                    project=manual or automatic, manualProject=manual,
                    projectHint=(automatic or "自动识别应用") if android else "项目名（可选）",
                    frozen=bool(self.group), canUndo=bool(self.undo_stack),
                    aspect=self.frozen.width()/self.frozen.height() if self.group else 0,
                    drafts=[dict(key=r["key"], note=r["note"], number=f"#{r['number']:03d}",
                                 x=r["x"], y=r["y"], anchor=r.get("anchor", []),
                                 manual=bool(r.get("rect")),
                                 rect=r.get("rect") or (r["nodes"][r["level"]]["rect"] if r.get("nodes") else []))
                            for r in self.drafts],
                    todo=sum(_project(r) == self.app and r["status"] == STATUSES[0] for r in self.rows), busy=bool(self.awaiting_groups) or any("note" in r for r in self.pending.values()),
                    apps=[dict(key=a, label=a) for a in dict.fromkeys(_project(r) for r in self.rows)],
                    rows=[dict(key=r["key"], number=f"#{r['number']:03d}", status=r["status"],
                               x=r.get("x", .5), y=r.get("y", .5),
                               group=group_key(r), groupCount=counts[group_key(r)], project=_project(r),
                               platform=r.get("platform", "android"), imageUrl=thumbnail_url(self.folder, r),
                               history=r.get("history", []), label=r["note"], page=r["activity"] or "未知页面",
                               target=r["warning"] or r["nodes"][r["level"]]["label"])
                          for r in self.rows if _project(r) == self.app],
                    projectDir=self.project_dirs.get(self.app, ""),
                    agents=self._agents,
                    lastAgent=self.last_agent, installAfterFix=self.app in self.install_projects,
                    installSerial=self._install_serial(),
                    nodes=draft.get("nodes", []), hint=draft.get("warning", "正在识别，可直接回车保存"))

    @Slot(int, int, result="QVariantList")
    def badgePositions(self, width, height):
        from ddtool.annotation_render import badge_boxes
        marks, sizes = [], []
        for row in self.drafts:
            rect = row.get("rect")
            target = QRect(*(round(v*d) for v,d in zip(rect, (width,height,width,height)))) if rect else QRect()
            marks.append((target, QPoint(round(row["x"]*width), round(row["y"]*height)), None))
            sizes.append(QSize(16 + 8 * max(3,len(str(row["number"]))), 20))
        return [[box.x(),box.y(),box.width()] for box in badge_boxes(QRect(0,0,width,height), marks, sizes, 5)]

    @Slot(str)
    def choose(self, app):
        self.last_saved = ""
        self.app = app
        self.message = ""
        self.changed.emit()

    def _save_projects(self):
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            temp = self.project_map.with_suffix(".tmp")
            temp.write_text(json.dumps(self.android_projects, ensure_ascii=False), encoding="utf8")
            temp.replace(self.project_map)
        except OSError:
            self.message = "项目仅本次生效"

    @Slot(str)
    def setProject(self, project):
        if self.group:
            return
        name = project.strip()
        if getattr(self.parent(), "android", False):
            if not self.foreground:
                self.unbound_project = name
            else:
                if name:
                    self.android_projects[self.foreground] = name
                else:
                    self.android_projects.pop(self.foreground, None)
                self._save_projects()
        else:
            self.project = name
            try:
                self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                self.project_file.write_text(self.project, encoding="utf8")
            except OSError:
                self.message = "项目仅本次生效"
        self.changed.emit()

    @Slot()
    def detectProject(self):
        labels = getattr(getattr(self.parent(), 'session', None), 'app_labels', None)
        if not labels or self.group or self.current or self._probe:
            return
        self._probe = labels
        generation = self._generation

        def worker():
            package, name = labels.foreground()
            self._detected.emit(labels, package, name, generation)
        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, str, str, int)
    def _on_detected(self, labels, package, name, generation):
        if self._probe is not labels:
            return
        self._probe = None
        if generation == self._generation and (package, name) != (self.foreground, self.display_name):
            self._latest_capture = ""
            self._select_package(package, name)
            self.changed.emit()

    def _select_package(self, package, name):
        self.foreground, self.display_name = package, name
        if package and self.unbound_project:
            self.android_projects[package] = self.unbound_project
            self.unbound_project = ""
            self._save_projects()

    def _resolve_project(self, key, data):
        package, name = data.get("package", ""), data.get("appName", "")
        if key == self._latest_capture and not self.pending.get(key, {}).get("changed"):
            self._select_package(package, name)
        return dict(data, project=self.android_projects.get(package) or name or package or self.unbound_project)

    def _collect(self, key, image, x, y):
        self._generation += 1
        self._latest_capture = key
        labels = getattr(getattr(self.parent(), 'session', None), 'app_labels', None)
        serial = self.parent().device
        landscape = image.width() > image.height()

        def worker():
            try:
                data = collect(serial, x, y, landscape)
            except (OSError, RuntimeError, subprocess.SubprocessError, ET.ParseError, ValueError):
                data = dict(package="", activity="", nodes=[], warning="采集失败，仅保留截图位置")
            if labels:
                data["appName"] = labels.lookup(data.get("package"))
            self._received.emit(key, data)
        threading.Thread(target=worker, daemon=True).start()

    @Slot()
    def freeze(self):
        view = self.parent()
        if not view.ready or self.group or self.current:
            return
        self.group = f"{time.time_ns()}-{uuid.uuid4().hex}"
        self.session_android = view.android
        self.frozen = QImage(view.image)
        self.message = "画面已冻结"
        if view.android:
            self._collect(self.group, self.frozen, 0, 0)
        self.changed.emit()

    @Slot(float, float)
    def begin(self, x, y):
        self.cancel()
        view = self.parent()
        if not view.ready:
            return
        # Windows can return the same timestamp for consecutive drafts. Rows sort by key.
        self._last_annotation_ns = max(time.time_ns(), self._last_annotation_ns + 1)
        key = self.current = f"{self._last_annotation_ns}-{uuid.uuid4().hex}"
        android = self.session_android if self.group else view.android
        row = self.pending[key] = dict(key=key, x=x, y=y, level=0, project=self.unbound_project if android else self.project,
                                       group=self.group or key, platform="android" if android else "ios")
        if not self.group:
            row["frame"] = QImage(view.image)
        if row["platform"] == "ios":
            row.update(package="iPhone · AirPlay", activity="", nodes=[], warning="位置标注")
        elif self.group:
            if self.snapshot is not None:
                row.update(_locate(self.snapshot, x, y))
        else:
            self._collect(key, row["frame"], x, y)
        self.message = ""
        self.changed.emit()

    @Slot(float, float, float, float)
    def region(self, x, y, w, h):
        if not self.current or w <= 0 or h <= 0:
            return
        row = self.pending[self.current]
        row.update(rect=[x,y,w,h], x=x+w/2, y=y+h/2, level=0, warning="手动框选")
        if "nodes" in row:
            row["nodes"] = []
        self.changed.emit()

    def _remember(self):
        self.undo_stack.append([r.copy() for r in self.drafts])
        self.undo_stack = self.undo_stack[-50:]

    @Slot()
    def undo(self):
        if self.undo_stack:
            self.drafts = self.undo_stack.pop()
            self.changed.emit()

    @Slot(str, str)
    def editDraft(self, key, note):
        if note.strip():
            self._update_draft(key, note=note.strip())

    @Slot(str, float, float)
    def moveAnchor(self, key, x, y):
        self._update_draft(key, anchor=[x,y])

    @Slot(str)
    def deleteDraft(self, key):
        self._update_draft(key)

    def _update_draft(self, key, **changes):
        for row in self.drafts:
            if row["key"] == key:
                self._remember()
                if changes:
                    row.update(changes)
                else:
                    self.drafts.remove(row)
                self.changed.emit()
                return

    @Slot()
    def discard(self):
        self.cancel()
        self.group = ""
        self.snapshot = None
        self.frozen = QImage()
        self.drafts.clear()
        self.undo_stack.clear()
        self.message = ""
        self.changed.emit()

    @Slot()
    def complete(self):
        if not self.group or self.current:
            return
        if not self.drafts:
            self.discard()
            return
        path = self.folder / (self.group + ".png")
        written = []
        try:
            if not self.frozen.save(str(path)):
                raise OSError()
            for draft in self.drafts:
                row = dict(draft, image=str(path))
                if "nodes" not in row:
                    row.update(package="未识别应用 " + self.group[:19], activity="", nodes=[],
                               warning=row.get("warning") or "布局尚未就绪，仅保留位置")
                self._write(row)
                written.append(row)
        except OSError:
            for row in written:
                with suppress(OSError):
                    (self.folder / (row["key"] + ".json")).unlink(missing_ok=True)
            with suppress(OSError):
                path.unlink(missing_ok=True)
            self.message = "保存失败，请检查磁盘后重试"
            self.changed.emit()
            return
        if self.snapshot is None and self.session_android:
            self.awaiting_groups.add(self.group)
        self.rows = list(reversed(written)) + self.rows
        self.last_saved = written[-1]["key"]
        self.app = _project(written[-1])
        self.discard()
        self.message = f"已保存 {len(written)} 条标注"
        self.changed.emit()

    def finish_session(self):
        """A disconnect must not silently throw away submitted drafts."""
        self.cancel()
        if self.group:
            self.complete()
        self.last_saved = self._latest_capture = ""
        self._generation += 1
        self._probe = None
        self.foreground = self.display_name = self.unbound_project = ""
        self.invalidate()
        self.changed.emit()

    def invalidate(self):
        # A tap or navigation may replace the contents of the same Activity.
        if self.awaiting_groups:
            self.awaiting_groups.clear()
            self.changed.emit()
        for row in self.pending.values():
            if "nodes" not in row:
                row["changed"] = True

    @Slot()
    def completeAndCopy(self):
        self.complete()
        if not self.group:
            self.copy()

    @Slot()
    def cancel(self):
        if self.current:
            self.pending.pop(self.current, None)
            self.current = ""
            self.changed.emit()

    @Slot(str, int, result=bool)
    def save(self, note, level):
        if not self.current or not note.strip():
            return False
        row = self.pending[self.current]
        if self.group:
            try:
                self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                self._assign(row)
            except OSError:
                self.message = "无法保存编号，请检查磁盘权限"
                self.changed.emit()
                return False
            self._remember()
            self.drafts.append(self.pending.pop(self.current))
            self.current = ""
            row.update(note=note.strip(), level=max(0, level), status=STATUSES[0])
            self.changed.emit()
            return True
        png = original_path(self.folder, row)
        saved = dict(row, note=note.strip(), level=max(0, level), status=STATUSES[0], image=str(png))
        image = saved.pop("frame")
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._assign(saved)
            if not image.save(str(png)):
                raise OSError()
            # Keep the note even if the process exits while UIAutomator is running.
            self._write(saved if "nodes" in saved else dict(saved, package="未识别应用 " + self.current[:19],
                        nodes=[], activity="", warning="采集中断，仅保留截图位置"))
        except OSError:
            with suppress(OSError):
                png.unlink(missing_ok=True)
            self.message = "本地保存失败，请检查磁盘空间和权限"
            self.changed.emit()
            return False
        self.last_saved = self.current
        self.current = ""
        self.pending[self.last_saved] = saved
        if "nodes" in saved:
            self._store(saved)
        else:
            self.message = "正在补齐布局信息…"
            self.changed.emit()

        return True

    @Slot(str, object)
    def _finish(self, key, data):
        if key in self.awaiting_groups or key == self.group or key in self.pending:
            data = self._resolve_project(key, data)
        if key in self.awaiting_groups:
            self.awaiting_groups.remove(key)
            # The user or MCP may already have edited or removed a member.
            for row in self.rows:
                if group_key(row) != key:
                    continue
                previous = _project(row)
                updated = dict(row, **_locate(data, row["x"], row["y"]))
                updated["package"] = updated["package"] or row["package"]
                if row.get("rect"):
                    updated.update(nodes=[], warning="手动框选")
                try:
                    self._write(updated)
                except OSError:
                    self.message = "布局保存失败，已保留原标注"
                    continue
                row.update(updated)
                if self.app == previous:
                    self.app = _project(row)
            self.changed.emit()
            return
        if self.group and key == self.group:
            self.snapshot = dict(data, package=data.get("package") or "未识别应用 " + key[:19])
            # Drafts can be saved before the shared hierarchy arrives, including undo snapshots.
            cache = {}
            for group in [*self.undo_stack, self.drafts, list(self.pending.values())]:
                for item in group:
                    if item["group"] != key:
                        continue
                    if item["key"] not in cache:
                        cache[item["key"]] = _locate(self.snapshot, item["x"], item["y"])
                    item.update(cache[item["key"]])
                    if item.get("rect"):
                        item.update(nodes=[], warning="手动框选")
            self.changed.emit()
            return
        row = self.pending.get(key)
        if row is None:
            return
        if row.pop("changed", False):
            data.update(nodes=[], warning="采集时页面可能已变化，仅保留截图位置")
            data.pop("xml", None)
        row.update(data)
        if row.get("rect"):
            row.update(nodes=[], warning="手动框选")
        if not row["package"]:
            row["package"] = "未识别应用 " + key[:19]
        if "note" in row:
            try:
                self._write(row)
            except OSError:
                self._store(row)
                self.message = "标注已保存，但控件信息无法写入磁盘"
                self.changed.emit()
                return
            self._store(row)
        else:
            self.changed.emit()

    def _write(self, row):
        path = self.folder / (row["key"] + ".json")
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(row, ensure_ascii=False), encoding="utf8")
        temp.replace(path)

    def _store(self, row):
        key = row["key"]
        del self.pending[key]
        self.rows.append(row)
        self.rows.sort(key=lambda r: r["key"], reverse=True)
        if self.last_saved == key or not self.app:
            self.app = _project(row)
            self.message = f"已保存 #{row['number']:03d} · " + (row["warning"] or row["nodes"][row["level"]]["label"])
        self.changed.emit()

    def edit(self, row, status, note, comment, source):
        event = dict(time=time.strftime("%Y-%m-%d %H:%M:%S"), source=source,
                     previous=row["status"], status=status, comment=comment)
        if note != row.get("note", ""):
            event.update(oldNote=row["note"], note=note)
        updated = dict(row, status=status, note=note, history=[*row.get("history", []), event])
        self._write(updated)
        row.update(updated)
        self.changed.emit()

    @Slot("QStringList", str)
    def setStatus(self, keys, status):
        if not keys or status not in STATUSES:
            return
        selected = set(keys)
        failed = 0
        for row in self.rows:
            if _project(row) == self.app and row["key"] in selected:
                try:
                    self.edit(row, status, row.get("note",""), "", "桌面")
                except OSError:
                    failed += 1
        self.message = f"{failed} 条状态未保存，请检查目录权限" if failed else ""
        self.changed.emit()

    @Slot("QStringList", bool, result=str)
    def preview(self, keys, full):
        selected = set(keys)
        rows = [r for r in reversed(self.rows) if _project(r) == self.app and
                (r["key"] in selected if selected else r["status"] == STATUSES[0])]
        if not rows:
            return ""
        return prompt(rows) if full else compact_prompt(rows)

    @Slot()
    @Slot("QStringList", bool)
    def copy(self, keys=(), full=False):
        content = self.preview(keys, full)
        if content:
            QGuiApplication.clipboard().setText(content)
            self.message = "已复制完整布局，请检查敏感信息" if full else "已复制精简标注"
            self.changed.emit()

    def _save_agent_prefs(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temp = self.agent_prefs_file.with_suffix(".tmp")
            temp.write_text(
                json.dumps(
                    {"projectDirs": self.project_dirs, "lastAgent": self.last_agent,
                     "installProjects": sorted(self.install_projects)},
                    ensure_ascii=False,
                ),
                encoding="utf8",
            )
            temp.replace(self.agent_prefs_file)
        except OSError:
            pass

    @Slot()
    def refreshAgents(self):
        self._agents = detect_agents()
        self.changed.emit()

    @Slot(str)
    def setProjectDir(self, path):
        if not self.app:
            return
        raw = path.strip()
        if raw.startswith("file://"):
            raw = QUrl(raw).toLocalFile()
        if raw:
            self.project_dirs[self.app] = raw
        else:
            self.project_dirs.pop(self.app, None)
        self._save_agent_prefs()
        self.changed.emit()

    def _install_serial(self):
        view = self.parent()
        if getattr(view, "android", False) and getattr(view, "ready", False):
            return getattr(view, "device", "") or ""
        return ""

    @Slot(str, "QStringList", bool, str, result=bool)
    def fixWithAgent(self, agent, keys=(), full=False, serial=""):
        selected = set(keys)
        rows = [
            r
            for r in reversed(self.rows)
            if _project(r) == self.app
            and (r["key"] in selected if selected else r["status"] == STATUSES[0])
        ]
        if not rows:
            self.message = "没有可修复的标注"
            self.changed.emit()
            return False
        if serial and (serial != self._install_serial() or any(r.get("platform") == "ios" for r in rows)):
            self.message = "安装目标已变化或与标注不匹配，请重新打开一键修复"
            self.changed.emit()
            return False
        if not self._agents:
            self._agents = detect_agents()
        target = next((item for item in self._agents if item["name"] == agent), None)
        if not target or not target["installed"]:
            self.message = f"未检测到 {agent}，请先安装对应 CLI"
            self.changed.emit()
            return False
        project_dir_raw = self.project_dirs.get(self.app, "").strip()
        project_dir = Path(project_dir_raw) if project_dir_raw else None
        if not project_dir or not project_dir.is_dir():
            self.message = "请先选择有效的项目代码目录"
            self.changed.emit()
            return False
        if self.mcp_bridge is not None:
            err = self.mcp_bridge.ensureClientReady(agent)
            if err:
                self.message = err
                self.changed.emit()
                return False
        base = prompt(rows) if full else compact_prompt(rows)
        task_content = build_fix_prompt(base, serial)
        try:
            task_file = write_task_file(self.folder, task_content)
            launch_agent_in_terminal(str(target["path"]), project_dir, task_file)
        except (OSError, RuntimeError) as exc:
            self.message = f"启动 {agent} 失败：{exc}"
            self.changed.emit()
            return False
        if serial:
            self.install_projects.add(self.app)
        elif self._install_serial() and all(r.get("platform") != "ios" for r in rows):
            self.install_projects.discard(self.app)
        self.last_agent = agent
        self._save_agent_prefs()
        self.message = f"已在终端启动 {agent} 修复 {len(rows)} 条标注"
        self.changed.emit()
        return True

    @Slot(str)
    def remove(self, key):
        for row in self.rows:
            if row["key"] == key:
                try:
                    if not any(r is not row and group_key(r) == group_key(row) for r in self.rows):
                        original_path(self.folder, row).unlink(missing_ok=True)
                    (self.folder / (key + ".json")).unlink(missing_ok=True)
                except (OSError, ValueError):
                    self.message = "删除失败，请检查文件权限"
                else:
                    self.rows.remove(row)
                    if not any(_project(r) == self.app for r in self.rows):
                        self.app = _project(self.rows[0]) if self.rows else ""
                    self.message = "已删除"
                self.changed.emit()
                return

    @Slot(str, str, str, str, result=bool)
    def revise(self, key, note, comment, original=None):
        row = next((r for r in self.rows if r["key"] == key), None)
        if not row:
            self.message = "标注已被删除"
        elif not note.strip():
            self.message = "请填写修改意见"
        elif original is not None and row["note"] != original and note != original:
            self.message = "标注已更新，请先复制修改内容，再重新打开"
        else:
            # Feedback alone must never revert a newer note from MCP.
            current = row["note"] if note == original else note.strip()
            try:
                self.message = ""
                self.edit(row, row["status"], current, comment.strip(), "桌面")
                return True
            except OSError:
                self.message = "修改保存失败，请检查磁盘后重试"
        self.changed.emit()
        return False

    @Slot(str, result="QVariantMap")
    def markedPreview(self, key):
        hotspots = []
        try:
            image = image_for(self.folder, self.rows, key, hotspots=hotspots)
            return dict(url=data_url(image), hotspots=hotspots)
        except (ValueError, OSError):
            return dict(url="", hotspots=[])

    @Slot(str, bool, result=str)
    def previewImage(self, key, original):
        try:
            image = image_for(self.folder, self.rows, key, original)
            return data_url(image)
        except (ValueError, OSError):
            return ""

    @Slot(str)
    def copyImage(self, key):
        try:
            QGuiApplication.clipboard().setImage(image_for(self.folder, self.rows, key))
            self.message = "已复制标注图"
        except (ValueError, OSError):
            self.message = "复制失败，请检查原图"
        self.changed.emit()

    @Slot(str, QUrl)
    def exportImage(self, key, url):
        try:
            if not url.isLocalFile() or Path(url.toLocalFile()).resolve().is_relative_to(self.folder.resolve()):
                raise ValueError()
            if not image_for(self.folder, self.rows, key).save(url.toLocalFile(), "PNG"):
                raise OSError()
            self.message = "已保存标注图"
        except (ValueError, OSError):
            self.message = "无法导出，请选择标注目录以外的可写路径"
        self.changed.emit()
