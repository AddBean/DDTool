import asyncio
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, Mock

from ddtool.mcp_clients import CLIENTS, configure, address
from ddtool.mcp_tools import catalog, publication


class McpTests(unittest.TestCase):
    def test_client_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            for client in CLIENTS:
                path = Path(folder) / client
                path.write_text(
                    '# keep\n[mcp_servers.phone-mcp]\nurl="test"\n'
                    if client == "Codex"
                    else '{"mcpServers":{"phone-mcp":{"url":"test"}}}'
                )
                with patch.dict(CLIENTS, {client: path}):
                    self.assertTrue(configure(client, "secret", True))
                    self.assertTrue(configure(client, "secret"))
                    with self.assertRaises(ValueError):
                        configure(client, "wrong", False)
                    self.assertFalse(configure(client, "secret", False))
                    self.assertIn("phone-mcp", path.read_text())
                    self.assertNotIn("secret", path.read_text())

    def test_parameter_validation(self):
        for name in ("", "1", "path-name", "x", "A B"):
            with self.assertRaises(ValueError):
                publication(
                    dict(
                        name="cmd",
                        description="test",
                        params=[dict(key=name, kind="string")],
                    )
                )

    def test_mobile(self):
        wb = Mock(actionItems=[])
        wb.mirror_view.annotations.rows = []
        state = Mock(data=dict(paused={}, published={}))
        tools = catalog(wb, state)
        with patch(
            "ddtool.mobile_manager.command"
        ) as command, tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "example.apk"
            file.touch()
            for name in [
                "install_apk",
                "uninstall_app",
                "launch_app",
                "stop_app",
                "pull_file",
                "push_file",
            ]:
                tools[name].handler(
                    dict(
                        serial="abc",
                        package="demo.app",
                        remote="/sdcard/file",
                        local=str(
                            file if name != "pull_file" else file.with_suffix(".out")
                        ),
                    )
                )
                self.assertEqual(command.call_args.args[0], "abc")
            with self.assertRaises(ValueError):
                tools["stop_app"].handler(dict(serial="abc", package="bad;command"))
        view = wb.mirror_view
        view.device = "abc"
        view.recording = False
        with tempfile.TemporaryDirectory() as folder:
            tools["start_recording"].handler(
                dict(serial="abc", local=str(Path(folder) / "capture.mp4"))
            )
            view.record.assert_called_once()
            view.recording = True
            tools["stop_recording"].handler(dict(serial="abc"))
            view.finishRecording.assert_called_once()
        with self.assertRaises(ValueError):
            tools["stop_mirror"].handler(dict(serial="other"))

    def test_session(self):
        # Isolate QApplication from the suite's QCoreApplication.
        subprocess.run(
            [sys.executable, __file__, "--session"],
            check=True,
            timeout=45,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        )


