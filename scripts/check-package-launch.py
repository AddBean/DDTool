from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from ddtool.shell_shortcuts import ShortcutConfig


async def check_mcp(port: int, token: str) -> None:
    url = f"http://127.0.0.1:{port}/mcp"
    async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
        for attempt in range(100):
            try:
                response = await client.get(url)
                break
            except httpx.ConnectError:
                if attempt == 99:
                    raise
                await asyncio.sleep(0.2)
        if response.status_code != 401:
            raise RuntimeError("Packaged MCP did not require authentication.")
        client.headers["Authorization"] = "Bearer " + token
        async with streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {tool.name for tool in (await session.list_tools()).tools}
                required = {"action", "device", "automation", "annotation"}
                if names != required:
                    raise RuntimeError(f"Unexpected packaged MCP tools: {names}")
                for name in names:
                    help_result = await session.call_tool(name, {"action": "help"})
                    if help_result.isError or "list" not in json.loads(help_result.content[0].text)["actions"]:
                        raise RuntimeError(f"Packaged {name} help failed.")
                result = await session.call_tool("action", {"action":"list"})
                if result.isError or not isinstance(json.loads(result.content[0].text), list):
                    raise RuntimeError("Packaged action.list failed.")


def check_launch(executable: Path) -> None:
    with tempfile.TemporaryDirectory() as directory:
        profile = Path(directory)
        folder = profile / "含 空格的文件夹"
        folder.mkdir()
        windows = sys.platform == "win32"
        base = profile if windows else profile / "Library" / "Application Support"
        config = base / "DDTool"
        ShortcutConfig(True, mode="devices").save(config / "shell-shortcuts.json")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        token = secrets.token_urlsafe(32)
        (config / "ddtool-mcp.json").write_text(json.dumps({
            "enabled": True, "port": port, "tokens": {"Codex": token},
        }), encoding="utf-8")
        env = {**os.environ, "HOME": directory, "APPDATA": directory,
               "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"}
        options = ["--shell-shortcut", "directory" if windows else "finder", str(folder)]
        log = profile / "launch.log"
        try:
            with log.open("wb") as stream, subprocess.Popen(
                [str(executable), *options], env=env, stdout=stream, stderr=subprocess.STDOUT,
            ) as primary:
                try:
                    deadline = time.monotonic() + 15
                    lock = config / "workbench.lock"
                    while not lock.is_file() and primary.poll() is None and time.monotonic() < deadline:
                        time.sleep(0.05)
                    if not lock.is_file():
                        raise RuntimeError(f"Cold start did not hold its lock (exit: {primary.poll()}).")
                    asyncio.run(asyncio.wait_for(check_mcp(port, token), timeout=45))
                    subprocess.run([str(executable), *options], env=env, timeout=15, check=True,
                                   stdout=stream, stderr=subprocess.STDOUT)
                    if primary.poll() is not None:
                        raise RuntimeError("Primary instance exited during shortcut forwarding.")
                finally:
                    if primary.poll() is None:
                        primary.kill()
        except Exception:
            print(log.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
            raise
        output = log.read_text(encoding="utf-8", errors="replace")
        if "Traceback (most recent call last)" in output:
            raise RuntimeError(output)
    print("Packaged MCP, cold launch and second shortcut activation passed.")


if __name__ == "__main__":
    check_launch(Path(sys.argv[1]).resolve(strict=True))
