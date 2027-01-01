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
        result = self.send("tools/call", dict(name=name, arguments=args))
        if result.get("isError"):
            raise ValueError(result["content"][0]["text"])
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


def run(client, words, help_only=False):
    name, *args = words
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
    if isinstance(value, list):
        text = "\n".join(r if isinstance(r, str) else encode(r) for r in value) or "[]"
    else:
        text = value if isinstance(value, str) else encode(value)
    return (
        text
        if opts.full or len(text) <= 2000
        else text[:2000] + "…（已截断，使用 --full）"
    )


def main():
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf8")
        sys.stderr.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(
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
    opts = parser.parse_args()
    if not opts.words:
        parser.print_help()
        return 0
    client = None
    try:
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
                    result.append(run(client, command))
                except Exception as exc:
                    raise ValueError(
                        f"第 {index} 步失败，前面的操作已执行：{exc}"
                    ) from exc
        else:
            result = run(client, opts.words, opts.help)
        print(display(result, opts))
        return 0
    except (ValueError, OSError, KeyError, TypeError, http.client.HTTPException) as exc:
        print(f"ddtool: {exc}", file=sys.stderr)
        return 1
    finally:
        if client:
            with suppress(OSError, ValueError, http.client.HTTPException):
                client.send(None)


if __name__ == "__main__":
    raise SystemExit(main())