async def exercise(bridge):
    URL = address(bridge.data["port"])
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with httpx.AsyncClient(trust_env=False) as client:
        assert (await client.get(URL)).status_code == 401
        client.headers["Authorization"] = "Bearer " + bridge.data["tokens"]["Codex"]
        assert (
            await client.get(URL, headers={"Origin": "https://example.org"})
        ).status_code == 403
        async with streamable_http_client(URL, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                assert "list_devices" in names and len(names) >= 30

                async def call(tool, **args):
                    result = await session.call_tool(tool, args)
                    assert not result.isError, (tool, result.content)
                    return json.loads(result.content[0].text)

                assert isinstance(await call("list_actions"), list)
                assert "get_device_info" not in names
                rows = await call("list_annotations", package="test", since=1, until=2)
                keys = [r["key"] for r in rows]
                assert len(keys) == 2 and "xml" not in rows[0]
                await call(
                    "update_annotation",
                    keys=keys,
                    status="待验证",
                    comment="test",
                    note="new",
                )
                row = await call("get_annotation", key=keys[0])
                assert row["history"][0]["oldNote"] == "old"
                assert row["status"] == "待验证"
                assert (await call("get_ui_tree", key=keys[0])) == "<test/>"
                image = await session.call_tool(
                    "get_annotation_image", {"key": keys[0]}
                )
                assert image.content[0].type == "image"
                await call("delete_annotation", keys=keys)
                assert not await call("list_annotations")
                g = await call("manage_groups", key="", name="test", operation="create")
                assert g == "g:test", g
                await call("manage_groups", key=g, name="next", operation="rename")
                await call("manage_groups", key="g:next", operation="remove")
                if os.environ.get("DDTOOL_TEST_DEVICE"):
                    assert len(await call("list_devices")) >= 1
                assert (await session.call_tool("create_action", {})).isError
                await call("list_run_history")
                assert (await session.call_tool("get_device_info", {"serial": "abc"})).isError
                cmd = (
                    'echo "$DDTOOL_MODE"'
                    if sys.platform == "darwin"
                    else "echo %DDTOOL_MODE%"
                )
                key = (await call("create_action", name="test", command=cmd))["key"]
                await call(
                    "publish_action",
                    key=key,
                    name="sample",
                    description="test",
                    params=[dict(key="MODE", kind="enum", options="demo,other")],
                )
                assert "user_sample" in {
                    t.name for t in (await session.list_tools()).tools
                }
                assert (await session.call_tool("user_sample", {"MODE": "bad"})).isError
                if sys.platform in ("darwin", "win32"):
                    assert (await call("user_sample", MODE="demo"))["exitCode"] == 0
                assert not bridge.data["grants"]
                bridge.setConfirmSensitive(True)
                assert (await session.call_tool("list_run_history", {})).isError
                if sys.platform in ("darwin", "win32"):
                    for _ in range(2):
                        assert (await call("user_sample", MODE="demo"))[
                            "output"
                        ].strip() == "demo"
                    await call("update_action", key=key, command=cmd + " changed")
                    assert (
                        "changed" in (await call("user_sample", MODE="demo"))["output"]
                    )
                await call("set_hotkey", key=key, hotkey="Ctrl+Shift+J")
                assert (await call("get_action", key=key))["hotkey"]
                await call("set_hotkey", key=key, hotkey="")
                await call("create_automation", key=key, startup=True)
                await call(
                    "update_automation",
                    key=key,
                    schedule="0 1 1 1 *",
                    events=["adb_on"],
                )
                await call("toggle_automation", key=key, enabled=False)
                assert any(
                    not r["enabled"]
                    for r in await call("list_automations")
                    if r["key"] == key
                )
                await call("toggle_automation", key=key, enabled=True)
                await call("delete_automation", key=key)
                await call("delete_action", key=key)
                assert "user_sample" not in {
                    t.name for t in (await session.list_tools()).tools
                }


def session_test():
    from PySide6.QtWidgets import QApplication
    from ddtool.mcp_bridge import McpBridge
    from ddtool.workbench import Workbench

    app = QApplication([])
    with ExitStack() as stack:
        path = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for module in ("config", "workbench", "quick_actions", "annotations"):
            stack.enter_context(
                patch("ddtool." + module + ".get_config_dir", return_value=path)
            )
        wb = Workbench()
        store = wb.mirror_view.annotations
        store.folder.mkdir(exist_ok=True)
        for n in (1, 2):
            row = dict(
                key=str(n * 10**9) + "-demo",
                number=n,
                status="未处理",
                package="test",
                note="old",
                activity="demo",
                warning="test",
                xml="<test/>",
            )
            store._write(row)
            store.rows.append(row)
            (store.folder / (row["key"] + ".png")).write_bytes(b"image")
        bridge = McpBridge(wb)
        assert not bridge.state["confirmSensitive"]
        bridge.path.write_text('{"disabled":["get_device_info"]}', encoding="utf-8")
        bridge = McpBridge(wb)
        assert not bridge.state["confirmSensitive"]
        assert "get_device_info" in McpBridge(wb).data["disabled"]
        assert not bridge.state["enabled"]
        stack.callback(wb.close)
        stack.callback(bridge.shutdown)
        bridge.enable(True)
        prompts = []

        async def run():
            deadline = time.monotonic() + 12
            while bridge.status == "启动中" and time.monotonic() < deadline:
                app.processEvents()
                await asyncio.sleep(0.01)
            assert bridge.status == "运行中", bridge.status
            task = asyncio.create_task(exercise(bridge))
            while not task.done():
                app.processEvents()
                box = bridge.prompt
                if box:
                    assert bridge.state["confirmSensitive"], box.text()
                    prompts.append(box.text())
                    choice = "拒绝" if "list_run_history" in box.text() else "始终允许"
                    next(b for b in box.buttons() if b.text() == choice).click()
                await asyncio.sleep(0.005)
            await task

        asyncio.run(run())
        if sys.platform in ("darwin", "win32"):
            assert sum("user_sample" in text for text in prompts) == 2
        assert "DDTOOL_MODE" not in json.dumps(bridge.data["logs"])
        assert McpBridge(wb).state["enabled"]
        assert McpBridge(wb).state["confirmSensitive"]
        bridge.setConfirmSensitive(False)
        assert not McpBridge(wb).state["confirmSensitive"]
        bridge.enable(False)
        with patch.dict(CLIENTS, {c: path / c for c in CLIENTS}):
            old = bridge.data["tokens"]["Codex"]
            bridge.configureClient("Codex", True)
            assert configure("Codex", old, port=bridge.data["port"])
            bridge.configureClient("Codex", False)
            assert old != bridge.data["tokens"]["Codex"]
            assert not bridge.data["grants"]


if __name__ == "__main__":
    session_test()
