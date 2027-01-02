import json
from unittest.mock import Mock
import pytest
from jsonschema import Draft202012Validator

from ddtool import cli
from ddtool.phone_control import Session, validate
from ddtool.phone_driver import Driver
from ddtool.phone_page import Page
from ddtool.phone_tools import register


def xml(*labels, package="demo"):
    return (
        "<hierarchy>"
        + "".join(
            f'<node package="{package}" clickable="true" class="Button" text="{label}" bounds="[0,{i*20}][100,{i*20+20}]"/>'
            for i, label in enumerate(labels)
        )
        + "</hierarchy>"
    )


def task(*labels):
    d = Mock(serial="one", ui=None)
    d.dump.return_value = xml(*labels)
    d.size.return_value = (100, 200)
    return Session(d, lambda *a: None)


def run(s, *steps, **kwargs):
    return s.run(kwargs, list(steps), "test", ("balanced",))


def test_reference_and_diff():
    s = task("设置", "退出")
    r = run(s)
    ref = r["elements"][0].split()[0]
    assert run(s, **{"return": "diff"})["diff"] == []
    s.d.dump.return_value = xml("删除", "退出")
    delta = run(s, **{"return": "diff"})["diff"]
    assert len(delta) == 2 and delta[0] == "- " + ref
    assert "失效" in run(s, dict(action="click", target=ref))["error"]
    s.d.shell.assert_not_called()


def test_stop_ambiguity_and_partial():
    s = task("消息", "消息", "设置项")
    fail = run(s, dict(action="click", target="消息"), dict(action="back"))
    assert fail["stoppedAt"] == 1 and len(fail["candidates"]) == 2
    assert "部分" in run(s, dict(action="click", target="设置"))["error"]
    s.d.shell.assert_not_called()


def test_snapshot_redaction_and_pagination():
    page = Page(iter(["@1", "@2"]).__next__)
    page.update(
        xml("123456", "验证码是 888888").replace(
            'text="123456"', 'password="true" text="123456"'
        )
    )
    assert page.output("compact", limit=1)["nextOffset"] == 1
    full = str(page.output("full"))
    assert "123456" not in full and "888888" not in full


def test_batch_stops_on_missing_target(monkeypatch):
    monkeypatch.setattr("ddtool.phone_control.time.sleep", lambda _: None)
    s = task("设置")
    r = run(
        s,
        dict(action="click", target="设置"),
        dict(action="find", target="未知"),
        dict(action="home"),
    )
    assert r["completed"] == 1 and r["stoppedAt"] == 2
    s.d.shell.assert_called_once_with("input", "tap", 50, 10)


@pytest.mark.parametrize(
    "step",
    [
        {"action": "fill", "target": "搜索"},
        {"action": "key"},
        {"action": "tap", "x": 10},
        {"action": "click"},
    ],
)
def test_validate_all_steps(step):
    with pytest.raises(ValueError):
        validate([{"action": "home"}, step])


def test_seeded_test_mode(monkeypatch):
    monkeypatch.setattr("ddtool.phone_control.time.sleep", lambda _: None)
    s = task("设置")
    for _ in range(2):
        run(s, dict(action="click", target="设置"), profile="testing", seed=17)
    first, second = s.d.shell.call_args_list
    assert first == second and first.args[:2] == ("input", "swipe")


def test_gate_and_risk():
    for label in ["安全验证", "发送"]:
        s = task(label)
        assert run(s, dict(action="click", target=label), dict(action="home"))[
            "exitCode"
        ]
        s.d.shell.assert_not_called()


def test_schema_and_cli():
    tools = {}
    register(
        lambda name, desc, fields, *a, **kw: tools.update({name: fields}), None, None
    )
    client = Mock()
    client.tools.return_value = {"device": {}}
    cli.run(
        client, ["device", "run", json.dumps([["open", "设置"], ["tap", "50%", "23"]])]
    )
    params = client.call.call_args.args[1]["params"]
    assert params["steps"][1] == dict(action="tap", x="50%", y=23)
    validator = Draft202012Validator(dict(type="object", properties=tools["phone_act"]))
    assert validator.is_valid(params)
    assert not validator.is_valid({"steps": [{"action": "shell"}]})
    client.tools.return_value = {"phone_act": {"inputSchema": {}}}
    cli.run(client, ["device", "back"])
    client.call.assert_called_with("phone_act", {"action": "back"})


def test_dump_fallback():
    d = Driver("test")
    d.ui = Mock()
    d.ui.dump_hierarchy.side_effect = RuntimeError()
    d.shell = Mock(return_value="info" + xml("首页") + "done")
    assert d.dump() == xml("首页")
    assert d.ui is None


def test_cancel_stops_after_current_step():
    s = task("按钮")
    s._gui = lambda op, data: s.cancel.set() if op == "progress" else None
    assert "停止" in run(s, dict(action="back"))["error"]
    s.d.shell.assert_not_called()


