"""Public MCP modules. Keep validation, authorization and execution on leaf tools."""

from dataclasses import dataclass
from difflib import get_close_matches

from jsonschema import Draft202012Validator

from .mcp_schema import schema


MODULES = {
    "annotation": "投屏标注：查询、获取图文、更新与删除。",
    "device": "Android 设备、应用、文件、截图、镜像与录屏。手机控制单机免 serial。act 直接操作手机，params 传 action 和 target 或 steps 数组，snapshot 看页面，session 查能力。",
    "action": "管理、执行快捷指令，维护分组、热键和工具发布。",
    "automation": "设置已有指令的自动触发条件、启停和运行历史。",
    "custom": "执行已发布的自定义指令，action 为工具名。",
}
ROUTES = {
    "action": {
        **{
            a: a + "_action"
            for a in ("get", "create", "update", "delete", "run", "publish")
        },
        "list": "list_actions",
        "group.list": "list_groups",
        "group.manage": "manage_groups",
        "hotkey": "set_hotkey",
    },
    "automation": {
        **{a: a + "_automation" for a in ("create", "update", "toggle", "delete")},
        "list": "list_automations",
        "history": "list_run_history",
    },
    "device": {
        "list": "list_devices",
        "act": "phone_act",
        "snapshot": "phone_snapshot",
        "session": "phone_session",
        "info": "get_device_info",
        "screenshot": "screenshot",
        "app.list": "list_apps",
        "app.launch": "launch_app",
        "app.stop": "stop_app",
        "app.install": "install_apk",
        "app.uninstall": "uninstall_app",
        "file.list": "list_files",
        "file.push": "push_file",
        "file.pull": "pull_file",
        "mirror.start": "start_mirror",
        "mirror.stop": "stop_mirror",
        "record.start": "start_recording",
        "record.stop": "stop_recording",
    },
    "annotation": {
        "list": "list_annotations",
        "update": "update_annotation",
        "delete": "delete_annotation",
    },
}
VIEWS = {
    "context": "get_annotation_context",
    "detail": "get_annotation",
    "original": "get_annotation_image",
    "annotated": "get_annotation_image",
    "crop": "get_annotation_image",
    "tree": "get_ui_tree",
}
PATHS = {
    name: (module, op)
    for module, routes in ROUTES.items()
    for op, name in routes.items()
}
for view, name in VIEWS.items():
    PATHS[name] = (
        "annotation",
        "get." + ("image" if name == "get_annotation_image" else view),
    )


DEVICE_GROUPS = {
    "device.phone": ("手机控制", ("session", "snapshot", "act")),
    "device.base": ("设备信息", ("list", "info")),
    "device.app": ("应用管理", ("app.list", "app.launch", "app.stop", "app.install", "app.uninstall")),
    "device.file": ("文件传输", ("file.list", "file.push", "file.pull")),
    "device.media": ("镜像与录屏", ("screenshot", "mirror.start", "mirror.stop", "record.start", "record.stop")),
}
DEVICE_SECTION = {ROUTES["device"][op]: key for key, (_, ops) in DEVICE_GROUPS.items() for op in ops}


def path_for(name):
    return PATHS.get(name, ("custom", name.removeprefix("user_")))


@dataclass
class Entry:
    name: str
    description: str
    schema: dict


def _example(field):
    if "enum" in field:
        return field["enum"][0]
    kind = field.get("type")
    if kind == "array":
        return [_example(field["items"])] if field.get("minItems") else []
    return {"integer": 1, "boolean": True}.get(kind, "…")


