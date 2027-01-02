import asyncio
import base64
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

from PySide6.QtGui import QImage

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

    def test_annotation_filters_and_legacy_defaults(self):
        wb = Mock(actionItems=[])
        store = wb.mirror_view.annotations
        store.rows = [dict(key="legacy", package="demo", number=3)]
        tools = catalog(wb, Mock(data=dict(paused={}, published={})))
        listing = tools["list_annotations"].handler
        legacy = listing(dict(group="legacy", project="demo", platform="android"))
        self.assertEqual(len(legacy), 1)
        self.assertEqual(legacy[0]["group"], "legacy")
        self.assertEqual(legacy[0]["platform"], "android")
        self.assertEqual(legacy[0]["project"], "demo")
        self.assertNotIn("group", store.rows[0])
        store.rows.append(
            dict(
                key="new",
                package="",
                group="frame",
                number=4,
                project="登录",
                platform="ios",
            )
        )
        for query in [dict(group="frame"), dict(platform="ios"), dict(project="登录")]:
            self.assertEqual([r["key"] for r in listing(query)], ["new"])
        self.assertFalse(listing(dict(project="登录", platform="android")))
        self.assertEqual(
            tools["get_annotation"].handler(dict(key="legacy"))["project"], "demo"
        )

    def test_annotation_image_rejects_unsafe_group(self):
        wb = Mock(actionItems=[])
        store = wb.mirror_view.annotations
        store.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        store.rows = [dict(key="demo", package="app", image="not-used.png")]
        (store.folder / "demo.png").write_bytes(b"original")
        image = catalog(wb, Mock(data=dict(paused={}, published={})))[
            "get_annotation_image"
        ]
        self.assertEqual(image.handler(dict(key="demo")), b"original")
        for group in ("../other", "..\\other", "C:other", "sub/other", ".."):
            store.rows[0]["group"] = group
            with self.subTest(group=group), self.assertRaises(ValueError):
                image.handler(dict(key="demo"))
        store.rows[0]["group"] = "linked"
        link = store.folder / "linked.png"
        try:
            link.symlink_to(store.folder / "demo.png")
        except OSError:
            return  # Some Windows accounts cannot create symlinks.
        with self.assertRaises(ValueError):
            image.handler(dict(key="demo"))

    def test_annotation_worker_uses_detached_snapshot(self):
        wb = Mock(actionItems=[])
        store = wb.mirror_view.annotations
        store.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        store.rows = []
        tool = catalog(wb, Mock(data=dict(paused={}, published={})))[
            "get_annotation_image"
        ]
        image = QImage(480, 640, QImage.Format_RGB32)
        image.fill(0)
        self.assertTrue(image.save(str(store.folder / "frame.png")))
        rect = [0.1, 0.1, 0.2, 0.2]
        store.rows.append(
            dict(key="item", group="frame", package="app", nodes=[dict(rect=rect)])
        )
        job = tool.bind(dict(key="item", variant="crop"))
        rect[:] = [0, 0, 1, 1]
        store.rows.clear()
        crop = QImage.fromData(job(), "PNG")
        self.assertFalse(crop.isNull())
        self.assertLess(crop.width(), image.width())
        with self.assertRaises(ValueError):
            tool.handler(dict(key="item"))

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
                assert names == {"device", "annotation", "action", "automation"}

                async def call(tool, **args):
                    result = await session.call_tool(tool, args)
                    assert not result.isError, (tool, result.content)
                    return json.loads(result.content[0].text)

                help_info = await call("device", action="help", topic="app")
                assert "app.install" in help_info["actions"]
                assert "info" not in (await call("device", action="help"))["actions"]
                assert (
                    await session.call_tool(
                        "device", {"action": "info", "params": {"serial": "disabled"}}
                    )
                ).isError
                assert (await session.call_tool("list_actions", {})).isError
                assert isinstance(await call("action", action="list"), list)
                assert (
                    await session.call_tool(
                        "action", {"action": "list", "params": {"unknown": True}}
                    )
                ).isError
                assert (
                    await session.call_tool(
                        "annotation", {"action": "delete", "params": {"latest": True}}
                    )
                ).isError
                assert (
                    len(
                        await call(
                            "annotation", action="list", params={"project": "test"}
                        )
                    )
                    == 2
                )
                assert (
                    await call(
                        "annotation",
                        action="get",
                        params={"number": 3, "view": "detail"},
                    )
                )["key"] == "iphone"
                latest = await session.call_tool(
                    "annotation", {"action": "get", "params": {"latest": True}}
                )
                assert (
                    not latest.isError
                    and len(json.loads(latest.content[0].text)["candidates"]) == 2
                )
                latest = await session.call_tool(
                    "annotation",
                    {"action": "get", "params": {"latest": True, "project": "登录"}},
                )
                assert not latest.isError and latest.content[1].type == "image"
                assert await call(
                    "annotation",
                    action="update",
                    params={"numbers": [3], "status": "处理中"},
                ) == ["iphone"]
                bridge.enableTool("get_annotation_image", False)
                assert (
                    await session.call_tool(
                        "annotation",
                        {"action": "get", "params": {"number": 3, "view": "crop"}},
                    )
                ).isError
                assert (
                    await session.call_tool(
                        "annotation", {"action": "get", "params": {"number": 3}}
                    )
                ).isError
                bridge.enableTool("get_annotation_image", True)
                bridge.enableTool("phone_snapshot", False)
                bridge.enableModule("device.phone", False)
                actions = (await call("device", action="help"))["actions"]
                assert "app.list" in actions and not {"session","act","snapshot"}.intersection(actions)
                assert (await session.call_tool("device",{"action":"act","params":{"action":"home"}})).isError
                bridge.setLegacy(True)
                assert not {"phone_session","phone_act","phone_snapshot"}.intersection(t.name for t in (await session.list_tools()).tools)
                bridge.setLegacy(False)
                bridge.enableModule("device.phone", True)
                actions = (await call("device", action="help"))["actions"]
                assert "act" in actions and "snapshot" not in actions
                bridge.enableTool("phone_snapshot", True)
                bridge.enableModule("device", False)
                assert "device" not in {
                    t.name for t in (await session.list_tools()).tools
                }
                bridge.enableModule("device", True)
                assert "info" not in (await call("device", action="help"))["actions"]
                bridge.setLegacy(True)
                names = {t.name for t in (await session.list_tools()).tools}
                assert "list_devices" in names and len(names) >= 30
                assert isinstance(await call("list_actions"), list)
                assert "get_device_info" not in names
                rows = await call("list_annotations", package="test", since=1, until=2)
                keys = sorted(r["key"] for r in rows)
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

                assert "get_annotation_context" in names
                assert (
                    len(
                        await call(
                            "list_annotations",
                            group="frame",
                            project="test",
                            platform="android",
                        )
                    )
                    == 2
                )

                async def png(key, **args):
                    result = await session.call_tool(
                        "get_annotation_image", dict(key=key, **args)
                    )
                    assert not result.isError, result.content
                    (block,) = result.content
                    assert block.type == "image" and block.mimeType == "image/png"
                    return base64.b64decode(block.data)

                original = await png(keys[0])
                assert original == await png(keys[1], variant="original")
                cropped = QImage.fromData(await png(keys[1], variant="crop"), "PNG")
                assert 0 < cropped.width() < 480
                assert (
                    await session.call_tool(
                        "get_annotation_image", dict(key=keys[0], variant="bad")
                    )
                ).isError

                async def context(key=keys[1]):
                    result = await session.call_tool(
                        "get_annotation_context", dict(key=key)
                    )
                    assert not result.isError, result.content
                    assert sorted(c.type for c in result.content) == ["image", "text"]
                    blocks = {c.type: c for c in result.content}
                    text = blocks["text"].text
                    assert "<test/>" not in text and "history" not in text
                    image = base64.b64decode(blocks["image"].data)
                    assert not QImage.fromData(image, "PNG").isNull()
                    return json.loads(text), image

                summary, annotated = await context()
                assert annotated != original and annotated == await png(
                    keys[0], variant="annotated"
                )
                assert summary["group"] == "frame" and summary["platform"] == "android"
                a, b = summary["annotations"]
                assert [a["key"], b["key"]] == keys and [a["number"], b["number"]] == [
                    1,
                    2,
                ]
                assert a["note"] == "new" and b["status"] == "待验证"
                assert a["position"] == [0.2, 0.2] and a["region"] == "左上"
                assert (
                    a["control"] == "确定"
                    and a["class"] == "Button"
                    and a["resource-id"] == "app:id/ok"
                )
                assert a["rect"] == [0.1, 0.1, 0.3, 0.1] and b["rect"] == [
                    0.6,
                    0.5,
                    0.2,
                    0.3,
                ]
                await call("update_annotation", keys=[keys[0]], note="修正文字")
                updated, changed = await context()
                assert (
                    updated["annotations"][0]["note"] == "修正文字"
                    and changed != annotated
                )
                assert original == await png(keys[1])
                await call("delete_annotation", keys=[keys[0]])
                remaining, _ = await context()
                assert [r["key"] for r in remaining["annotations"]] == [keys[1]]
                ios, _ = await context("iphone")
                assert ios["project"] == "登录" and ios["platform"] == "ios"
                (member,) = ios["annotations"]
                assert (
                    member["key"] == "iphone"
                    and not member["control"]
                    and member["rect"] is None
                )
                await call("delete_annotation", keys=[keys[1], "iphone"])
                assert not await call("list_annotations")
                g = await call("manage_groups", key="", name="test", operation="create")
                assert g == "g:test", g
                await call("manage_groups", key=g, name="next", operation="rename")
                await call("manage_groups", key="g:next", operation="remove")
                if os.environ.get("DDTOOL_TEST_DEVICE"):
                    assert len(await call("list_devices")) >= 1
                assert (await session.call_tool("create_action", {})).isError
                await call("list_run_history")
                assert (
                    await session.call_tool("get_device_info", {"serial": "abc"})
                ).isError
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
                bridge.setLegacy(False)
                assert "user_sample" in {
                    t.name for t in (await session.list_tools()).tools
                }
                await call(
                    "action",
                    action="publish",
                    params=dict(
                        key=key,
                        name="sample",
                        description="test",
                        independent=False,
                        params=[dict(key="MODE", kind="enum", options="demo,other")],
                    ),
                )
                grouped = {t.name for t in (await session.list_tools()).tools}
                assert "custom" in grouped and "user_sample" not in grouped
                assert "sample" in (await call("custom", action="help"))["actions"]
                assert (
                    await session.call_tool("user_sample", {"MODE": "demo"})
                ).isError
                assert (
                    await session.call_tool(
                        "custom", {"action": "sample", "params": {"MODE": "bad"}}
                    )
                ).isError
                assert (await call("custom", action="sample", params={"MODE": "demo"}))[
                    "exitCode"
                ] == 0
                bridge.setLegacy(True)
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
        image = QImage(480, 640, QImage.Format_RGB32)
        image.fill(0xFFFFFF)
        assert image.save(str(store.folder / "frame.png"))
        for n in (1, 2):
            row = dict(
                key=str(n * 10**9) + "-demo",
                group="frame",
                x=0.2 if n == 1 else 0.7,
                y=0.2 if n == 1 else 0.6,
                level=1,
                nodes=[
                    dict(label="child"),
                    dict(
                        label="确定",
                        rect=[0.1, 0.1, 0.3, 0.1],
                        attributes={"class": "Button", "resource-id": "app:id/ok"},
                    ),
                ],
                number=n,
                status="未处理",
                package="test",
                note="old",
                activity="demo",
                warning="test",
                xml="<test/>",
            )
            if n == 2:
                row["rect"] = [0.6, 0.5, 0.2, 0.3]
            store._write(row)
            store.rows.insert(0, row)
        assert image.save(str(store.folder / "iphone.png"))
        ios = dict(
            key="iphone",
            number=3,
            package="",
            project="登录",
            platform="ios",
            note="移动",
            status="未处理",
            x=0.8,
            y=0.8,
            nodes=[],
            activity="",
            warning="无控件",
        )
        store._write(ios)
        store.rows.insert(0, ios)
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