def test_overlay_invalidates_underlying_refs():
    s = task("搜索")
    ref = run(s)["elements"][0].split()[0]
    s.d.dump.return_value = xml("搜索").replace(
        "</hierarchy>",
        '<node class="EditText" focused="true" bounds="[0,0][100,21]"/></hierarchy>',
    )
    assert "失效" in run(s, dict(action="click", target=ref))["error"]
    assert (
        run(s, dict(action="wait_gone", target=ref), stats=True)["stats"]["treeReads"]
        == 1
    )
    s.d.shell.assert_not_called()


def test_cli_focused_fill_default_scroll():
    assert cli.phone_step(["fill", "示例"]) == {"action": "fill", "text": "示例"}
    assert cli.phone_step(["scroll"]) == {"action": "scroll", "direction": "down"}
    validate([cli.phone_step(["fill", "示例"])])


def editor(text=""):
    return f'<hierarchy><node package="demo" focused="true" resource-id="demo:id/input" class="EditText" text="{text}" hint="搜索" bounds="[0,1][30,20]"/></hierarchy>'


def test_empty_id_and_strict_clear():
    s = task()
    s.d.dump.return_value = editor().replace('hint="搜索"', "")
    assert "id=input" in run(s)["elements"][0]
    s.d.dump.return_value = editor("旧值")
    assert run(s, dict(action="clear"))["status"] == "failed"
    s.d.dump.side_effect = [editor("旧值"), editor()]
    assert run(s, dict(action="clear"))["status"] == "verified"


def test_reverse_at_edge_and_verify_match():
    s = task("末行")
    calls = []

    def scroll(direction, **kw):
        calls.append(direction)
        if direction == "up":
            s.page.update(xml("目标"))

    s.scroll = scroll
    assert run(s, dict(action="scroll_to", target="目标"))["status"] == "verified"
    assert calls == ["down", "up"]


def test_checkpoint_survives_home():
    s = task()
    s.d.dump.side_effect = [xml("亮度"), xml("桌面", package="launcher")]
    s.d.launcher.return_value = "launcher"
    r = run(s, dict(action="assert", target="亮度"), dict(action="home"))
    assert "亮度" in str(r["checkpoints"][0])
    assert r["status"] == "verified" and r["app"] == "launcher"


def test_checkpoint_failure_and_unchanged():
    s = task("入口")
    assert run(s, dict(action="click", target="入口"))["status"] == "unchanged"
    r = run(
        s,
        dict(action="click", target="入口", checkpoint="不存在", timeout=0),
        dict(action="home"),
    )
    assert r["stoppedAt"] == 1 and r["hint"]
    assert s.d.shell.call_count == 2


def test_duplicate_disambiguation():
    s = task("打开", "打开")
    r = run(s, dict(action="click", target="打开"))
    assert r["status"] == "ambiguous" and "@" in r["hint"]


def test_input_cannot_verify_its_own_search_result():
    s = task()
    s.d.dump.side_effect = [editor(), editor("关键词")]
    step = dict(action="fill", text="关键词", checkpoint="关键词", timeout=0)
    assert run(s, step)["status"] == "failed"
    s.d.dump.side_effect = [
        editor(),
        editor("关键词").replace(
            "</hierarchy>", '<node text="关键词" bounds="[0,40][50,80]"/></hierarchy>'
        ),
    ]
    assert run(s, step)["status"] == "verified"


def test_no_false_home():
    s = task("页面")
    s.d.launcher.return_value = "other"
    assert run(s, dict(action="home"))["status"] == "failed"


def test_android_resolver_requires_choice():
    s = task()
    s.d.package.return_value = "demo.app"
    s.d.dump.return_value = xml("示例", "双开示例", package="android").replace(
        'class="Button"', 'resource-id="icon"'
    )
    r = run(s, dict(action="open", target="示例"), dict(action="home"))
    assert r["status"] == "ambiguous" and len(r["candidates"]) == 2
    assert r["stoppedAt"] == 1 and s.d.shell.call_count == 1


def test_device_sections_cover_routes():
    from ddtool.mcp_routes import DEVICE_SECTION, ROUTES

    assert set(DEVICE_SECTION) == set(ROUTES["device"].values())


def test_cli_keeps_valid_json_and_offset():
    from types import SimpleNamespace

    opts = SimpleNamespace(fields=None, json=False, full=False)
    data = dict(completed=3, status="verified", offset=12, elements=["x" * 150] * 32)
    page = json.loads(cli.display(data, opts))
    assert page["status"] == "verified"
    assert 0 < len(page["elements"]) < 32 and len(data["elements"]) == 32
    assert page["nextOffset"] == 12 + len(page["elements"])


def test_bare_act_only_shows_help():
    client = Mock()
    client.tools.return_value = {"device": {}}
    cli.run(client, ["device", "act"])
    client.call.assert_called_once_with("device", dict(action="help", topic="act"))