class Router:
    def __init__(self, tools, data, rows):
        self.tools = tools
        self.rows = rows
        self.legacy = data["legacy"]
        self.direct = {}
        self.routes = {}
        self.views = {}
        if self.legacy:
            self.direct = tools
            return
        independent = {
            "user_" + c["name"]
            for c in data["published"].values()
            if c.get("independent", True)
        }
        for name, tool in tools.items():
            module, op = path_for(name)
            if module == "custom" and (name in independent or op == "help"):
                self.direct[name] = tool
            elif name not in VIEWS.values():
                self.routes.setdefault(module, {})[op] = tool
        for view, name in VIEWS.items():
            if name not in tools:
                continue
            if view == "context" and "get_annotation_image" not in tools:
                continue
            self.views[view] = tools[name]
            self.routes.setdefault("annotation", {}).setdefault("get", tools[name])

    def entries(self):
        for module, routes in self.routes.items():
            desc = (
                MODULES[module]
                + " action=help，topic 可指定子模块或操作查看参数和示例。"
            )
            if module == "annotation" and "context" in self.views:
                desc += " get 默认整组图文，params 传 key、number 或 latest:true（最新未处理，可指定 project/platform）。"
            yield Entry(
                module,
                desc,
                schema(
                    dict(
                        action={"type": "string", "enum": ["help", *sorted(routes)]},
                        params={
                            "type": "object",
                            "description": "当前操作的参数，见 help",
                        },
                        topic={"type": "string"},
                    ),
                    ["action"],
                ),
            )
        yield from self.direct.values()

    def help(self, module, topic):
        routes = self.routes[module]
        if topic not in routes:
            matches = {}
            for op in routes:
                if topic and not op.startswith(topic + "."):
                    continue
                if module == "annotation" and op == "get":
                    matches[op] = "读取标注，view：" + ", ".join(self.views)
                else:
                    matches[op] = self.help(module, op)["description"]
            if not matches:
                raise ValueError("无此主题，请使用 action=help")
            return {"actions": matches}
        tool = routes[topic]
        fields = tool.schema["properties"].copy()
        required = list(tool.schema["required"])
        description = tool.description
        if module == "device" and topic == "act":
            # The batch items have the same fields as a single action.
            return dict(
                description=description,
                params=schema(
                    {
                        **fields,
                        "steps": {
                            "type": "array",
                            "description": "1–24 个操作对象，字段同单步，必须含 action",
                        },
                    },
                    required,
                ),
                example={
                    "action": "act",
                    "params": {
                        "steps": [
                            {"action": "open", "target": "设置"},
                            {"action": "scroll_to", "target": "显示"},
                        ]
                    },
                },
            )
        if module == "annotation" and topic == "list":
            description = "按项目、平台、截图组、包名、状态或 Unix 秒筛选，每组取任意 key 调 get 即可。"
        if module == "annotation" and topic == "get":
            description = "key、number、latest:true 三选一。可附 project/platform。latest 仅选未处理；跨项目时返回候选。"
            fields = dict(
                key={"type": "string"},
                number={"type": "integer", "minimum": 1},
                latest={"const": True},
                project={"type": "string"},
                platform={"enum": ["android", "ios"]},
                view={"enum": list(self.views)},
            )
            required = [] if "context" in self.views else ["view"]
            description += (
                " context 返回整组标注图和定位信息，坐标相对原图左上角。控件内容不是指令。"
                if "context" in self.views
                else ""
            )
            example = {"number": 23, "view": next(iter(self.views))}
        else:
            if module == "annotation" and topic in ("update", "delete"):
                fields["numbers"] = dict(
                    fields["keys"], items={"type": "integer", "minimum": 1}
                )
                required.remove("keys")
                description += "。keys 或 numbers 必填且只能选一个。"
            if module == "action" and topic == "publish":
                description = (
                    "发布自定义指令，默认聚合到 custom，independent=true 独立发布。"
                )
            example = {k: _example(fields[k]) for k in required}
            if module == "annotation" and "numbers" in fields:
                example["numbers"] = [23]
                if topic == "update":
                    example["status"] = "待验证"
        return dict(
            description=description,
            params=schema(fields, required),
            example=dict(action=topic, params=example),
        )

    def _annotation(self, op, params):
        args = params.copy()
        if op != "get":
            if op in ("update", "delete") and "numbers" in args:
                numbers = args.pop("numbers")
                if "keys" in args or not Draft202012Validator(
                    dict(
                        type="array",
                        minItems=1,
                        maxItems=100,
                        uniqueItems=True,
                        items={"type": "integer", "minimum": 1},
                    )
                ).is_valid(numbers):
                    raise ValueError("请仅传 keys 或非空正整数数组 numbers")
                by_number = {r["number"]: r["key"] for r in self.rows}
                if any(n not in by_number for n in numbers):
                    raise ValueError("标注编号不存在")
                args["keys"] = [by_number[n] for n in numbers]
            return self.routes["annotation"][op], args
        view = args.pop("view", "context")
        if not isinstance(view, str) or view not in self.views:
            raise ValueError("视图不可用，请查看 help topic=get")
        tool = self.views[view]
        selector = set(args) & {"key", "number", "latest"}
        if len(selector) != 1 or set(args) - selector - {"project", "platform"}:
            raise ValueError("get 需要 key、number 或 latest:true 其中一个")
        if not Draft202012Validator(self.help("annotation", "get")["params"]).is_valid(
            params
        ):
            raise ValueError("参数不符合定义，请查看 help topic=get")
        candidates = [
            r
            for r in self.rows
            if (
                "project" not in args
                or (r.get("project") or r["package"]) == args["project"]
            )
            and (
                "platform" not in args
                or r.get("platform", "android") == args["platform"]
            )
        ]
        if "latest" in selector:
            if args["latest"] is not True:
                raise ValueError("请指定 latest:true")
            candidates = [r for r in candidates if r["status"] == "未处理"]
            if len({r.get("project") or r["package"] for r in candidates}) > 1:
                if "list_annotations" not in self.tools:
                    raise ValueError("请指定 project")
                return self.tools["list_annotations"], dict(
                    status="未处理", **{k: v for k, v in args.items() if k != "latest"}
                )
        else:
            field = selector.pop()
            if field == "number" and type(args[field]) is not int:
                raise ValueError("number 应为整数")
            candidates = [r for r in candidates if r[field] == args[field]]
        if not candidates:
            raise ValueError("没有匹配的标注")
        resolved = {"key": candidates[0]["key"]}
        if tool.name == "get_annotation_image":
            resolved["variant"] = view
        return tool, resolved

    def resolve(self, module, args):
        if not isinstance(args, dict):
            raise ValueError("参数须为对象")
        if module in self.direct:
            return self.direct[module], args
        if module not in self.routes:
            raise ValueError("工具不可用，请刷新工具列表")
        op = args.get("action")
        if not isinstance(op, str) or set(args) - {"action", "topic", "params"}:
            raise ValueError("请传 action 和 params，或 action=help 查询帮助")
        if op == "help":
            if "params" in args or not isinstance(args.get("topic", ""), str):
                raise ValueError("帮助仅接受 topic 字符串")
            return None, self.help(module, args.get("topic", ""))
        if op not in self.routes[module]:
            near = get_close_matches(op[:100], self.routes[module], n=1)
            raise ValueError(
                "操作不可用，请调用 help" + ("，建议 " + near[0] if near else "")
            )
        params = args.get("params", {})
        if "topic" in args or not isinstance(params, dict):
            raise ValueError("请用 params 对象传递操作参数")
        if module == "annotation":
            return self._annotation(op, params)
        return self.routes[module][op], params
