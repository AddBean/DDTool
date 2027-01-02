"""Qt owns the catalog and permissions. Only blocking work runs off the GUI thread."""

import asyncio
from concurrent.futures import Future
from datetime import datetime
import hashlib
import json
import secrets
from threading import Thread
import time

from PySide6.QtCore import QObject, Property, Signal, Slot, Qt, QTimer
from PySide6.QtWidgets import QMessageBox

from . import config
from .mcp_clients import CLIENTS, address, free_port, configure, write_private
from .mcp_schema import publication
from .mcp_tools import catalog
from .mcp_routes import Router, path_for, MODULES, DEVICE_GROUPS, DEVICE_SECTION


class McpBridge(QObject):
    changed = Signal()
    queued = Signal(object)
    finished = Signal(str)
    audited = Signal(object)
    online = Signal()
    connections = Signal(object)

    def __init__(self, wb):
        super().__init__(wb)
        self.wb = wb
        self.path = config.get_config_dir() / "ddtool-mcp.json"
        self.data = dict(
            port=0,
            enabled=False,
            confirmSensitive=False,
            tokens={k: secrets.token_urlsafe(32) for k in CLIENTS},
            published={},
            paused={},
            disabled=[],
            disabledModules=[],
            legacy=False,
            grants={},
            logs=[],
        )
        self.message = ""
        self.cliStatus = ''
        self.status = "已关闭"
        self.transport = self.thread = self.prompt = None
        self.stopping = False
        self.clients = []
        self.connected = []
        self.connections.connect(self._connections)
        self.queued.connect(self._receive, Qt.QueuedConnection)
        self.finished.connect(self._finished)
        self.online.connect(self._online)
        self.audited.connect(self._audit)
        wb.actionsChanged.connect(self.refresh)
        self.configFailed = False
        if self.path.exists():
            try:
                self.data.update(json.loads(self.path.read_text(encoding="utf8")))
            except (ValueError, OSError):
                self.configFailed = True
                self.message = "MCP 配置读取失败，服务已关闭"
                self.data["enabled"] = False

        if not self.data["port"]:
            self.data["port"] = free_port()

    @Slot()
    def setupCli(self):
        if self.data.get("cliEnabled", True):
            self.configureCli(True)

    @Slot(bool)
    def configureCli(self, enabled):
        from .cli_install import install
        import sys

        if self.configFailed or not getattr(sys, "frozen", False):
            self.cliStatus = "需要已打包应用及有效 MCP 配置"
            self.changed.emit()
            return
        previous = self.data.copy()
        try:
            self.cliStatus = install(enabled)
            if enabled:
                self.data.setdefault("cliToken", secrets.token_urlsafe(32))
                if not self.path.exists():
                    self.data.update(enabled=True, confirmSensitive=True)
            else:
                self.data.pop("cliToken", None)
            self.data["cliEnabled"] = enabled
            if previous != self.data:
                self.save()
                if self.thread:
                    self.stop()
        except (OSError, UnicodeError) as exc:
            self.data = previous
            self.cliStatus = str(exc)
        self.changed.emit()

    def _connections(self, clients):
        self.connected = clients
        self.changed.emit()

    def save(self):
        write_private(self.path, json.dumps(self.data, ensure_ascii=False))

    @Slot()
    def refresh(self):
        self.changed.emit()
        t = self.transport
        if t and t.server.started and t.loop.is_running():
            t.loop.call_soon_threadsafe(lambda: asyncio.create_task(t.notify()))

    @Slot()
    def inspectClients(self):
        self.clients = []
        for client, token in self.data["tokens"].items():
            try:
                installed = configure(client, token, port=self.data["port"])
                note = "已配置" if installed else "未配置"
            except Exception:
                installed = False
                note = "无法读取或已有同名配置"
            self.clients.append(dict(name=client, installed=installed, note=note))
        self.changed.emit()

    @Slot(str, bool)
    def configureClient(self, client, install):
        try:
            self.save()
            configure(
                client, self.data["tokens"][client], install, port=self.data["port"]
            )
            if not install:
                self.data["tokens"][client] = secrets.token_urlsafe(32)
                self.data["grants"] = {
                    k: v
                    for k, v in self.data["grants"].items()
                    if v["client"] != client
                }
                self.save()
                if self.thread:
                    self.stop()
            self.message = "配置已更新，请重启对应客户端"
        except Exception:
            self.message = "无法更改配置，请检查同名条目、文件格式和权限"
        self.inspectClients()

    def ensureClientReady(self, client):
        if client not in self.data["tokens"]:
            return f"不支持的客户端：{client}"
        if not self.data["enabled"]:
            self.enable(True)
            if not self.data["enabled"]:
                return self.message or "无法开启 MCP 服务"
        elif not self.thread:
            self.start()
        try:
            token = self.data["tokens"][client]
            port = self.data["port"]
            installed = configure(client, token, port=port)
            if not installed:
                self.save()
                configure(client, token, True, port=port)
                self.message = f"已为 {client} 自动配置豆荚 MCP"
                self.inspectClients()
        except Exception as exc:
            return f"无法为 {client} 自动配置 MCP：{exc}"
        return ""

    @Property("QVariantMap", notify=changed)
    def state(self):
        tools = [
            dict(
                name=t.name,
                module=path_for(t.name)[0],
                section=DEVICE_SECTION.get(t.name, ""),
                route=".".join(path_for(t.name)),
                description=t.description,
                group=t.group,
                sensitive=t.sensitive,
                enabled=t.name not in self.data["disabled"],
            )
            for t in catalog(self.wb, self).values()
        ]
        return dict(
            cliStatus=self.cliStatus,
            cliEnabled=bool(self.data.get("cliToken")),
            status=self.status,
            url=address(self.data["port"]),
            message=self.message,
            clients=self.clients,
            connected=self.connected,
            tools=tools,
            deviceGroups=[
                dict(name=k, title=title, enabled=k not in self.data["disabledModules"])
                for k, (title, _) in DEVICE_GROUPS.items()
            ],
            legacy=self.data["legacy"],
            modules=[
                dict(
                    name=k, description=v, enabled=k not in self.data["disabledModules"]
                )
                for k, v in MODULES.items()
                if any(t["module"] == k for t in tools)
            ],
            enabled=self.data["enabled"],
            confirmSensitive=self.data["confirmSensitive"],
            grants=[dict(key=k, **v) for k, v in self.data["grants"].items()],
            logs=self.data["logs"],
            published=self.data["published"],
        )

    @Slot(bool)
    def setConfirmSensitive(self, value):
        previous = self.data["confirmSensitive"]
        self.data["confirmSensitive"] = value
        try:
            self.save()
        except OSError:
            self.data["confirmSensitive"] = previous
            self.message = "权限设置保存失败，请检查配置目录权限"
        self.changed.emit()

    @Slot(str)
    def revoke(self, key):
        self.data["grants"].pop(key, None)
        self.save()
        self.changed.emit()

    @Slot(bool)
    def setLegacy(self, value):
        self.data["legacy"] = value
        self.save()
        self.refresh()

    @Slot(str, bool)
    def enableModule(self, module, enabled):
        if module not in MODULES and module not in DEVICE_GROUPS:
            return
        disabled = set(self.data["disabledModules"])
        if enabled:
            disabled.discard(module)
        else:
            disabled.add(module)
        self.data["disabledModules"] = sorted(disabled)
        self.save()
        self.refresh()

    @Slot(str, bool)
    def enableTool(self, name, enabled):
        disabled = set(self.data["disabled"])
        if enabled:
            disabled.discard(name)
        else:
            disabled.add(name)
        self.data["disabled"] = sorted(disabled)
        self.save()
        self.refresh()

    def publish(self, key, settings):
        if not settings and key not in self.data["published"]:
            return dict(tool="")
        if settings:
            previous = self.data["published"].get(key)
            default = (
                previous.get("independent", True) if previous else self.data["legacy"]
            )
            settings = dict(settings)
            settings.setdefault("independent", default)
            if settings["name"] == "help" and not settings["independent"]:
                raise ValueError("help 为保留操作名，请改名或独立发布")
            name, _ = publication(settings)
            if any(
                k != key
                and v["name"] == settings["name"]
                and any(i["key"] == k for i in self.wb.actionItems)
                for k, v in self.data["published"].items()
            ):
                raise ValueError("工具名已存在")
            self.data["published"][key] = settings
        else:
            name = ""
            self.data["published"].pop(key, None)
        self.save()
        self.refresh()
        if settings and not self.data["legacy"] and not settings["independent"]:
            return dict(tool="custom", action=settings["name"])
        return dict(tool=name)

    @Slot(str, "QVariantMap", result=str)
    def setPublication(self, key, settings):
        try:
            self.publish(key, settings)
            return ""
        except (ValueError, OSError) as e:
            return str(e)

    @Slot(bool)
    def enable(self, value):
        self.data["enabled"] = value
        try:
            self.save()
        except OSError:
            self.message = "无法保存 MCP 配置"
            self.data["enabled"] = False
            value = False
        if value:
            self.start()
        else:
            self.stop()
        self.changed.emit()

    def start(self):
        if self.thread or not self.data["enabled"]:
            return
        self.status = "启动中"
        self.stopping = False
        self.thread = Thread(target=self._run, daemon=True)
        self.thread.start()
        self.changed.emit()

    def _run(self):
        async def serve():
            from .mcp_transport import Transport

            tokens = self.data["tokens"].copy()
            if self.data.get("cliToken"):
                tokens["CLI"] = self.data["cliToken"]
            transport = self.transport = Transport(self, tokens)
            if self.stopping:
                return
            task = asyncio.create_task(transport.server.serve())
            while not task.done() and not transport.server.started:
                await asyncio.sleep(0.05)
            if transport.server.started:
                self.online.emit()
            await task

        try:
            asyncio.run(serve())
        except (Exception, SystemExit) as e:
            self.finished.emit("启动失败，请检查端口占用和依赖 · " + type(e).__name__)
        else:
            self.finished.emit("已关闭")

    def _online(self):
        self.status = "运行中"
        self.changed.emit()

    def _finished(self, status):
        self.transport = self.thread = None
        self.connected = []
        self.status = status
        if self.stopping and self.data["enabled"]:
            self.start()
        self.changed.emit()

    def stop(self):
        self.stopping = True
        if self.prompt:
            self.prompt.reject()
        if self.transport:
            self.transport.server.should_exit = True
            self.status = "停止中"

    def shutdown(self):
        self.stop()
        if self.thread:
            self.thread.join(2)

    async def gui(self, fn):
        future = Future()
        self.queued.emit((future, fn))
        return await asyncio.wait_for(asyncio.wrap_future(future), 120)

    def _receive(self, pair):
        future, fn = pair
        if future.done():
            return
        try:
            result = fn(future)
        except Exception as e:
            if not future.done():
                future.set_exception(e)
        else:
            if result is not None and not future.done():
                future.set_result(result)

    def available(self):
        if self.stopping or not self.data["enabled"]:
            raise PermissionError("服务已关闭")
        return {
            k: v
            for k, v in catalog(self.wb, self).items()
            if k not in self.data["disabled"]
            and path_for(k)[0] not in self.data["disabledModules"]
            and DEVICE_SECTION.get(k) not in self.data["disabledModules"]
            and not (
                k == "get_annotation_context"
                and "get_annotation_image" in self.data["disabled"]
            )
        }

    def approve(self, client, tool, args, future, label):
        current = self.available().get(tool.name)
        if not current or current.schema != tool.schema:
            raise ValueError("工具已变更")

        def start(live):
            if live.background:
                if live.name in {"phone_act", "phone_snapshot", "phone_session"}:
                    blocked = set(self.data["disabled"])
                    blocked.update(name for name, section in DEVICE_SECTION.items()
                                   if section in self.data["disabledModules"])
                    return live.bind(dict(args, _client=client, _disabled=tuple(blocked))), None
                return live.bind(args), None
            return None, live.handler(args)

        if not self.data["confirmSensitive"] or not current.sensitive:
            return start(current)
        version = current.version(args)
        details = json.dumps(
            [args, version], ensure_ascii=False, sort_keys=True, indent=2
        )
        fingerprint = hashlib.sha256(
            (
                client
                + "\n"
                + tool.name
                + "\n"
                + details
                + json.dumps(current.schema, sort_keys=True)
            ).encode()
        ).hexdigest()

        def execute(always=False):
            live = self.available().get(tool.name)
            if (
                not live
                or live.schema != current.schema
                or live.version(args) != version
            ):
                raise ValueError("工具内容已变更，请重试")
            if always:
                self.data["grants"][fingerprint] = dict(
                    client=client,
                    name=label,
                    time=datetime.now().isoformat(timespec="seconds"),
                )
                self.save()
                self.changed.emit()
            return start(live)

        if fingerprint in self.data["grants"]:
            return execute()
        if self.prompt:
            raise PermissionError("另一项请求正在等待确认")
        box = self.prompt = QMessageBox()
        box.setWindowTitle("豆荚工具 · MCP 授权")
        box.setIcon(QMessageBox.Question)
        box.setTextFormat(Qt.PlainText)
        box.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        box.setText(f"{client} 请求调用 {label}")
        box.setInformativeText(
            f"{tool.description}\n\n请展开详细信息核对参数和脚本。\n“始终允许”仅适用于相同客户端、参数和工具内容。"
        )
        box.setDetailedText(details)
        once = box.addButton("允许本次", QMessageBox.AcceptRole)
        always = box.addButton("始终允许", QMessageBox.YesRole)
        deny = box.addButton("拒绝", QMessageBox.RejectRole)
        box.setDefaultButton(deny)
        box.setEscapeButton(deny)

        def answer(_):
            self.prompt = None
            box.deleteLater()
            if future.done():
                return
            if box.clickedButton() not in (once, always):
                future.set_exception(PermissionError("用户拒绝或确认超时"))
            else:
                self._receive(
                    (future, lambda f: execute(box.clickedButton() == always))
                )

        box.finished.connect(answer)
        QTimer.singleShot(110000, box, box.reject)
        box.show()
        box.raise_()
        box.activateWindow()

    def _router(self):
        return Router(self.available(), self.data, self.wb.mirror_view.annotations.rows)

    async def dispatch(self, client, name, args):
        from jsonschema import Draft202012Validator

        if name is None:
            return await self.gui(lambda f: list(self._router().entries()))
        start = time.monotonic()
        outcome = "失败"
        tool = None
        label = name if name in MODULES else "未知工具"
        try:
            tool, resolved = await self.gui(
                lambda f: self._router().resolve(name, args)
            )
            if name in MODULES:
                label = name + "." + args["action"]
                if label == "annotation.get":
                    label += "." + args.get("params", {}).get("view", "context")
            elif tool:
                label = tool.name
            if tool is None:
                outcome = "完成"
                return resolved
            candidates = (
                name == "annotation"
                and args["action"] == "get"
                and tool.name == "list_annotations"
            )
            args = resolved
            if not Draft202012Validator(tool.schema).is_valid(args):
                required = ", ".join(tool.schema["required"]) or "无"
                raise ValueError(
                    f"参数不符合工具定义，必填：{required}。请用 action=help 查看参数和示例"
                )
            background, result = await self.gui(
                lambda f: self.approve(client, tool, args, f, label)
            )
            if background:
                result = await asyncio.to_thread(background)
            if candidates:
                result = dict(
                    candidates=sorted({r["project"] for r in result}),
                    hint="请指定 project",
                )
            outcome = (
                "完成"
                if not isinstance(result, dict) or not result.get("exitCode")
                else "非零退出"
            )
            if tool.name == "phone_act" and isinstance(result, dict) and result.get("stoppedAt"):
                index = result["stoppedAt"]
                steps = args.get("steps", [args])
                if isinstance(index, int) and 1 <= index <= len(steps):
                    outcome = f"第 {index} 步 {steps[index - 1].get('action', '操作')} 未通过"
            return result
        except PermissionError:
            outcome = "拒绝"
            raise
        except KeyError:
            raise ValueError("工具不可用或缺少参数") from None
        finally:
            self.audited.emit(
                dict(
                    time=datetime.now().strftime("%m-%d %H:%M:%S"),
                    client=client,
                    name=label,
                    params=", ".join(k for k in args if k in tool.schema["properties"])[
                        :120
                    ]
                    if tool
                    else "",
                    result=outcome,
                    ms=round((time.monotonic() - start) * 1000),
                )
            )

    def _audit(self, row):
        self.data["logs"] = [row, *self.data["logs"][:199]]
        try:
            self.save()
        except OSError:
            self.message = "调用记录写入失败，请检查配置目录权限"
        self.changed.emit()
