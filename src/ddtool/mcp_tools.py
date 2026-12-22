"""Build a fresh catalog from the same Workbench state as the desktop."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Callable

from PySide6.QtCore import QUrl
from . import mobile_manager as mobile, triggers, quick_actions
from .annotations import STATUSES
from .platform import IS_MACOS, subprocess_creation_flags
from .resources import find_executable

TEXT = {"type": "string", "maxLength": 8192}
KEY = dict(TEXT, minLength=1)
BOOL = {"type": "boolean"}


def schema(fields, required=()):
    return dict(
        type="object",
        properties=fields,
        required=list(required),
        additionalProperties=False,
    )


@dataclass
class Tool:
    name: str
    description: str
    group: str
    schema: dict
    handler: Callable
    sensitive: bool
    background: bool
    version: Callable


def publication(config):
    name = config["name"]
    if len(config["params"]) > 32:
        raise ValueError("最多支持 32 个参数")
    if (
        not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,55}", name)
        or not config["description"].strip()
    ):
        raise ValueError("请填写英文工具名和功能描述")
    props = {}
    for param in config["params"]:
        key = param["key"]
        if not re.fullmatch("[A-Z][A-Z0-9_]{0,40}", key) or key in props:
            raise ValueError("参数名须为不重复的大写英文、数字或下划线，以字母开头")
        kind = param["kind"]
        if kind not in ("string", "integer", "boolean", "enum"):
            raise ValueError("参数类型无效")
        field = {"type": kind, "description": param.get("hint", "")}
        if kind in ("string", "enum"):
            field.update(TEXT)
        if kind == "enum":
            values = list(
                dict.fromkeys(
                    v.strip() for v in param["options"].split(",") if v.strip()
                )
            )
            if not values:
                raise ValueError("枚举至少需要一个选项")
            field["enum"] = values
        props[key] = field
    return "user_" + name, schema(props, props)


def execute(item, args):
    env = os.environ.copy()
    env.update({"DDTOOL_" + k: str(v) for k, v in args.items()})
    command = item["command"]
    with tempfile.TemporaryDirectory() as folder:
        if IS_MACOS:
            argv = ["/bin/zsh", "-c", command]
        elif item["shell"] == "powershell":
            argv = [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                command,
            ]
        else:
            script = Path(folder) / "tool.cmd"
            script.write_text("@echo off\n" + command, encoding="mbcs")
            argv = ["cmd.exe", "/d", "/c", str(script)]
        with tempfile.TemporaryFile() as out:
            proc = subprocess.run(
                argv,
                env=env,
                stdin=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                stdout=out,
                timeout=120,
                creationflags=subprocess_creation_flags(),
            )
            out.seek(0)
            data = out.read(65537)
            return dict(
                exitCode=proc.returncode,
                output=data[:65536].decode(errors="replace"),
                truncated=len(data) > 65536,
            )


def catalog(wb, state):
    tools = {}

    def add(
        name,
        desc,
        fields,
        handler,
        required=None,
        *,
        safe=False,
        worker=False,
        version=lambda a: "",
    ):
        tools[name] = Tool(
            name,
            desc,
            group,
            schema(fields, fields if required is None else required),
            handler,
            not safe,
            worker,
            version,
        )

    items = {i["key"]: i for i in wb.actionItems}

    def item(a):
        if a["key"] not in items:
            raise ValueError("未知指令")
        return items[a["key"]]

    group = "快捷指令"
    register_actions(add, wb, state, items, item)
    group = "自动化"
    register_automation(add, wb, state, items, item)
    group = "自定义"
    register_custom(add, state, items)
    group = "手机管理"
    register_mobile(add, wb)
    group = "UI 标注"
    register_annotations(add, wb.mirror_view.annotations)
    return tools


def register_actions(add, wb, state, items, item):
    def save(a):
        old = item(a) if "key" in a else {}
        if old.get("preset"):
            raise ValueError("预设操作不可编辑")
        draft = dict(
            group=old.get("menuPath", ""),
            keep=old.get("keepTerminal", False),
            startup=old.get("runOnStartup", False),
            shell=quick_actions.DEFAULT_SHELL,
            terminal="auto",
        )
        draft.update(
            {
                k: old[k]
                for k in (
                    "name",
                    "command",
                    "shell",
                    "terminal",
                    "events",
                    "schedule",
                    "hotkey",
                )
                if old
            }
        )
        draft.update(a)
        result = wb.saveDraft(draft)
        if "error" in result:
            raise ValueError(result["error"])
        return result

    def remove(a):
        if item(a)["preset"]:
            raise ValueError("预设操作不可删除")
        wb.deleteAction(a["key"])
        if any(i["key"] == a["key"] for i in wb.actionItems):
            raise ValueError("删除失败")
        return {"deleted": a["key"]}

    def run(a):
        if wb.busy:
            raise ValueError("工作台正忙")
        wb.runAction(item(a)["key"])
        return {"submitted": True}

    def edit_group(a):
        result = wb.editGroup(
            "" if a["key"] == "u:" else a["key"], a.get("name", ""), a["operation"]
        )
        if not result:
            raise ValueError("分组操作失败，请检查路径或是否为空")
        return result

    key = {"key": KEY}
    fields = dict(
        name=KEY,
        group=TEXT,
        command=KEY,
        keep=BOOL,
        shell={"enum": ["cmd", "powershell", "zsh"]},
    )
    add(
        "list_actions",
        "搜索快捷指令，不返回脚本",
        {"query": TEXT},
        lambda a: [
            {k: i[k] for k in ("key", "name", "group", "hotkey")}
            for i in items.values()
            if a.get("query", "").casefold() in i["location"].casefold()
        ],
        [],
        safe=True,
    )
    add("get_action", "读取指令及脚本", key, item, version=item)
    add("create_action", "创建指令", fields, save, ["name", "command"])
    add(
        "update_action",
        "修改自定义指令",
        dict(fields, **key),
        save,
        ["key"],
        version=item,
    )
    add("delete_action", "删除指令", key, remove, version=item)
    add("run_action", "通过工作台发起指令，不跟踪退出状态", key, run, version=item)
    add(
        "list_groups",
        "列出分组和 treeKey",
        {},
        lambda a: [r for r in wb.actionTree if r["groupRow"]],
        safe=True,
    )
    add(
        "manage_groups",
        "创建时 key 为父 treeKey（根用空串），其他传目标 treeKey",
        dict(key=TEXT, name=TEXT, operation={"enum": ["create", "rename", "remove"]}),
        edit_group,
        ["key", "operation"],
    )

    def hotkey(a):
        issue = wb.setActionHotkey(a["key"], a["hotkey"])
        if issue:
            raise ValueError(issue)
        return a

    add(
        "set_hotkey",
        "绑定快捷键，空字符串解除",
        dict(key, hotkey=TEXT),
        hotkey,
        version=item,
    )

    def publish(a):
        if item(a)["preset"]:
            raise ValueError("仅自定义指令可发布")
        return state.publish(a["key"], {k: v for k, v in a.items() if k != "key"})

    parameter = schema(
        dict(
            key=KEY,
            kind={"enum": ["enum", "string", "boolean", "integer"]},
            hint=TEXT,
            options=TEXT,
        ),
        ["key", "kind", "options"],
    )
    add(
        "publish_action",
        "发布为 user_工具名，参数名为大写，脚本从 DDTOOL_参数名 环境变量读取。options 为逗号分隔枚举或空串",
        dict(
            key,
            name=KEY,
            description=KEY,
            params=dict(type="array", items=parameter, maxItems=32),
        ),
        publish,
        version=item,
    )


def register_automation(add, wb, state, items, item):
    key = {"key": KEY}
    paused = state.data["paused"]

    def settings(i):
        return dict(
            startup=i["runOnStartup"], schedule=i["schedule"], events=i["events"]
        )

    def active(i):
        return any(settings(i).values())

    def automation(a, mode):
        i = item(a)
        k = a["key"]
        saved = paused.get(k, {}) if not active(i) else {}
        opts = saved or settings(i)
        if mode == "toggle":
            if a["enabled"] == active(i):
                return dict(enabled=active(i))
            mode = "resume" if a["enabled"] else "pause"
        if mode == "create" and (active(i) or saved):
            raise ValueError("已有自动化，请使用更新")
        if mode in ("delete", "pause"):
            new = dict(startup=False, schedule="", events=[])
        else:
            new = {f: a.get(f, v) for f, v in opts.items()}
            if not any(new.values()):
                raise ValueError("请指定触发条件")
        error = wb.setActionAutomation(
            k, new["startup"], new["schedule"], new["events"]
        )
        if error:
            raise ValueError(error)
        if mode == "pause":
            paused[k] = opts
        else:
            paused.pop(k, None)
        state.save()
        return dict(enabled=any(new.values()), **new)

    add(
        "list_automations",
        "查询自动化任务",
        {},
        lambda a: [
            dict(
                key=k,
                name=i["name"],
                enabled=active(i),
                **(settings(i) if active(i) else paused[k]),
            )
            for k, i in items.items()
            if active(i) or k in paused
        ],
        safe=True,
    )
    auto = dict(
        key,
        startup=BOOL,
        schedule=TEXT,
        events=dict(type="array", items={"enum": list(triggers.LABELS)}),
    )
    for mode, label in (
        ("create", "创建"),
        ("update", "更新"),
        ("toggle", "启停"),
        ("delete", "移除"),
    ):
        args = (
            dict(key, enabled=BOOL)
            if mode == "toggle"
            else key
            if mode == "delete"
            else auto
        )
        add(
            mode + "_automation",
            label + "已有指令的自动触发条件",
            args,
            lambda a, m=mode: automation(a, m),
            ["key", "enabled"] if mode == "toggle" else ["key"],
            version=lambda a: [item(a), paused.get(a["key"])],
        )
    add(
        "list_run_history",
        "最近启动记录与本次会话运行动态",
        {},
        lambda a: dict(recent=wb.recent, activity=wb.activity),
    )


def register_custom(add, state, items):
    for k, config in state.data["published"].items():
        if k in items and not items[k]["preset"]:
            name, spec = publication(config)
            add(
                name,
                config["description"],
                spec["properties"],
                lambda a, i=items[k]: execute(i, a),
                worker=True,
                version=lambda a, i=items[k], c=config: [i, c],
            )


def register_mobile(add, wb):
    view = wb.mirror_view
    device = dict(serial=KEY)
    package = dict(
        device, package=dict(KEY, pattern=r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*$")
    )

    def adb(*args):
        path = find_executable("adb")
        if not path:
            raise ValueError("未找到 ADB")
        return subprocess.run(
            [str(path), *args],
            capture_output=True,
            check=True,
            timeout=20,
            creationflags=subprocess_creation_flags(),
        ).stdout

    def devices(a):
        rows = mobile.devices(
            [line.split() for line in adb("devices", "-l").decode().splitlines()]
        )
        wb._devices.emit(rows)
        return rows

    def screen(a):
        data = adb("-s", a["serial"], "exec-out", "screencap", "-p")
        if not data.startswith(b"\x89PNG"):
            raise ValueError("截屏失败")
        return data

    def transfer(a, mode):
        local = Path(a["local"])
        if not local.is_absolute():
            raise ValueError("需要绝对路径")
        if mode == "pull":
            if local.exists() or local.is_symlink():
                raise ValueError("目标文件已存在")
            return mobile.command(a["serial"], mode, a["remote"], str(local))
        if not local.is_file() or (
            mode == "install" and local.suffix.lower() != ".apk"
        ):
            raise ValueError("文件无效")
        return mobile.command(
            a["serial"],
            mode,
            *(["-r", str(local)] if mode == "install" else [str(local), a["remote"]]),
        )

    def mirror(a, mode):
        serial = a["serial"]
        if mode == "start_mirror":
            idx = next(
                (i for i, d in enumerate(view.devices) if d["key"] == serial), -1
            )
            if idx < 0 or view.active or wb.busy or view.recording or wb.mirroring:
                raise ValueError("请刷新设备列表，并停止当前镜像")
            view.selectDevice(idx)
            if view.selected != idx:
                raise ValueError("无法选择设备")
            view.start()
            wb.navigate.emit("mirror")
        elif not view.android or view.device != serial:
            raise ValueError("当前镜像与设备不匹配")
        elif mode == "stop_mirror":
            view.stop()
        elif mode == "start_recording":
            path = Path(a["local"])
            if (
                not view.ready
                or view.recording
                or not path.is_absolute()
                or path.suffix != ".mp4"
                or path.exists()
                or path.is_symlink()
            ):
                raise ValueError("需已就绪的镜像及新的 MP4 绝对路径")
            view.record(QUrl.fromLocalFile(str(path)))
        elif view.recording:
            view.finishRecording()
        else:
            raise ValueError("没有录屏")
        return dict(submitted=True, serial=serial)

    add(
        "list_devices",
        "在线 Android 设备，key 为 serial",
        {},
        devices,
        safe=True,
        worker=True,
    )
    add(
        "get_device_info",
        "设备详情",
        device,
        lambda a: mobile.information(a["serial"]),
        worker=True,
    )
    add("screenshot", "实时 PNG 截图", device, screen, worker=True)
    add(
        "list_apps",
        "第三方应用",
        device,
        lambda a: mobile.packages(a["serial"]),
        worker=True,
    )
    for name, label, argv in [
        ("launch_app", "启动", ("shell", "monkey", "-p")),
        ("stop_app", "停止", ("shell", "am", "force-stop")),
        ("uninstall_app", "卸载", ("uninstall",)),
    ]:

        def app(a, cmd=argv):
            pkg = a["package"]
            if not re.fullmatch(r"[A-Za-z0-9_.]+", pkg):
                raise ValueError("包名无效")
            return mobile.command(
                a["serial"], *cmd, pkg, *(["1"] if cmd[-1] == "-p" else [])
            )

        add(name, label + "应用", package, app, worker=True)
    remote = dict(KEY, pattern="^/")
    add(
        "list_files",
        "浏览手机目录",
        dict(device, remote=remote),
        lambda a: mobile.entries(a["serial"], a["remote"]),
        worker=True,
    )
    for mode, name, label in [
        ("push", "push_file", "发送文件"),
        ("pull", "pull_file", "取回文件"),
        ("install", "install_apk", "安装 APK"),
    ]:
        fields = dict(device, local=KEY)
        if mode != "install":
            fields["remote"] = remote
        add(
            name,
            label + "，使用绝对路径",
            fields,
            lambda a, m=mode: transfer(a, m),
            worker=True,
        )
    for name, label in [
        ("start_mirror", "启动镜像"),
        ("stop_mirror", "停止镜像"),
        ("start_recording", "录屏至新 MP4"),
        ("stop_recording", "停止录屏"),
    ]:
        add(
            name,
            label,
            dict(device, local=KEY) if name == "start_recording" else device,
            lambda a, m=name: mirror(a, m),
        )


def register_annotations(add, store):
    key = dict(key=KEY)
    keys = dict(
        keys=dict(type="array", items=KEY, minItems=1, maxItems=100, uniqueItems=True)
    )
    status = {"enum": list(STATUSES)}
    folder = store.folder
    rows = {r["key"]: r for r in store.rows}

    def row(a):
        if a["key"] not in rows:
            raise ValueError("标注不存在")
        return rows[a["key"]]

    def listing(a):
        return [
            {
                k: r.get(k)
                for k in ("key", "number", "package", "activity", "status", "note")
            }
            for k, r in rows.items()
            if all(r.get(f) == a[f] for f in ("package", "status") if f in a)
            and a.get("since", 0)
            <= (int(k.split("-")[0]) // 1000000000 if k.split("-")[0].isdigit() else 0)
            <= a.get("until", 10**12)
        ][: a.get("limit", 100)]

    def change(a, delete=False):
        selected = [row({"key": k}) for k in a["keys"]]
        done = []
        for r in selected:
            if delete:
                store.remove(r["key"])
                if r in store.rows:
                    raise ValueError(store.message)
            else:
                store.edit(
                    r,
                    a.get("status", r["status"]),
                    a.get("note", r["note"]),
                    a.get("comment", ""),
                    "MCP",
                )
            done.append(r["key"])
        return done

    stamp = {"type": "integer"}
    add(
        "list_annotations",
        "筛选标注摘要，时间为 Unix 秒",
        dict(
            package=KEY,
            status=status,
            since=stamp,
            until=stamp,
            limit=dict(type="integer", minimum=1, maximum=500),
        ),
        listing,
        [],
    )
    add(
        "get_annotation",
        "标注详情与处理历史",
        key,
        lambda a: {k: v for k, v in row(a).items() if k != "xml"},
    )
    add("get_ui_tree", "完整控件树", key, lambda a: row(a).get("xml", ""))
    add(
        "get_annotation_image",
        "标注 PNG",
        key,
        lambda a: (folder / (row(a)["key"] + ".png")).read_bytes(),
        worker=True,
    )
    add(
        "update_annotation",
        "批量更新状态、意见或追加处理记录",
        dict(keys, status=status, note=KEY, comment=TEXT),
        change,
        ["keys"],
    )
    add("delete_annotation", "批量删除标注和截图", keys, lambda a: change(a, True))
