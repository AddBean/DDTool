from __future__ import annotations

import json
import logging
import time
import sys
import uuid
import shlex
import subprocess
from functools import lru_cache
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Event, local

from PySide6.QtCore import Property, QByteArray, QObject, QSettings, QStandardPaths, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication

from ddtool import autostart, cron, quick_actions as actions, updates
from ddtool import action_views
from ddtool.action_hierarchy import ActionHierarchy
from ddtool import tray_options, triggers
from ddtool.event_monitor import EventMonitor
from ddtool.config import (
    AppConfig, build_export_payload, get_config_dir, load_config, parse_import_payload, save_config,
)
from ddtool.shutdown_plan import ShutdownPlan
from ddtool.keep_awake import request_shutdown, DURATION_PRESETS, END_ACTION_LABELS, EndAction, KeepAwakeController
from ddtool.notices import Reporter
from ddtool.hotkeys import ShortcutRecorder, normalize_hotkey
from ddtool.phone_forward import ForwardController
from ddtool.mirror_view import MirrorView
from ddtool.mobile_manager import devices
from ddtool.phone_mirror import MirrorController
from ddtool.phone_network import NetworkController
from ddtool.file_info import display, file_fields, video_preview
from ddtool.phone_screenshot import capture_phone_png, copy_png_to_clipboard
from ddtool.platform import IS_MACOS, subprocess_creation_flags
from ddtool import file_tools
from ddtool.shell_shortcuts import Activation, ShortcutConfig, TARGETS, apply_integration, entry_token
from ddtool.system_lock import LockScreenDelayer, lock_workstation


MAX_KEEP_AWAKE_MINUTES = 48 * 60


@lru_cache(maxsize=512)
def search_terms(name: str) -> str:
    from pypinyin import lazy_pinyin
    parts = lazy_pinyin(name)
    return (name + " " + "".join(parts) + " " + "".join(part[:1] for part in parts)).casefold()