def test_scroll_waits_for_coordinates_and_stops_if_unstable():
    s = task("应用设置")
    s.d.ui = True
    s.mode = "balanced"
    s.cancel.wait = Mock(return_value=False)
    frames = [
        xml("应用设置").replace("[0,0][100,20]", f"[0,{i}][100,{i+20}]")
        for i in range(11)
    ]
    s.d.dump.side_effect = [*frames[:6], frames[5]]
    s.settle(scrolling=True)
    assert s.d.dump.call_count == 7
    s.d.dump.side_effect = frames
    with pytest.raises(ValueError, match="仍在变化"):
        s.settle(scrolling=True)


def test_write_ack_lost_but_content_visible():
    s = task()
    s.d.dump.side_effect = [
        editor(),
        editor("中文").replace('focused="true"', 'focused="false"'),
    ]
    s.d.set_text.side_effect = ValueError("未确认")
    result = run(s, dict(action="fill", text="中文"))
    assert result["status"] == "verified" and not result["safeToRetry"]
    s.d.set_text.assert_called_once()


def test_media_serial(monkeypatch):
    from ddtool import mcp_tools

    tools = {}

    def add(name, label, fields, handler, **opts):
        tools[name] = (handler, opts.get("required", fields))

    mcp_tools.register_mobile(add, Mock())
    capture = Mock()
    monkeypatch.setattr(mcp_tools, "capture_phone_png", capture)
    monkeypatch.setattr(mcp_tools, "find_executable", lambda _: "adb")
    command = Mock()
    monkeypatch.setattr(mcp_tools.subprocess, "run", command)
    command.return_value.stdout = b"one device\n"
    screen, required = tools["screenshot"]
    assert not required and tools["launch_app"][1] == ["package"]
    screen({})
    capture.assert_called_once_with("one")
    command.return_value.stdout = b"one device\ntwo device\n"
    with pytest.raises(ValueError):
        screen({})
    capture.assert_called_once()


@pytest.mark.parametrize(
    "actions,index", [(["click"], 1), (["open", "fill"], 2), (["find", "click"], 1)]
)
def test_audit_keeps_failed_device_result(actions, index):
    import asyncio
    from types import SimpleNamespace
    from ddtool.mcp_bridge import McpBridge

    steps = [dict(action=a) for a in actions]
    params = steps[0] if len(steps) == 1 else dict(steps=steps)
    failure = dict(
        stoppedAt=index,
        status="failed",
        exitCode=1,
        candidates=[dict(ref="@1")],
        safeToRetry=False,
    )
    tool = SimpleNamespace(name="phone_act", schema=dict(properties={}))
    bridge = Mock()
    bridge._router.return_value.resolve.return_value = tool, params
    bridge.approve.return_value = (None, failure)

    async def gui(fn):
        return fn(None)

    bridge.gui = gui
    result = asyncio.run(
        McpBridge.dispatch(bridge, "test", "device", dict(action="act", params=params))
    )
    assert result is failure
    assert actions[index - 1] in bridge.audited.emit.call_args.args[0]["result"]


@pytest.mark.parametrize("extra", [[], ["--json"]])
@pytest.mark.parametrize(
    "args",
    [
        ["fill", "中文", "--editor", "chat", "--title", "标题"],
        ["fill", "中文"],
        ["click", "可按住 转文字"],
        ["click", "搜索"],
        ["find", "搜索"],
        ["fill", "中文", "--editor", "search"],
        ["click", "中文", "--scope", "分区"],
        ["click", "中文"],
        ["click", "不存在的目标XYZ"],
    ],
)
def test_cli_structured_transport_errors(monkeypatch, capsys, args, extra):
    client = Mock()
    client.tools.return_value = {"device": {}}
    client.call.side_effect = ValueError("list index out of range")
    monkeypatch.setattr(cli, "connect", lambda: client)
    monkeypatch.setattr(cli.sys, "argv", ["ddtool", "device", *args, *extra])
    assert cli.main() == 1
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["status"] == "failed" and data["pageUnavailable"]
    assert data["safeToRetry"] == (args[0] == "find")
    assert not captured.err and "index out of range" not in captured.out


def test_icon_full_bounds_and_role():
    s = task("")
    icon = run(s, **{"return": "full"})["elements"][0]
    assert icon["clickable"] and icon["role"] == "Button" and icon["center"] == [50, 10]


def test_invalid_tap_is_not_dispatched(monkeypatch, capsys):
    client = cli.Client(dict(port=1234, cliToken="unused"))
    monkeypatch.setattr(cli, "connect", lambda: client)
    monkeypatch.setattr(client, "send", Mock())
    monkeypatch.setattr(cli.sys, "argv", ["ddtool", "device", "tap"])
    assert cli.main() == 1
    error = json.loads(capsys.readouterr().out)
    assert error["safeToRetry"] and error["sideEffects"] == "none"
    client.send.assert_called_once_with(None)
