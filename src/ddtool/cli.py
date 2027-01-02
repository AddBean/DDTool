"""Small synchronous client for DDTool's loopback JSON MCP transport."""

import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from contextlib import closing, suppress

from ddtool.config import get_config_dir


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class Client:
    def __init__(self, config):
        self.port = int(config["port"])
        self.headers = {
            "Authorization": "Bearer " + config["cliToken"],
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self.dispatched = False
        self.seq = 0
        self.catalog = None

    def send(self, method, params=None, notify=False):
        message = dict(jsonrpc="2.0", method=method, params=params or {})
        if not notify:
            self.seq += 1
            message["id"] = self.seq
        with closing(
            http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        ) as conn:
            conn.request(
                "POST" if method else "DELETE",
                "/mcp",
                encode(message).encode() if method else None,
                self.headers,
            )
            response = conn.getresponse()
            body = response.read()
            if response.status >= 300:
                raise ValueError(f"MCP HTTP {response.status}，请检查豆荚服务")
            if method == "initialize":
                self.headers["Mcp-Session-Id"] = response.getheader("mcp-session-id")
            if not method or notify:
                return
            data = json.loads(body)
            if "error" in data:
                raise ValueError(data["error"]["message"])
            return data["result"]

    def start(self):
        result = self.send(
            "initialize",
            dict(
                protocolVersion="2025-06-18",
                capabilities={},
                clientInfo=dict(name="ddtool-cli", version="1"),
            ),
        )
        self.headers["MCP-Protocol-Version"] = result["protocolVersion"]
        self.send("notifications/initialized", notify=True)

    def tools(self):
        if self.catalog is None:
            self.catalog = {t["name"]: t for t in self.send("tools/list")["tools"]}
        return self.catalog

    def call(self, name, args):
        if not isinstance(args, dict):
            raise ValueError("参数必须是 JSON 对象")
        self.dispatched = True
        result = self.send("tools/call", dict(name=name, arguments=args))
        if result.get("isError"):
            raise ValueError(
                next(
                    (p["text"] for p in result.get("content", []) if p.get("text")),
                    "设备服务未返回错误详情",
                )
            )
        output = []
        for part in result["content"]:
            if part["type"] == "image":
                with tempfile.NamedTemporaryFile(
                    prefix="ddtool-", suffix=".png", delete=False
                ) as f:
                    f.write(base64.b64decode(part["data"]))
                    output.append(f.name)
            else:
                output.append(json.loads(part["text"]))
        return output[0] if len(output) == 1 else output


def connect():
    path = get_config_dir() / "ddtool-mcp.json"
    if not path.exists():
        raise ValueError("请先启动豆荚并开启 MCP")
    config = json.loads(path.read_text(encoding="utf8"))
    if not config.get("enabled") or not config.get("cliToken"):
        raise ValueError("请在豆荚中开启 MCP 和 CLI")
    client = Client(config)
    try:
        client.start()
    except ConnectionRefusedError:
        if not getattr(sys, "frozen", False):
            raise
        exe = Path(sys.executable)
        if sys.platform == "win32":
            exe = exe.parents[2] / "DDTool.exe"
        subprocess.Popen(
            [str(exe), "--background"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
        )
        for _ in range(50):
            time.sleep(0.2)
            try:
                client.start()
                break
            except ConnectionRefusedError:
                continue
        else:
            raise ValueError("豆荚服务未就绪，请检查工作台")
    return client


def module(tool):
    props = tool["inputSchema"].get("properties", {})
    return (
        "topic" in props
        and "params" in props
        and "help" in props.get("action", {}).get("enum", [])
    )


PHONE_OPS = "open close click tap long_press double_click fill type clear swipe scroll scroll_to back home recent key find wait wait_gone assert".split()
SESSION_OPS = "connect disconnect status capabilities".split()


def phone_step(words):
    if not isinstance(words, list) or not words or not isinstance(words[0], str):
        raise ValueError("操作应为非空数组")
    op, *values = words
    fields = {
        "tap": ["x", "y"],
        "fill": ["target", "text"],
        "type": ["text"],
        "key": ["code"],
        "scroll": ["direction"],
        "swipe": ["direction"],
        "home": [],
        "back": [],
        "recent": [],
    }.get(op, ["target"])
    if op == "fill" and len(values) == 1:
        fields = ["text"]
    if op == "scroll" and not values:
        values = ["down"]
    if op == "clear" and not values:
        fields = []
    if op not in PHONE_OPS or len(values) != len(fields):
        if op == "fill":
            raise ValueError(
                "例如 ddtool device fill @编号 内容，唯一输入框可直接 fill 内容"
            )
        raise ValueError(f"用法：ddtool device {op} {' '.join(fields)}")
    step = dict(action=op, **dict(zip(fields, values)))
    for key in ("x", "y", "code"):
        if key in step and not str(step[key]).endswith("%"):
            step[key] = int(step[key])
    return step


def phone_command(client, args, help_only, options):
    op, *values = args
    if op == "act" and not values:
        help_only = True
    if op in ("act", "snapshot", "session"):
        route = op
        if len(values) > 1:
            raise ValueError("请传一个 JSON 对象")
        params = json.loads(values[0]) if values else {}
    elif op in SESSION_OPS:
        route = "session"
        if len(values) > 1:
            raise ValueError("只接受设备序列号")
        params = dict(action=op)
        if values:
            params["serial"] = values[0]
    elif op == "run" or op in PHONE_OPS:
        route = "act"
        if help_only:
            params = {}
        elif op == "run":
            if len(values) != 1:
                raise ValueError("run 需要步骤数组")
            rows = json.loads(values[0])
            if not isinstance(rows, list):
                raise ValueError("run 需要步骤数组")
            params = dict(
                steps=[s if isinstance(s, dict) else phone_step(s) for s in rows]
            )
        else:
            params = phone_step(args)
    else:
        return None
    if not isinstance(params, dict):
        raise ValueError("参数应为 JSON 对象")
    if "device" not in client.tools():
        return run(
            client, ["phone_" + route, encode(dict(params, **options))], help_only
        )
    if help_only:
        return client.call("device", dict(action="help", topic=route))
    return client.call("device", dict(action=route, params=dict(params, **options)))


def run(client, words, help_only=False, options=None):
    name, *args = words
    if (
        name == "device"
        and args
        and args[0] in PHONE_OPS + SESSION_OPS + ["act", "snapshot", "run", "session"]
    ):
        return phone_command(client, args, help_only, options or {})
    if options and not (name == "device" and set(options) == {"serial"}):
        raise ValueError("手机参数仅适用于 act、snapshot、session 及其快捷命令")
    if name == "list" and not args:
        return list(client.tools())
    if name == "search" and len(args) == 1:
        keyword = args[0].casefold()
        matches = {}
        for key, tool in client.tools().items():
            entries = {key: tool["description"]}
            if module(tool):
                actions = client.call(key, {"action": "help"})["actions"]
                entries.update({key + " " + op: desc for op, desc in actions.items()})
            matches.update(
                {
                    k: v
                    for k, v in entries.items()
                    if keyword in (k + " " + v).casefold()
                }
            )
        return matches
    if name == "call" and len(args) in (1, 2) and not help_only:
        return client.call(args[0], json.loads(args[1]) if len(args) == 2 else {})
    tool = client.tools().get(name)
    if not tool:
        raise ValueError("未知命令，请用 ddtool list 或 ddtool search 关键词")
    if module(tool):
        if help_only or not args:
            return client.call(name, dict(action="help", topic=args[0] if args else ""))
        op, *args = args
    elif help_only:
        return tool
    else:
        op = None
    if len(args) > 1:
        raise ValueError("请用一个 JSON 对象传参")
    params = json.loads(args[0]) if args else {}
    if options:
        params.update(options)
    return client.call(name, dict(action=op, params=params) if op else params)


def display(value, opts):
    if opts.fields:
        keys = opts.fields.split(",")

        def select(row):
            return (
                {k: row[k] for k in keys if k in row} if isinstance(row, dict) else row
            )

        value = [select(r) for r in value] if isinstance(value, list) else select(value)
    if isinstance(value, list):
        value = value[opts.offset :][: opts.limit]
    if opts.json:
        return encode(value)
    if isinstance(value, dict) and "completed" in value:
        # Keep evidence intact. Never cut a JSON string or a control in half.
        if (
            not opts.full
            and getattr(opts, "output", None) != "full"
            and isinstance(value.get("elements"), list)
        ):
            rows = value["elements"]
            shown = list(rows)
            start = (
                value.get("nextOffset", len(rows)) - len(rows)
                if "nextOffset" in value
                else value.get("offset", 0)
            )
            while len(shown) > 1 and len(encode(dict(value, elements=shown))) > 1960:
                shown.pop()
            if len(shown) < len(rows):
                value = dict(value, elements=shown, nextOffset=start + len(shown))
        return encode(value)
    if isinstance(value, list):
        text = "\n".join(r if isinstance(r, str) else encode(r) for r in value) or "[]"
    else:
        text = value if isinstance(value, str) else encode(value)
    return (
        text
        if opts.full or len(text) <= 2000
        else text[:2000] + "…（已截断，使用 --full）"
    )


def device_error(exc, *, dispatched):
    message = str(exc) if isinstance(exc, ValueError) else ""
    if not message or "index out of range" in message or "Traceback" in message:
        message = "设备服务未返回有效结果"
    print(
        encode(
            dict(
                status="failed",
                error=message[:180],
                app=None,
                targetVisible=None,
                candidates=[],
                bounds=None,
                pageUnavailable=True,
                safeToRetry=not dispatched,
                sideEffects="possible" if dispatched else "none",
                hint="核对当前页面，勿重复提交"
                if dispatched
                else "请检查参数和设备连接",
            )
        )
    )
    return 1


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        if "device" in sys.argv[1:]:
            self.exit(device_error(ValueError(message), dispatched=False))
        super().error(message)


def main():
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf8")
        sys.stderr.reconfigure(encoding="utf8")
    parser = ArgumentParser(
        prog="ddtool",
        add_help=False,
        usage="ddtool list | search 关键词 | 模块 [操作] [JSON] | call 工具 [JSON] | batch JSON",
        description="例如 ddtool device list，ddtool device screenshot --help。batch 接受命令字符串数组的数组，出错即停止。",
    )
    parser.add_argument("words", nargs="*")
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--fields", help="顶层字段，以逗号分隔")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--serial")
    parser.add_argument("--instance", choices=["primary"])
    parser.add_argument("--editor", choices=["chat", "search"])
    parser.add_argument("--title")
    parser.add_argument("--scope")
    parser.add_argument("--draft")
    parser.add_argument("--source", choices=["auto", "ui", "ocr", "hybrid"])
    parser.add_argument("--region", choices=["full", "top", "bottom"])
    parser.add_argument("--stats", action="store_true", default=None)
    parser.add_argument(
        "--return",
        dest="output",
        choices=["auto", "compact", "full", "diff", "summary", "none", "image"],
    )
    parser.add_argument("--diff", action="store_true")
    parser.add_argument("--profile", choices=["balanced", "testing", "fast"])
    parser.add_argument("--seed", type=int)
    opts = parser.parse_args()
    if not opts.words:
        parser.print_help()
        return 0
    client = None
    try:
        if opts.words == ["device", "install-ocr"]:
            from ddtool.phone_ocr import install

            if opts.help:
                print("Windows 本机通过 py -3.11 安装可选 RapidOCR 运行环境")
            else:
                print(encode(install()))
            return 0
        client = connect()
        if opts.words[0] == "batch":
            if opts.help:
                parser.print_help()
                return 0
            if len(opts.words) != 2:
                parser.error("batch 需要一组命令")
            commands = json.loads(opts.words[1])
            if not isinstance(commands, list) or not all(
                isinstance(c, list) and c and all(isinstance(w, str) for w in c)
                for c in commands
            ):
                raise ValueError('batch 示例 [["device","list"]]')
            result = []
            for index, command in enumerate(commands, 1):
                try:
                    item = run(client, command)
                    if isinstance(item, dict) and item.get("stoppedAt"):
                        raise ValueError(item.get("error"))
                    result.append(item)
                except Exception as exc:
                    raise ValueError(
                        f"第 {index} 步失败，前面的操作已执行：{exc}"
                    ) from exc
        else:
            options = {
                k: getattr(opts, k)
                for k in (
                    "serial",
                    "profile",
                    "seed",
                    "source",
                    "region",
                    "stats",
                    "instance",
                    "editor",
                    "title",
                    "scope",
                    "draft",
                )
                if getattr(opts, k) is not None
            }
            if opts.output:
                options["return"] = opts.output
            if opts.diff:
                options["return"] = "diff"
            if opts.words[:2] == ["device", "snapshot"]:
                if opts.full:
                    options["return"] = "full"
                if opts.offset:
                    options["offset"] = opts.offset
                if opts.limit is not None:
                    options["limit"] = opts.limit
            result = run(client, opts.words, opts.help, options)
        print(display(result, opts))
        if (
            isinstance(result, dict)
            and result.get("exitCode")
            and "completed" in result
        ):
            return 1
        return 0
    except Exception as exc:
        if opts.words[0] == "device":
            read_only = opts.help or opts.words[1:2] in (
                ["assert"],
                ["find"],
                ["snapshot"],
                ["list"],
                ["screenshot"],
                ["capabilities"],
                ["status"],
            )
            return device_error(
                exc, dispatched=bool(client and client.dispatched) and not read_only
            )
        if not isinstance(
            exc, (ValueError, OSError, KeyError, TypeError, http.client.HTTPException)
        ):
            raise
        print(f"ddtool: {exc}", file=sys.stderr)
        return 1
    finally:
        if client:
            with suppress(Exception):
                client.send(None)


if __name__ == "__main__":
    raise SystemExit(main())