class Workbench(QObject):
    actionsChanged = Signal()
    activityChanged = Signal()
    preferencesChanged = Signal()
    islandChanged = Signal()
    powerChanged = Signal()
    shutdownChanged = Signal()
    showShutdown = Signal()
    busyChanged = Signal()
    latestChanged = Signal()
    shellConfigChanged = Signal()
    shellContextChanged = Signal()
    shellRunRequested = Signal(str, str)
    menuTrustRequested = Signal()
    _menuTrustResult = Signal(str)
    updateChanged = Signal()
    updatePrompt = Signal()
    _updateProgress = Signal(int, int, float)
    _updateResult = Signal(str, object, str)
    navigate = Signal(str)
    toastRequested = Signal()
    toolProgress = Signal(str, int)
    toolResult = Signal("QVariantMap")
    _toolDone = Signal(object)
    _reported = Signal(str, str)
    _finished = Signal()
    _screenshotReady = Signal(object)
    screenshotStatus = Signal(str, bool)
    hotkeyRecordingChanged = Signal(bool)
    captured = Signal(str)
    chordProgress = Signal(str)
    registrationsChanged = Signal()
    paletteRequested = Signal()
    tested = Signal(str)

    invalidChord = Signal(str)
    dashboardChanged = Signal()
    phoneChanged = Signal()
    _phoneResult = Signal(str, str)
    _iphoneResult = Signal(str, bool, object)
    _devices = Signal(object)


    def __init__(self) -> None:
        super().__init__()
        self.recorder = ShortcutRecorder(self)
        self.recorder.activeChanged.connect(self.hotkeyRecordingChanged)
        self.recorder.captured.connect(self.captured)
        self.recorder.progress.connect(self.chordProgress)
        self._registered = []
        self._testing = ""
        self._test_timer = QTimer(self, interval=10000, singleShot=True, timeout=self.endTest)
        self.recorder.invalid.connect(self.invalidChord)
        self.check_hotkey = None
        self._undo = None
        self._phone = "正在检测设备…"
        self._serial = ""
        self._connected = False
        self._checking = False
        self._iphone = "正在检测 iPhone…"
        self._iphone_connected = False
        self._iphone_devices = []
        self._checking_iphone = False
        self._phoneResult.connect(self._phone_result, Qt.QueuedConnection)
        self._iphoneResult.connect(self._iphone_result, Qt.QueuedConnection)
        self._config = load_config()
        self._settings = QSettings(str(get_config_dir() / "workbench.ini"), QSettings.Format.IniFormat)
        self._shell_path = get_config_dir() / "shell-shortcuts.json"
        self._shell_warning = ""
        self._trust_pending = False
        self._menuTrustResult.connect(self._finish_menu_trust, Qt.QueuedConnection)
        self._shell = ShortcutConfig.load(self._shell_path, packaged=self.shellCanInstall)
        self._shell_directory: Path | None = None
        self._selection = None
        self._pending_tool = None
        self._shell_source = ""
        self._pending_shell_run = None
        self._actions: list[actions.QuickAction] = []
        self._activity: list[dict[str, str]] = []
        self._latest = "工作台就绪"
        self._latest_error = False
        self._busy = False
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ddtool")
        self._update_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ddtool-update")
        self._cancel_update = Event()
        self._updateResult.connect(self._receive_update, Qt.ConnectionType.QueuedConnection)
        self._updateProgress.connect(self._receive_progress, Qt.ConnectionType.QueuedConnection)
        self._update_phase = "idle"
        self._progress = (0, 0, 0.0)
        self._checked = False
        self._release = None
        self._download = None
        self._update_busy = False
        self._update_message = "尚未检查更新"
        self._task_context = local()
        reporter = Reporter(self._report_task)
        self.mirror = MirrorController(self._config, reporter=reporter)
        self.mirror_view = MirrorView(self)
        self._devices.connect(self.mirror_view.updateDevices)
        self.mirror_view.changed.connect(self.phoneChanged)
        self.forward = ForwardController(self._config, reporter=reporter)
        self.network = NetworkController(self._config, reporter=reporter)
        self.keep_awake = KeepAwakeController()
        self.lock_screen = LockScreenDelayer()
        self._tool_queue = deque()
        self._tool_name = ""
        self._toolDone.connect(self._deliver_tool, Qt.ConnectionType.QueuedConnection)
        self._reported.connect(self._record, Qt.ConnectionType.QueuedConnection)
        self._finished.connect(self._finish, Qt.ConnectionType.QueuedConnection)
        self._screenshotReady.connect(self._apply_phone_screenshot, Qt.ConnectionType.QueuedConnection)
        self._shutdown_timer = QTimer(self, interval=1000, timeout=self._tick_shutdown)
        self._restore_shutdown()
        self._timer = QTimer(self, interval=1000, timeout=self._tick_power)
        self._power = self.keep_awake.status()
        self._auto_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ddtool-auto")
        self._last_schedule_minute: datetime | None = None
        self._schedule_timer = QTimer(self, interval=5000, timeout=self._tick_schedule)
        self.monitor = EventMonitor(self)
        self.monitor.triggered.connect(self._trigger)
        self._last_event = {}
        self.actionsChanged.connect(self.trayChanged.emit)
        self.actionsChanged.connect(self.dashboardChanged)
        self.refresh_actions()
        if self.shellCanInstall and self._shell.enabled:
            try:
                initialize = self._shell != ShortcutConfig.load(self._shell_path)
                if IS_MACOS or initialize:
                    self._register_shell(self._shell)
                else:
                    # Repair stale verbs after an upgrade without deploying AppX on every launch.
                    from ddtool.windows_shortcuts import register_classic
                    register_classic(self._shell, Path(sys.executable), labels=self._shell_labels())
                if initialize:
                    self._shell.save(self._shell_path)
            except (OSError, ValueError) as error:
                self._shell_warning = f"恢复右键入口失败，请重新保存：{error}"
                self._record("error", self._shell_warning)

    @Property("QVariantList", notify=actionsChanged)
    def actionItems(self) -> list[dict]:
        return action_views.action_items(self._actions)

    def _hierarchy(self) -> ActionHierarchy:
        groups = self._settings.value("tree/groups", []) or []
        order = self._settings.value("tree/order", []) or []
        return ActionHierarchy([action for action in self._actions if not action.id.startswith("preset-")],
                               groups if isinstance(groups, list) else [groups],
                               order if isinstance(order, list) else [order])

    @Property("QVariantList", notify=actionsChanged)
    def actionTree(self) -> list[dict]:
        return action_views.action_tree(self.actionItems, self._hierarchy())

    def _save_hierarchy(self, hierarchy: ActionHierarchy) -> None:
        keys = [key for key, _, _ in hierarchy.walk()]
        actions.replace_custom_order([hierarchy.actions[key] for key in keys if key in hierarchy.actions])
        self._settings.setValue("tree/groups", [key[2:] for key in keys if key in hierarchy.children])
        self._settings.setValue("tree/order", keys)
        self.refresh_actions()

    @Slot(str, str, str, result=str)
    def editGroup(self, key: str, name: str, operation: str) -> str:
        def edit() -> str:
            hierarchy = self._hierarchy()
            if key not in hierarchy.children or (not key and operation != "create"):
                raise ValueError("只能管理自定义分组。")
            result = key
            if operation == "create":
                result = hierarchy.create(key, name.strip())
            elif operation == "rename":
                result = hierarchy.rename(key, name.strip())
            elif operation == "remove":
                hierarchy.remove(key)
                result = "u:"
            self._save_hierarchy(hierarchy)
            return result
        return self._attempt(edit) or ""

    @Slot(str, str, str, result=str)
    def moveTree(self, key: str, target: str, placement: str) -> str:
        def move() -> str:
            hierarchy = self._hierarchy()
            result = hierarchy.move(key, "" if target == "u:" else target, placement)
            self._save_hierarchy(hierarchy)
            return result
        return self._attempt(move) or ""

    @Property("QVariantList", notify=activityChanged)
    def activity(self) -> list[dict]:
        return self._activity

    @Property(str, notify=latestChanged)
    def latest(self) -> str:
        return self._latest

    @Property(bool, notify=latestChanged)
    def latestError(self) -> bool:
        return self._latest_error

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, constant=True)
    def mac(self) -> bool:
        return IS_MACOS

    @Property(bool, constant=True)
    def shellSupported(self) -> bool:
        return sys.platform in ("darwin", "win32")

    @Property(bool, constant=True)
    def shellCanInstall(self) -> bool:
        return self.shellSupported and getattr(sys, "frozen", False)

    @Property(bool, constant=True)
    def modernMenuAvailable(self) -> bool:
        from ddtool import windows_menu

        return windows_menu.package_path(Path(sys.executable)) is not None

    @Property(bool, notify=shellConfigChanged)
    def menuTrustNeeded(self):
        from ddtool import windows_menu

        if not self.shellCanInstall or not self._shell.enabled or self._trust_pending:
            return False
        try:
            return windows_menu.needs_trust(Path(sys.executable))
        except (OSError, ValueError):
            return False

    def offer_menu_trust(self):
        from ddtool import windows_menu

        if self.menuTrustNeeded and self._settings.value("menu/offered", "") != windows_menu.CERT_SHA256:
            self._settings.setValue("menu/offered", windows_menu.CERT_SHA256)
            self.menuTrustRequested.emit()

    @Slot()
    def requestMenuTrust(self):
        if self.menuTrustNeeded:
            self.menuTrustRequested.emit()

    @Slot()
    def confirmMenuTrust(self):
        from ddtool import windows_menu

        if not self.menuTrustNeeded:
            return
        self._trust_pending = True
        self.shellConfigChanged.emit()

        def install():
            try:
                windows_menu.trust_certificate(Path(sys.executable))
            except (OSError, ValueError) as error:
                self._menuTrustResult.emit(str(error))
            else:
                self._menuTrustResult.emit("")

        self._executor.submit(install)

    @Slot(str)
    def _finish_menu_trust(self, error):
        from ddtool import windows_menu

        self._trust_pending = False
        if self._shell.enabled:
            if not error:
                try:
                    self._register_shell(self._shell)
                except (OSError, ValueError) as exc:
                    error = str(exc)
            if error:
                self._shell_warning = error
                self._record("error", error)
            elif not self._shell_warning:
                try:
                    windows_menu.restart_explorer()
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    self._record("error", f"Windows 11 右键菜单已启用，但未能自动刷新资源管理器：{exc}")
                else:
                    self._record("info", "Windows 11 右键菜单已启用。")
        self.shellConfigChanged.emit()

    @Property("QVariantMap", notify=shellConfigChanged)
    def shellConfig(self) -> dict:
        return self._shell.values()

    @Property("QVariantList", notify=actionsChanged)
    def shellTargets(self) -> list[dict]:
        return action_views.shell_targets(self._actions, TARGETS)

    @Slot(str, result=str)
    def toggleShellPin(self, key: str) -> str:
        target = f"action:{key}"
        values = self._shell.values()
        available = {item["key"] for item in self.shellTargets}
        if target not in available:
            return "该操作已不存在。"
        pinned = values["targets"] = [entry for entry in values["targets"] if entry in available]
        if values["mode"] not in {"chooser", "pinned"} and values["mode"] not in available:
            values["mode"] = "chooser"
        if target in pinned:
            pinned.remove(target)
            values["mode"] = "pinned"
        else:
            if self.shellSupported:
                if not values["enabled"]:
                    if values["mode"] == "chooser" and self._shell.targets == ShortcutConfig().targets:
                        pinned.clear()
                    values.update(enabled=True, mode="pinned")
                elif values["mode"] not in {"chooser", "pinned"}:
                    return "当前右键入口已设置直达功能，请先在“系统右键”切换为快捷列表或固定项。"
                values["direct_run"] = False
            pinned.append(target)
        return self.saveShellConfig(values)

    @Property(str, notify=shellContextChanged)
    def shellDirectory(self) -> str:
        return str(self._selection or "")

    @Property(str, notify=shellContextChanged)
    def shellSource(self) -> str:
        return self._shell_source

    @Slot("QVariantMap", result=str)
    def saveShellConfig(self, values: dict) -> str:
        try:
            config = ShortcutConfig.parse(values)
            available = {item["key"] for item in self.shellTargets}
            if config.mode not in {"chooser", "pinned"} and config.mode not in available:
                raise ValueError("所选直达功能已不存在，请重新选择。")
            if any(key not in available for key in config.targets):
                raise ValueError("所选快捷功能已不存在，请重新选择。")
            config.save(self._shell_path)
        except (OSError, ValueError) as exc:
            return str(exc)
        try:
            self._register_shell(config)
        except (OSError, ValueError) as exc:
            try:
                self._shell.save(self._shell_path)
                self._register_shell(self._shell)
            except (OSError, ValueError):
                return f"应用失败：{exc}；未能完全恢复旧设置，请检查权限后重试。"
            return str(exc)
        self._shell = config
        self.shellConfigChanged.emit()
        self.shellContextChanged.emit()
        self._record("info", "系统右键入口已启用" if config.enabled else "系统右键入口已关闭")
        return ""

    @Property(str, notify=shellConfigChanged)
    def shellWarning(self):
        return self._shell_warning

    def _shell_labels(self):
        return {item["key"]: item["label"] for item in self.shellTargets}

    def _register_shell(self, config: ShortcutConfig) -> None:
        warning = (apply_integration(config, self._shell_labels()) if config.mode == "pinned"
                   else apply_integration(config))
        self._shell_warning = warning or ""
        if warning:
            self._record("error", warning)

    def _sync_changed_shell_actions(self) -> None:
        if not self._shell.enabled:
            return
        values = self._shell.values()
        available = {item["key"] for item in self.shellTargets}
        values["targets"] = [target for target in values["targets"] if target in available]
        if values["mode"] not in available | {"chooser", "pinned"}:
            values["mode"] = "chooser"
        if not values["targets"]:
            values.update(mode="pinned", direct_run=False)
        if values != self._shell.values() or values["mode"] == "pinned":
            error = self.saveShellConfig(values)
            if error:
                self._record("error", f"操作已保存，但右键菜单同步失败：{error}")

    def _disarm_direct_run(self) -> None:
        if self._shell.direct_run:
            config = replace(self._shell, direct_run=False)
            config.save(self._shell_path)
            self._shell = config
            self.shellConfigChanged.emit()
            self._record("info", "命令配置已变更；请重新确认后开启右键点击即执行。")

    def activate_shell(self, activation: Activation) -> None:
        if not self._shell.enabled:
            self.navigate.emit("context")
            return
        scopes = ("finder",) if IS_MACOS else ("desktop", "background", "directory", "file")
        if activation.scope not in scopes:
            return
        directory = activation.selection()
        if activation.scope == "desktop" and not activation.directory:
            desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
            directory = Activation("desktop", desktop).existing_directory()
        self._selection = directory
        self._shell_directory = directory.parent if directory and directory.is_file() else directory
        self._shell_source = {"finder": "Finder", "file": "选中的文件", "directory": "选中的文件夹",
                              "background": "文件夹空白处", "desktop": "桌面"}[activation.scope]
        self.shellContextChanged.emit()
        if self._shell.mode == "pinned" and activation.entry:
            candidates = ["tools", *(f"tool:{item['key']}" for item in self.shellTools),
                          *(key for key in self._shell.targets if not key.startswith("tool:"))]
            if activation.scope in {"background", "desktop"}:
                candidates.append("actions")
            target = next((key for key in candidates if entry_token(key) == activation.entry), None)
            if target is not None:
                self._open_shell_target(target, direct_run=self._shell.direct_run)
            else:
                self.navigate.emit("context")
        elif activation.entry or self._shell.mode in {"chooser", "pinned"}:
            self.navigate.emit("context")
        else:
            self._open_shell_target(self._shell.mode)

    @Slot(str)
    def openShellTarget(self, target: str) -> None:
        if self._shell.enabled and self._shell_source and target in self._shell.targets:
            self._open_shell_target(target)

    def _open_shell_target(self, target: str, *, direct_run: bool = False) -> None:
        if target == "tools":
            self.navigate.emit("context")
        elif target.startswith("tool:"):
            key = target[5:]
            if key not in {item["key"] for item in self.shellTools}:
                self._deliver_tool(dict(title=file_tools.LABELS[key], path=str(self._selection or ""),
                                        message="所选路径不支持此操作", error=True))
                return
            if key in file_tools.GRADLE or key == "apk":
                self.navigate.emit("context")
            self.runShellTool(key)
        elif target == "folder":
            folder = self._shell_directory
            if folder is None or not folder.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                self._record("error", "无法打开本次右键对应的文件夹。")
                self.navigate.emit("context")
        elif target in TARGETS:
            self.navigate.emit(target)
        elif target.startswith("action:"):
            action = next((entry for entry in self._actions if entry.id == target[7:]), None)
            folder = self._shell_directory
            if action is None or folder is None or not folder.is_dir():
                self.navigate.emit("context")
                self._record("error", "操作已不存在，或右键目录已不可用。")
                return
            if direct_run or action.command in {actions.BUILTIN_COMMAND_KEEP_AWAKE, actions.BUILTIN_COMMAND_POSTPONE_LOCK,
                                                  actions.BUILTIN_COMMAND_PHONE_SCREENSHOT}:
                self._run_action(action, folder)
                return
            self.navigate.emit("context")
            if self._pending_tool or self._pending_shell_run:
                return
            self._pending_shell_run = action, folder
            self.shellRunRequested.emit(action.name, str(folder))

    @Property("QVariantList", notify=shellContextChanged)
    def shellTools(self):
        if not self._shell.enabled or not self._selection:
            return []
        return [{"key": key, "label": file_tools.LABELS[key], "tool": True}
                for key in file_tools.available(self._selection)]

    @Slot(str)
    def runShellTool(self, key):
        if key not in {item["key"] for item in self.shellTools}:
            return
        path = self._selection
        if key in file_tools.GRADLE or key == "apk":
            if self._pending_tool or self._pending_shell_run:
                return
            self._pending_tool = key, path
            warning = "仅运行可信项目的 Gradle 脚本" if key != "apk" else "仅安装可信来源的 APK"
            if key == "installDebug":
                warning += "，Gradle 可能安装到所有连接设备"
            self.shellRunRequested.emit(file_tools.LABELS[key] + " · " + warning, str(path))
        else:
            self._run_tool(key, path)

    def _run_tool(self, key, path):
        if self._busy:
            self._tool_queue.append((key, path))
            self.toolProgress.emit(self._tool_name or "等待当前任务完成", len(self._tool_queue))
            return

        title = file_tools.LABELS[key]
        self._tool_name = f"{title} · {path.name}"
        self.toolProgress.emit(self._tool_name, len(self._tool_queue))

        def execute():
            result = dict(title=title, path=str(path), folder=QUrl.fromLocalFile(
                str(path if path.is_dir() else path.parent)), error=False)
            try:
                details = {}
                message = file_tools.run(path, key, details=details)
                result["filename"] = path.name
                if details:
                    result["summary"] = message
                    details["文件属性"] = file_fields(path)
                    rows = [dict(group=group, label=str(label), value=display(value))
                            for group, fields in details.items() for label, value in fields.items()
                            if value is not None and str(value)]
                    result["rows"] = rows
                    message = "\n".join(f'{row["group"]} / {row["label"]}　{row["value"]}' for row in rows)
                result.update(message=message, brief=key not in {
                    "lines", "dimensions", "vinfo", "verify", "sha256", "apk", *file_tools.GRADLE})
                if key == "dimensions":
                    result["preview"] = QUrl.fromLocalFile(str(path))
                elif key == "vinfo":
                    result["preview"] = video_preview(path)
            except Exception as exc:
                logging.getLogger(__name__).exception("File tool failed")
                result.update(error=True, message=str(exc) or type(exc).__name__)
            self._toolDone.emit(result)

        self._submit(title, execute, quiet=True)

    @Slot(object)
    def _deliver_tool(self, result):
        message = result.get("summary", result["message"])
        if result.get("path"):
            message = f'{result["title"]} · {result["path"]}\n{message}'
        self._record("error" if result["error"] else "info", message, toast=False)
        self.toolResult.emit(result)

    @Slot(result="QVariantMap")
    def toolScreen(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        rect = screen.availableGeometry()
        return dict(x=rect.x(), y=rect.y(), width=rect.width(), height=rect.height())

    @Slot()
    def showToolLog(self):
        self.navigate.emit("activity")

    @Slot(str)
    def copyToolResult(self, text):
        QGuiApplication.clipboard().setText(text)

    @Slot(bool)
    def confirmShellRun(self, accepted: bool) -> None:
        if self._pending_tool:
            (key, path), self._pending_tool = self._pending_tool, None
            if accepted and path == self._selection and key in {item["key"] for item in self.shellTools}:
                self._run_tool(key, path)
            return
        pending, self._pending_shell_run = self._pending_shell_run, None
        if accepted and pending is not None:
            action, folder = pending
            if action not in self._actions or not folder.is_dir():
                self._record("error", "操作或目录已变更，请重新从右键进入。")
                return
            self._run_action(action, folder)

    @Property(str, notify=preferencesChanged)
    def theme(self) -> str:
        return self._settings.value("appearance/theme", "system", str)

    @Property(str, notify=preferencesChanged)
    def accent(self) -> str:
        return self._settings.value("appearance/accent", "mint", str)

    @Property(bool, notify=preferencesChanged)
    def compact(self) -> bool:
        return self._settings.value("appearance/compact", False, bool)

    @Property(bool, notify=preferencesChanged)
    def autostartEnabled(self) -> bool:
        return autostart.is_enabled()

    @Property(str, notify=preferencesChanged)
    def autostartStatus(self) -> str:
        return autostart.status()

    @Property(str, constant=True)
    def appVersion(self) -> str:
        return updates.current_version()

    @Property(bool, notify=preferencesChanged)
    def autoUpdates(self) -> bool:
        return self._settings.value("updates/automatic", True, bool)

    @Property("QVariantMap", notify=updateChanged)
    def updateState(self) -> dict:
        release = self._release
        received, total, speed = self._progress
        return {"busy": self._update_busy, "message": self._update_message,
                "available": release is not None, "downloaded": self._download is not None,
                "phase": self._update_phase, "tag": release.tag if release else "",
                "notes": release.notes if release else "", "received": received, "speed": speed,
                "total": total or (release.size if release else 0) or 0}

    @Slot(int, int, float)
    def _receive_progress(self, received, total, speed):
        if self._update_phase == "download":
            self._progress = received, total, speed
            self.updateChanged.emit()

    def update_started(self):
        directory = get_config_dir() / "updates"
        updates.clean_jobs(directory)
        if updates.acknowledge_start(directory, self.appVersion):
            self._checked = True
            self._update_phase = "success"
            self._update_message = f"已成功更新至 v{self.appVersion.lstrip('v')}"
            self.updateChanged.emit()
            self.updatePrompt.emit()

    @Slot(bool)
    def setAutoUpdates(self, value: bool) -> None:
        self._settings.setValue("updates/automatic", value)
        self.preferencesChanged.emit()

    def auto_check_updates(self) -> None:
        if not self._checked and self.autoUpdates and getattr(sys, "frozen", False) and self.appVersion != "0.0.0":
            self.checkUpdates()

    @Slot()
    def checkUpdates(self) -> None:
        if self._update_busy:
            return
        self._checked = True
        self._release = self._download = None
        self._progress = (0, 0, 0.0)
        if self.appVersion == "0.0.0":
            self._update_message = "开发和 CI 测试版不参与正式版更新。"
            self.updateChanged.emit()
            return
        self._start_update("check", updates.check_release)

    @Slot()
    def downloadUpdate(self) -> None:
        release = self._release
        if not release or self._update_busy:
            return
        self._cancel_update.clear()
        self._progress = (0, 0, 0.0)

        def download():
            updates.check_location(Path(sys.executable).resolve())
            return updates.download_release(release, get_config_dir() / "updates",
                                            self._cancel_update.is_set, self._updateProgress.emit)

        self._start_update("download", download)

    @Slot()
    def cancelUpdate(self):
        if self._update_phase == "download":
            self._cancel_update.set()
            self._update_phase = "cancel"
            self._update_message = "正在取消下载…"
            self.updateChanged.emit()

    @Slot()
    def revealUpdate(self) -> None:
        self._open_installer()

    def _open_installer(self) -> bool:
        path = self._download
        if path is None or not Path(path).is_file():
            self._record("error", "安装包不存在，请重新下载。")
            return False
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self._record("error", "无法打开安装器，请手动运行下载的安装包。")
            return False
        return True

    def _start_update(self, operation: str, callback: Callable) -> None:
        if self._update_busy:
            return
        self._update_busy = True
        self._update_phase = operation
        self._update_message = {"check": "正在查询 GitHub…", "download": "正在下载并校验安装包…",
                                "prepare": "下载完成，正在准备安装。豆荚工具将暂时退出，安装后自动重启。"}[operation]
        self.updateChanged.emit()

        def run() -> None:
            try:
                self._updateResult.emit(operation, callback(), "")
            except Exception as exc:
                self._updateResult.emit(operation, None, str(exc))

        self._update_executor.submit(run)

    @Slot(str, object, str)
    def _receive_update(self, operation: str, result, error: str) -> None:
        self._update_busy = False
        if operation == "download" and self._cancel_update.is_set():
            self._update_phase = "offer"
            self._update_message = "下载已取消。"
            if result:
                try:
                    result.unlink(missing_ok=True)
                except OSError as exc:
                    self._update_phase = "error"
                    self._update_message = f"下载已取消，但无法删除安装包：{exc}"
        elif error:
            self._update_phase = "error"
            self._update_message = f"更新操作失败：{error}"
        elif operation == "check":
            self._release = result
            self._update_phase = "offer" if result else "idle"
            self._update_message = f"可更新至 {result.tag}" if result else "已是正式版最新版本"
        elif operation == "download":
            self._download = result
            self._start_update("prepare", lambda: updates.prepare_install(result, self._release))
            return
        else:
            try:
                self._settings.sync()
                (result / "install").touch()
            except OSError as exc:
                self._update_phase = "error"
                self._update_message = f"无法启动安装：{exc}"
            else:
                self._update_phase = "install"
                self._update_busy = True
                self._update_message = "正在退出并安装更新…"
                QTimer.singleShot(100, QGuiApplication.exit)
        self.updateChanged.emit()
        if operation == "check" and result:
            self.updatePrompt.emit()

    @Property(str, notify=powerChanged)
    def powerStatus(self) -> str:
        return self._power.message

    @Property(bool, notify=powerChanged)
    def powerActive(self) -> bool:
        return self._power.active

    @Property(int, constant=True)
    def maximumPowerMinutes(self) -> int:
        return MAX_KEEP_AWAKE_MINUTES

    @Property("QVariantList", constant=True)
    def durations(self) -> list[dict]:
        return [{"label": label, "minutes": seconds // 60} for seconds, label in DURATION_PRESETS]

    @Property("QVariantList", constant=True)
    def endActions(self) -> list[dict]:
        return [{"key": action.value, "label": label} for action, label in END_ACTION_LABELS.items()]

    @Slot(str, result=int)
    def layoutValue(self, key: str) -> int:
        defaults = {"width": 1120, "height": 740, "details": 368, "collapsed": 0, "detailsHidden": 0, "libraryTab": 0, "libraryList": 0}
        try:
            return self._settings.value(f"layout/{key}", defaults[key], int)
        except (KeyError, TypeError, ValueError):
            return 0

    @Slot(str, int)
    def saveLayoutValue(self, key: str, value: int) -> None:
        if key in {"width", "height", "details", "collapsed", "detailsHidden", "libraryTab", "libraryList"}:
            self._settings.setValue(f"layout/{key}", value)

    @Slot(str, str, bool)
    def setAppearance(self, theme: str, accent: str, compact: bool) -> None:
        if theme not in {"dark", "light", "system"} or accent not in {"mint", "blue", "amber"}:
            return
        for key, value in (("theme", theme), ("accent", accent), ("compact", compact)):
            self._settings.setValue(f"appearance/{key}", value)
        self.preferencesChanged.emit()

    @Slot(bool)
    def setAutostart(self, enabled: bool) -> None:
        self._attempt(lambda: autostart.set_enabled(enabled), "登录启动设置已更新")
        self.preferencesChanged.emit()

    @Slot()
    def openConfigDirectory(self) -> None:
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(get_config_dir()))):
            self._record("error", "无法打开配置目录。")

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self._latest = "已复制到剪贴板"
        self._latest_error = False
        self.latestChanged.emit()
        self.toastRequested.emit()

    @Slot()
    def clearActivity(self) -> None:
        self._activity = []
        self.activityChanged.emit()

    def refresh_actions(self) -> None:
        self._actions = actions.load_quick_actions()
        self._sync_schedule_timer()
        self.monitor.configure({key for action in self._actions for key in action.events})
        self.actionsChanged.emit()

    trayChanged = Signal()

    @Property("QVariantList", notify=actionsChanged)
    def trayOptions(self):
        options = [{"key": key, "label": name} for key, (name, _) in tray_options.TOOLS.items()]
        return options + [{"key": "action:" + a.id, "label": actions.action_full_path(a)}
                          for a in self._actions if not a.command.startswith("ddtool:")]

    @Property(str, notify=islandChanged)
    def islandMode(self):
        mode = self._settings.value("island/mode", "local")
        return mode if mode in ("local", "off") or (sys.platform == "darwin" and mode in ("remote", "touch")) else "local"

    @Property(str, notify=islandChanged)
    def islandEdge(self):
        default = "notch" if QGuiApplication.platformName() == "cocoa" else "top"
        edge = self._settings.value("island/edge", default)
        return edge if edge in ("top", "bottom", "left", "right") else default

    @Slot(str)
    def setIslandEdge(self, edge):
        if edge not in ("top", "bottom", "left", "right", "notch"):
            return
        self._settings.setValue("island/edge", edge)
        self.configureIsland("local", self.islandStyle)

    @Property(str, notify=islandChanged)
    def islandDefault(self):
        return "commands" if self._settings.value("island/default") == "commands" else "home"

    @Slot(str)
    def setIslandDefault(self, page):
        if page in ("home", "commands") and page != self.islandDefault:
            self._settings.setValue("island/default", page)
            self.islandChanged.emit()

    @Property(str, notify=islandChanged)
    def islandStyle(self):
        return self._settings.value("island/style", "ink")

    @Slot(str, str)
    def configureIsland(self, mode, style):
        if mode not in ("local", "remote", "touch", "off") or style not in ("ink", "pearl", "pine"):
            return
        self._settings.setValue("island/mode", mode)
        self._settings.setValue("island/style", style)
        self.islandChanged.emit()

    @Property(str, notify=dashboardChanged)
    def islandSort(self):
        return self._settings.value("island/sort", "smart")

    @Slot(str)
    def setIslandSort(self, mode):
        if mode in ("smart", "recent", "name", "manual"):
            self._settings.setValue("island/sort", mode)
            self.dashboardChanged.emit()

    @Property("QVariantList", notify=dashboardChanged)
    def islandActions(self):
        pins = self._settings.value("island/pins", [], list)
        items = {a.id: {"key": a.id, "name": a.name, "group": a.menu_path or "快捷指令",
                        "pinned": a.id in pins} for a in self._actions}
        mode = self.islandSort
        if mode == "manual":
            order = self._settings.value("island/order", [], list)
        elif mode == "name":
            order = sorted(items, key=lambda k: items[k]["name"].casefold())
        else:
            order = [] if mode == "recent" else list(self.favorites)
            order.extend(r["key"] for r in self.recent)
        return [items[k] for k in dict.fromkeys([*pins, *order, *items]) if k in items]

    @Slot(str)
    def toggleIslandPin(self, key):
        if not any(a.id == key for a in self._actions):
            return
        pins = self._settings.value("island/pins", [], list)
        if key in pins:
            pins.remove(key)
        else:
            pins.insert(0, key)
        self._settings.setValue("island/pins", pins)
        self.dashboardChanged.emit()

    @Slot(str, str)
    def moveIslandAction(self, key, target):
        rows = self.islandActions
        keys = [row["key"] for row in rows]
        if key == target or key not in keys or target not in keys:
            return
        pins = [row["key"] for row in rows if row["pinned"]]
        # A drag never changes pin status. Clamp drops to the nearest valid slot.
        if key in pins:
            index = min(keys.index(target), len(pins) - 1)
            pins.remove(key)
            pins.insert(index, key)
            self._settings.setValue("island/pins", pins)
            self.dashboardChanged.emit()
        else:
            index = max(keys.index(target), len(pins))
            keys.remove(key)
            keys.insert(index, key)
            self._settings.setValue("island/order", keys)
            self.setIslandSort("manual")

    @Property("QStringList", notify=trayChanged)
    def trayPins(self):
        raw = self._settings.value("tray/pins", "null")
        try:
            keys = json.loads(raw)
        except (TypeError, ValueError):
            keys = None
        if not isinstance(keys, list):
            return tray_options.DEFAULTS.copy()
        available = {item["key"] for item in self.trayOptions}
        return list(dict.fromkeys(k for k in keys if isinstance(k, str) and k in available))

    @Slot("QStringList")
    def setTrayPins(self, keys):
        available = {item["key"] for item in self.trayOptions}
        pins = list(dict.fromkeys(k for k in keys if k in available))
        self._settings.setValue("tray/pins", json.dumps(pins))
        self._settings.sync()
        self.trayChanged.emit()

    @Slot()
    def resetTrayPins(self):
        self.setTrayPins(tray_options.DEFAULTS)

    def tray_power_status(self):
        return f"剩余 {(self._power.remaining_seconds + 59) // 60} 分钟" if self.powerActive else ""

    def tray_tree(self) -> actions.MenuTree:
        return actions.build_action_tree(self._actions)

    @Slot(str, str, str, str, str, bool, result=str)
    def saveAction(self, key: str, location: str, command: str, shell: str, terminal: str, keep: bool) -> str:
        def save() -> str:
            name, group = actions.split_location(location)
            if not name or not command.strip():
                raise ValueError("请填写操作名称和命令。")
            if actions.parse_menu_path(group or name)[0:1] in {("退出",), (actions.SETTINGS_MENU,)}:
                raise ValueError("该菜单名称由应用保留。")
            if command.lstrip().startswith("ddtool:"):
                raise ValueError("该命令前缀由应用保留。")
            if key and not self._editable(key):
                raise ValueError("只能修改已存在的自定义操作。")
            if self._shell.direct_run and f"action:{key}" in self._shell.targets:
                previous = next(action for action in self._actions if action.id == key)
                if (previous.command, previous.shell, previous.terminal, previous.keep_terminal) != (command.strip(), shell, terminal, keep):
                    self._disarm_direct_run()
            args = (location, command, keep, shell, terminal)
            saved = actions.update_quick_action(key, *args) if key else actions.add_quick_action(*args)
            if saved is None:
                raise ValueError("该操作已不存在。")
            self.refresh_actions()
            return saved.id

        saved = self._attempt(save, "操作已保存") or ""
        if saved and f"action:{saved}" in self._shell.targets:
            self._sync_changed_shell_actions()
        return saved

    @Slot(str)
    def deleteAction(self, key: str) -> None:
        if self._editable(key):
            index = next(i for i, item in enumerate(self._actions) if item.id == key)
            deleted = self._actions[index]
            if self._attempt(lambda: (actions.delete_quick_action(key), self.refresh_actions()), "操作已删除"):
                self._undo = [(index, deleted)]
                self.dashboardChanged.emit()
                self._sync_changed_shell_actions()

    @Slot(str, int)
    def moveAction(self, key: str, step: int) -> None:
        if step not in {-1, 1} or not self._editable(key):
            return
        def move() -> None:
            hierarchy = self._hierarchy()
            tree_key = f"a:{key}"
            siblings = hierarchy.children[hierarchy.parent(tree_key)]
            target = siblings.index(tree_key) + step
            if 0 <= target < len(siblings):
                hierarchy.move(tree_key, siblings[target], "before" if step < 0 else "after")
                self._save_hierarchy(hierarchy)
        self._attempt(move)

    def _editable(self, key: str) -> bool:
        return any(action.id == key and not key.startswith("preset-") for action in self._actions)

    @Slot(str, result=str)
    def setActionHotkey(self, key: str, sequence: str) -> str:
        def save() -> str:
            action = next((entry for entry in self._actions if entry.id == key), None)
            if action is None:
                raise ValueError("该操作已不存在。")
            normalized = normalize_hotkey(sequence)
            if normalized is None:
                raise ValueError("请使用修饰键加主键，例如 Ctrl+Shift+S。")
            if normalized:
                for other in self._actions:
                    other_key = normalize_hotkey(other.hotkey) or ""
                    if other.id != key and other_key == normalized:
                        raise ValueError(f"快捷键 {normalized} 已绑定到「{other.name}」，请勿重复。")
            saved = actions.set_action_hotkey(key, normalized)
            if saved is None:
                raise ValueError("该操作已不存在。")
            self.refresh_actions()
            return ""
        error = ""
        try:
            save()
        except (OSError, TypeError, ValueError, RuntimeError) as exc:
            error = str(exc)
            self._record("error", error)
            return error
        self._record("info", "快捷键已更新" if sequence.strip() else "快捷键已清除")
        return ""

    @Slot(str, result=str)
    def hotkeyLabel(self, sequence: str) -> str:
        normalized = normalize_hotkey(sequence)
        if normalized is None:
            return ""
        if IS_MACOS:
            return (
                normalized.replace("Meta+", "⌘")
                .replace("Ctrl+", "⌃")
                .replace("Alt+", "⌥")
                .replace("Shift+", "⇧")
            )
        return normalized.replace("Meta+", "Win+")

    @Property("QVariantList", notify=registrationsChanged)
    def registered(self):
        return self._registered

    def update_registrations(self, keys):
        self._registered = keys
        self.registrationsChanged.emit()

    @Property(str, notify=preferencesChanged)
    def launcherKey(self):
        return self._settings.value("launcher/key", "", str)

    @Slot(str, str, result=str)
    def keyIssue(self, key, raw):
        if not raw.strip():
            return ""
        sequence = normalize_hotkey(raw)
        if not sequence:
            return "请选择至少一个修饰键和一个主键。"
        if key != ":launcher" and sequence == self.launcherKey:
            return "已用于快速搜索。"
        for other in self._actions:
            if other.id != key and normalize_hotkey(other.hotkey) == sequence:
                return f"已绑定到「{other.name}」。"
        try:
            if self.check_hotkey:
                self.check_hotkey(key, sequence)
            elif sys.platform == "win32":
                return "全局快捷键服务未启动，请重启应用。"
        except (ValueError, OSError, RuntimeError) as exc:
            return str(exc)
        return ""

    @Slot(str, str, result=str)
    def bindKey(self, key, raw):
        issue = self.keyIssue(key, raw)
        if issue:
            return issue
        if key == ":launcher":
            self._settings.setValue("launcher/key", normalize_hotkey(raw))
            self.preferencesChanged.emit()
            self.actionsChanged.emit()
        else:
            error = self.setActionHotkey(key, raw)
            if error:
                return error
        if raw and self.check_hotkey and key not in self.registered:
            return "已保存，但系统未注册成功，请更换组合。"
        return ""

    @Slot(str)
    def beginTest(self, key):
        self._testing = key
        self._test_timer.start()

    @Slot()
    def endTest(self):
        if self._testing:
            self._testing = ""
            self._test_timer.stop()
            self.tested.emit("已结束测试")

    @Slot(str)
    def activateKey(self, key):
        if self._testing:
            if key == self._testing:
                self._testing = ""
                self._test_timer.stop()
                self.tested.emit("测试成功，已收到快捷键，未执行操作。")
            else:
                self.tested.emit("组合不匹配，请继续按目标快捷键。")
        elif key == ":launcher":
            self.paletteRequested.emit()
        else:
            self.runAction(key)

    @Slot(str, str, result=str)
    def searchTerms(self, name, group):
        return search_terms(name) + " " + search_terms(group)

    @Slot(QUrl, result=str)
    def pathOf(self, url):
        return url.toLocalFile()

    @Slot(str, str, result=str)
    def launchCommand(self, kind, target):
        target = target.strip()
        if not target or any(c in target for c in ("\n", "\r", "\x00")):
            return ""
        if kind == "url" and (not QUrl(target).isValid() or QUrl(target).scheme() not in ("http", "https") or not QUrl(target).host()):
            return ""
        if IS_MACOS:
            return ("zsh " if kind == "script" else "open ") + shlex.quote(target)
        return ("& " if kind == "script" else "Start-Process -FilePath ") + "'" + target.replace("'", "''") + "'"

    @Slot(bool)
    def setHotkeyRecording(self, recording: bool) -> None:
        if recording:
            self.recorder.start()
        else:
            self.recorder.stop()

    @Slot("QVariantMap", result="QVariantMap")
    def saveDraft(self, draft: dict) -> dict:
        key = draft.get("key", "")
        old = next((a for a in self._actions if a.id == key), None)
        try:
            if key and not old:
                raise ValueError("该操作已不存在。")
            hotkey = normalize_hotkey(draft.get("hotkey", ""))
            if hotkey is None:
                raise ValueError("无效的快捷键，请重新录制。")
            if hotkey and (not old or old.hotkey != hotkey or self.check_hotkey):
                issue = self.keyIssue(key, hotkey)
                if issue:
                    raise ValueError(issue)
            schedule = draft.get("schedule", "").strip()
            schedule = cron.validate(schedule) if schedule else ""
            if key.startswith("preset-"):
                entry = old
            else:
                name, group = draft["name"].strip(), draft["group"].strip()
                command = draft["command"].strip()
                if not name or not command or "/" in name or "\\" in name:
                    raise ValueError("请填写名称和命令，名称不能包含路径分隔符。")
                if actions.parse_menu_path(group or name)[0:1] in {("退出",), (actions.SETTINGS_MENU,)}:
                    raise ValueError("该菜单名称由应用保留。")
                if command.startswith("ddtool:"):
                    raise ValueError("该命令前缀由应用保留。")
                entry = actions.QuickAction(key or uuid.uuid4().hex, name, command, draft["keep"],
                                            group, draft["shell"], draft["terminal"])
                if old and self._shell.direct_run and f"action:{key}" in self._shell.targets:
                    if (old.command, old.shell, old.terminal, old.keep_terminal) != (
                            command, entry.shell, entry.terminal, entry.keep_terminal):
                        self._disarm_direct_run()
            entry = replace(entry, hotkey=hotkey, schedule=schedule, run_on_startup=draft.get("startup", False),
                            events=triggers.normalize(draft.get("events", old.events if old else ())))
            entries = [entry if a.id == key else a for a in self._actions]
            if not old:
                entries.insert(0, entry)
            actions.save_quick_actions(entries)
            self.refresh_actions()
            if f"action:{entry.id}" in self._shell.targets:
                self._sync_changed_shell_actions()
            if hotkey and self.check_hotkey and entry.id not in self.registered:
                return {"key": entry.id, "warning": "操作已保存，但系统注册失败，请换一个组合。"}
            self._record("info", "操作已保存")
            return {"key": entry.id}
        except (ValueError, OSError, RuntimeError) as exc:
            return {"error": str(exc)}

    @Property("QVariantList", notify=dashboardChanged)
    def favorites(self):
        return self._settings.value("home/favorites", ["preset-phone-screenshot", "preset-keep-awake"], list)

    @Slot(str)
    def favorite(self, key):
        keys = list(self.favorites)
        if key in keys:
            keys.remove(key)
        else:
            keys.append(key)
        self._settings.setValue("home/favorites", keys)
        self.dashboardChanged.emit()

    @Slot(str, str)
    def reorderFavorite(self, key, target):
        keys = list(self.favorites)
        if key in keys and target in keys:
            index = keys.index(target)
            keys.remove(key)
            keys.insert(index, key)
            self._settings.setValue("home/favorites", keys)
            self.dashboardChanged.emit()

    @Property("QVariantList", notify=dashboardChanged)
    def recent(self):
        try:
            values = json.loads(self._settings.value("home/recent", "[]", str))
            return [v for v in values if isinstance(v, dict) and "key" in v and "time" in v]
        except (ValueError, TypeError):
            return []

    @Property(bool, notify=dashboardChanged)
    def canUndo(self):
        return self._undo is not None

    @Slot("QVariantList")
    def deleteMany(self, keys):
        chosen = set(keys)
        deleted = [(i, a) for i, a in enumerate(self._actions) if a.id in chosen and self._editable(a.id)]
        if not deleted or len(chosen) != len(deleted):
            return
        entries = [a for a in self._actions if a.id not in chosen]
        if self._attempt(lambda: (actions.save_quick_actions(entries), self.refresh_actions()), "已删除选中的操作"):
            self._undo = deleted
            self.dashboardChanged.emit()
            self._sync_changed_shell_actions()

    @Slot()
    def undoDelete(self):
        if not self._undo:
            return
        entries = list(self._actions)
        for index, item in self._undo:
            if any(a.id == item.id or (item.hotkey and a.hotkey == item.hotkey) for a in entries):
                self._record("error", "操作或快捷键已存在，无法恢复。")
                return
            entries.insert(index, item)
        if self._attempt(lambda: (actions.save_quick_actions(entries), self.refresh_actions()), "已恢复操作"):
            self._undo = None
            self.dashboardChanged.emit()

    @Property(str, notify=phoneChanged)
    def phoneStatus(self):
        return self._phone

    @Property(str, notify=phoneChanged)
    def phoneTransport(self):
        if self._serial.startswith("emulator-"):
            return "模拟器"
        if ":" in self._serial or "._adb-tls-connect." in self._serial:
            return "无线"
        return "设备"

    @Property(bool, notify=phoneChanged)
    def connected(self):
        return self._connected

    @Property(str, notify=phoneChanged)
    def iphoneStatus(self):
        return self._iphone

    @Property(bool, notify=phoneChanged)
    def iphoneConnected(self):
        return self._iphone_connected

    @Property("QVariantList", notify=phoneChanged)
    def iphoneDevices(self):
        return self._iphone_devices

    @Property(bool, notify=phoneChanged)
    def mirroring(self):
        return self.mirror_view.active or (self.mirror.process is not None and self.mirror.process.poll() is None)

    @Property(bool, notify=phoneChanged)
    def sharing(self):
        return self.network.process is not None and self.network.process.poll() is None

    @Slot(str, str)
    def _phone_result(self, message, serial):
        self._checking = False
        self._phone, self._serial, self._connected = message, serial, bool(serial)
        self.phoneChanged.emit()

    @Slot(str, bool, object)
    def _iphone_result(self, message, connected, rows):
        self._checking_iphone = False
        self._iphone, self._iphone_connected, self._iphone_devices = message, bool(connected), list(rows or [])
        self.phoneChanged.emit()

    @Slot()
    def checkPhone(self):
        if self._checking:
            return
        self._checking = True

        def probe():
            from ddtool.phone_forward import _find_adb
            try:
                adb = _find_adb()
                if not adb:
                    self._devices.emit([])
                    self._phoneResult.emit("未找到 ADB，请先打开移动开发并启动 Android 镜像。", "")
                    return
                result = subprocess.run([str(adb), "devices", "-l"], capture_output=True, timeout=6,
                                        creationflags=subprocess_creation_flags(), check=True)
                rows = [line.split() for line in result.stdout.decode(errors="replace").splitlines()
                        if line.strip() and not line.startswith(("List of devices", "*"))]
                self._devices.emit(devices(rows))
                if len(rows) != 1 or len(rows[0]) < 2 or rows[0][1] != "device":
                    message = "请只连接一台设备" if len(rows) > 1 else (
                        "设备未授权或离线，请在手机上允许 USB 调试" if rows else "连接 Android 手机并打开 USB 调试")
                    self._phoneResult.emit(message, "")
                    return
                model = next((part[6:].replace("_", " ") for part in rows[0] if part.startswith("model:")), "Android")
                self._phoneResult.emit(f"{model} · 已连接", rows[0][0])
            except (OSError, subprocess.SubprocessError) as exc:
                self._devices.emit([])
                self._phoneResult.emit(f"检测失败：{exc}", "")
        self._executor.submit(probe)

    @Slot()
    def checkIPhone(self):
        if self._checking_iphone:
            return
        self._checking_iphone = True

        def probe():
            from ddtool.iphone_usb import iphone_status, list_iphones
            try:
                rows = list_iphones()
                message, connected = iphone_status(rows)
                self._iphoneResult.emit(message, connected, rows)
            except Exception as exc:
                self._iphoneResult.emit(f"检测失败：{exc}", False, [])
        self._executor.submit(probe)

    @Slot(QUrl)
    def installApk(self, url):
        serial = self._serial
        path = Path(url.toLocalFile())
        if not serial or not path.is_file() or path.suffix.lower() != ".apk":
            self._record("error", "请检查设备连接并选择 APK 文件。")
            return

        def install():
            self._report_task("info", file_tools.install_apk(path, serial))

        self._submit("安装 APK", install)

    @Property(bool, notify=phoneChanged)
    def forwarding(self):
        return self.forward.active

    @Property("QVariantList", constant=True)
    def eventGroups(self):
        return [{"title": title, "items": [{"key": key, "label": label} for key, label in group.items()]}
                for title, group in triggers.GROUPS.items()]

    @Slot(str, bool, str, "QVariantList", result=str)
    def setActionAutomation(self, key: str, run_on_startup: bool, schedule: str, events=()) -> str:
        try:
            if not any(entry.id == key for entry in self._actions):
                raise ValueError("该操作已不存在。")
            expression = cron.validate(schedule) if schedule.strip() else ""
            if actions.set_action_fields(key, run_on_startup=run_on_startup, schedule=expression,
                                         events=triggers.normalize(events)) is None:
                raise ValueError("该操作已不存在。")
        except (OSError, ValueError) as exc:
            self._record("error", str(exc))
            return str(exc)
        self.refresh_actions()
        self._record("info", "自动运行设置已更新")
        return ""

    @Slot(str, result="QVariantMap")
    def cronPreview(self, expression: str) -> dict:
        try:
            runs = cron.next_runs(" ".join(expression.split()), 3)
        except ValueError as exc:
            return {"valid": False, "label": "", "message": str(exc)}
        weekdays = "一二三四五六日"
        times = "；".join(f"{run:%m-%d} 周{weekdays[run.weekday()]} {run:%H:%M}" for run in runs)
        return {"valid": True, "label": cron.describe(expression),
                "message": f"接下来：{times}" if times else "未来 5 年内不会触发"}

    @Slot(str)
    def _trigger(self, key):
        now = time.monotonic()
        for action in self._actions:
            if key not in action.events:
                continue
            # A wake may also produce unlock, display and network notifications.
            group = "resume" if key in {"unlock", "wake", "light", "online", "wifi_on", "lan_on", "switch"} else key
            if key in {"offline", "wifi_off", "lan_off"}:
                group = "disconnect"
            last, stamp = self._last_event.get(action.id, ("", -10))
            if group == last and now - stamp < 10:
                continue
            self._last_event[action.id] = (group, now)
            self._record("info", f"{triggers.LABELS[key]}触发：{action.name}")
            self._run_action(action, automatic=True)

    @Slot()
    def run_exit_actions(self):
        self._trigger("exit")

    def run_startup_actions(self) -> None:
        for action in [entry for entry in self._actions if entry.run_on_startup]:
            self._record("info", f"启动时运行：{action.name}")
            self._run_action(action, automatic=True)

    def _tick_schedule(self) -> None:
        minute = datetime.now().replace(second=0, microsecond=0)
        if minute == self._last_schedule_minute:
            return
        self._last_schedule_minute = minute
        for action in self._actions:
            if not action.schedule:
                continue
            try:
                due = cron.CronExpression.parse(action.schedule).matches(minute)
            except ValueError:
                continue
            if due:
                self._record("info", f"定时运行：{action.name}")
                self._run_action(action, automatic=True)

    def _sync_schedule_timer(self) -> None:
        if any(action.schedule for action in self._actions):
            if not self._schedule_timer.isActive():
                self._last_schedule_minute = datetime.now().replace(second=0, microsecond=0)
                self._schedule_timer.start()
        else:
            self._schedule_timer.stop()

    @Slot(str)
    def runAction(self, key: str) -> None:
        action = next((action for action in self._actions if action.id == key), None)
        if action is not None:
            self._run_action(action)

    def _run_action(self, action: actions.QuickAction, folder: Path | None = None, *, automatic: bool = False) -> None:
        recent = [{"key": action.id, "time": datetime.now().strftime("%m-%d %H:%M"), "auto": automatic}]
        recent.extend(item for item in self.recent if item["key"] != action.id)
        self._settings.setValue("home/recent", json.dumps(recent[:20]))
        self.dashboardChanged.emit()
        if action.command == actions.BUILTIN_COMMAND_KEEP_AWAKE:
            self.navigate.emit("power")
        elif action.command == actions.BUILTIN_COMMAND_POSTPONE_LOCK:
            self.postponeLock()
        elif action.command == actions.BUILTIN_COMMAND_LOCK_NOW:
            self.lockNow()
        elif action.command == actions.BUILTIN_COMMAND_PHONE_SCREENSHOT:
            self._submit("手机快捷截屏", self._capture_phone_screenshot)
        else:
            def run() -> None:
                errors: list[str] = []
                reporter = Reporter(lambda _level, message: errors.append(message))
                if folder is None:
                    actions.run_quick_action(action, reporter)
                else:
                    actions.run_quick_action(action, reporter, working_directory=folder)
                if errors:
                    self._report_task("error", "\n".join(errors))
                else:
                    self._report_task("info", f"已发起：{action.name}（不跟踪命令退出状态）")
            if automatic:
                self._auto_executor.submit(run)
            else:
                self._submit(action.name, run)

    @Slot(str)
    def runDevice(self, operation: str) -> None:
        if self.mirror_view.active and operation in ("mirror", "stop-mirror"):
            if operation == "stop-mirror":
                self.mirror_view.stop()
            return
        operations = {
            "mirror": ("启动移动开发", self.mirror.start),
            "stop-mirror": ("停止移动开发", self.mirror.stop),
            "mcp": ("安装手机 MCP", self.forward.install),
            "stop-mcp": ("停止 MCP 端口映射", self.forward.stop),
            "network": ("启动网络共享", self.network.start),
            "stop-network": ("停止网络共享", self._stop_network),
            "screenshot": ("手机快捷截屏", self._capture_phone_screenshot),
        }
        if operation in operations:
            name, callback = operations[operation]
            self._submit(name, callback)

    def _capture_phone_screenshot(self) -> None:
        self.screenshotStatus.emit("正在截屏…", False)
        try:
            png = capture_phone_png()
        except Exception as exc:
            self.screenshotStatus.emit("截屏失败 · 查看运行动态", True)
            self._report_task("error", str(exc))
            return
        self._screenshotReady.emit(png)

    @Slot(object)
    def _apply_phone_screenshot(self, png: object) -> None:
        if not isinstance(png, (bytes, bytearray, QByteArray)):
            self.screenshotStatus.emit("图片传输失败", True)
            self._screenshot_result(True, "截屏传输失败，剪贴板未收到图片字节。")
            return
        try:
            copy_png_to_clipboard(bytes(png))
        except RuntimeError as exc:
            self.screenshotStatus.emit("复制失败 · 查看运行动态", True)
            self._screenshot_result(True, str(exc))
            return
        self.screenshotStatus.emit("已复制到剪贴板", False)
        self._screenshot_result(False, "已截屏并复制到剪贴板，可直接粘贴。")

    def _screenshot_result(self, error, message):
        self._deliver_tool(dict(title="手机快捷截屏", error=error, brief=not error, message=message))

    def _stop_network(self) -> None:
        self.network.stop()
        self._report_task("info", "网络共享已停止。")

    @Slot()
    def postponeLock(self) -> None:
        try:
            self.lock_screen.postpone()
        except (OSError, TypeError, ValueError, RuntimeError) as exc:
            self._deliver_tool(dict(title="推迟锁屏", message=str(exc), error=True))
        else:
            self._deliver_tool(dict(title="推迟锁屏", message="已推迟 1 小时后自动锁屏", error=False, brief=True))

    @Slot()
    def lockNow(self) -> None:
        self._attempt(self.lock_screen.cancel, "")
        self._attempt(lock_workstation, "已立即锁屏")

    def _restore_shutdown(self):
        self._shutdown = None
        self._shutdown_note = ""
        raw = self._settings.value("power/shutdown")
        if raw:
            try:
                plan = ShutdownPlan(**json.loads(raw))
                now = datetime.now()
                self._set_shutdown(plan if plan.due > now.timestamp() else plan.following(now))
            except (ValueError, TypeError, OverflowError, OSError, AttributeError):
                self._settings.remove("power/shutdown")

    def _set_shutdown(self, plan):
        self._shutdown = plan
        self._shutdown_note = ""
        if plan:
            self._settings.setValue("power/shutdown", json.dumps(vars(plan)))
            self._shutdown_timer.start()
        else:
            self._settings.remove("power/shutdown")
            self._shutdown_timer.stop()
        self._settings.sync()
        self.shutdownChanged.emit()

    @Property(bool, notify=shutdownChanged)
    def shutdownActive(self):
        return self._shutdown is not None

    @Property(str, notify=shutdownChanged)
    def shutdownCountdown(self):
        return self._shutdown.countdown(datetime.now()) if self._shutdown else ""

    @Property(str, notify=shutdownChanged)
    def shutdownStatus(self):
        plan = self._shutdown
        if not plan:
            return self._shutdown_note or "未设置关机计划"
        due = datetime.fromtimestamp(plan.due)
        return f"{plan.label} · 下次 {due:%m-%d %H:%M:%S} · 剩余 {self.shutdownCountdown}"

    @Slot(str, str, result=str)
    def scheduleShutdown(self, mode, value):
        try:
            self._set_shutdown(ShutdownPlan.create(mode, value.strip(), datetime.now()))
        except ValueError as error:
            return str(error)
        return ""

    @Slot()
    def cancelShutdown(self):
        self._set_shutdown(None)

    def _tick_shutdown(self):
        plan = self._shutdown
        if not plan:
            return
        now = datetime.now()
        late = now.timestamp() - plan.due
        if late >= 0:
            self._set_shutdown(plan.following(now))
            # Never catch up after a long sleep or a clock jump.
            if late < 10:
                try:
                    request_shutdown()
                    self._shutdown_note = "已向系统请求关机"
                except OSError as error:
                    self._shutdown_note = f"关机请求失败：{error}"
                    self._record("error", self._shutdown_note)
            else:
                self._shutdown_note = "已跳过错过的关机时间"
        self.shutdownChanged.emit()

    @Slot(int, str, bool)
    def startPower(self, minutes: int, end: str, allow_display_off: bool) -> None:
        if not 1 <= minutes <= MAX_KEEP_AWAKE_MINUTES:
            self._record("error", f"请输入 1 到 {MAX_KEEP_AWAKE_MINUTES} 分钟。")
            return
        self._attempt(lambda: self.keep_awake.start(minutes * 60, EndAction(end), allow_display_off=allow_display_off), "已启用防睡眠")
        self._tick_power()
        if self._power.active:
            self._timer.start()

    @Slot()
    def stopPower(self) -> None:
        self._attempt(lambda: self.keep_awake.stop(run_end_action=False), "已停止防睡眠")
        self._tick_power()

    @Slot()
    def _tick_power(self) -> None:
        self._power = self.keep_awake.status()
        if not self._power.active:
            self._timer.stop()
        self.powerChanged.emit()

    @Slot(QUrl)
    def exportConfig(self, url: QUrl) -> None:
        if url.isLocalFile():
            self._attempt(lambda: Path(url.toLocalFile()).write_text(
                json.dumps(build_export_payload(actions.dump_quick_actions_store()), ensure_ascii=False, indent=2),
                encoding="utf-8",
            ), "配置已导出")

    @Slot(QUrl)
    def importConfig(self, url: QUrl) -> None:
        if not url.isLocalFile() or self._busy:
            return
        def load() -> None:
            raw = json.loads(Path(url.toLocalFile()).read_text(encoding="utf-8-sig"))
            config_data, action_data = parse_import_payload(raw)
            if config_data is None and action_data is None:
                raise ValueError("配置文件没有可导入的内容。")
            config = AppConfig.from_dict(config_data) if config_data is not None else None
            if action_data is not None:
                self._disarm_direct_run()
                actions.replace_quick_actions_store(action_data)
                self._undo = None
                self._settings.remove("home/recent")
                self.dashboardChanged.emit()
            if config is not None:
                save_config(config)
                self._config = config
                self.mirror.config = config
                self.forward.config = config
                self.network.config = config
            self.refresh_actions()
            self._sync_changed_shell_actions()
        self._attempt(load, "配置已导入；运行导入的命令前请检查内容。")

    def _attempt(self, callback: Callable, success: str = ""):
        try:
            result = callback()
        except (OSError, TypeError, ValueError, RuntimeError) as exc:
            self._record("error", str(exc))
            return None
        if success:
            self._record("info", success)
        return result

    def _report_task(self, level, message):
        # Only collect reports from this worker. Scheduled jobs and controller
        # callbacks on other threads keep their own log entries.
        reports = getattr(self._task_context, "reports", None)
        if reports is None:
            self._reported.emit(level, message)
        else:
            reports.append((level, message))

    def _submit(self, name: str, callback: Callable[[], None], *, quiet=False) -> None:
        if self._busy:
            self._deliver_tool(dict(title=name, message="请等待正在处理的操作。", error=False, brief=True, busy=True))
            return
        self._busy = True
        self.busyChanged.emit()
        if not quiet:
            self._tool_name = name
            self.toolProgress.emit(name, 0)
            self._record("info", f"正在处理：{name}", toast=False)

        def run() -> None:
            reports = self._task_context.reports = []
            try:
                callback()
            except Exception as exc:
                logging.getLogger(__name__).exception("Operation failed")
                reports.append(("error", f"{name}：{exc}"))
            finally:
                del self._task_context.reports
                if reports or (not quiet and callback != self._capture_phone_screenshot):
                    error = any(level == "error" for level, _ in reports)
                    message = "\n".join(str(text) for _, text in reports) or f"{name}已结束"
                    self._toolDone.emit(dict(title=name, message=message, error=error, brief=not error))
                self._finished.emit()

        self._executor.submit(run)

    @Slot()
    def _finish(self) -> None:
        self._busy = False
        if self._tool_queue:
            self._run_tool(*self._tool_queue.popleft())
            return
        if self._tool_name:
            self._tool_name = ""
            self.toolProgress.emit("", 0)
        self.busyChanged.emit()
        self.phoneChanged.emit()

    @Slot(str, str)
    def _record(self, level: str, message: str, *, toast=True) -> None:
        entry = {"level": level, "text": message, "time": datetime.now().strftime("%H:%M:%S")}
        self._activity = [entry, *self._activity[:199]]
        self._latest = message.splitlines()[0] if message else ""
        self._latest_error = level == "error"
        self.activityChanged.emit()
        self.latestChanged.emit()
        if toast:
            self.toastRequested.emit()

    def close(self) -> None:
        self.mirror_view.close()
        self.recorder.stop()
        self._timer.stop()
        self._schedule_timer.stop()
        self._shutdown_timer.stop()
        self._cancel_update.set()
        self.monitor.close()
        self._auto_executor.shutdown(wait=True)
        self._executor.shutdown(wait=True, cancel_futures=True)
        self.mirror_view.manager.close()
        self._update_executor.shutdown(wait=False, cancel_futures=True)
        callbacks = [self.lock_screen.cancel, self.keep_awake.stop, self.mirror.stop, self.forward.stop]
        if self.network.process is not None or self.network.dns_proxy is not None:
            callbacks.append(self.network.stop)
        for callback in callbacks:
            try:
                callback()
            except Exception:
                logging.getLogger(__name__).exception("Shutdown cleanup failed")
        self._settings.sync()
