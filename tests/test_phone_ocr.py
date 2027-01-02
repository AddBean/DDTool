import time
from unittest.mock import Mock
from types import SimpleNamespace
from threading import RLock
from PIL import Image
import pytest
from ddtool import phone_ocr
from ddtool.phone_control import Session
from ddtool.phone_hub import PhoneHub

TREE = (
    '<hierarchy><node text="设置" package="demo" bounds="[0,0][100,40]"/></hierarchy>'
)


@pytest.fixture
def phone(monkeypatch):
    d = Mock(serial="one", ui=None, lock=RLock())
    d.dump.return_value = "<hierarchy/>"
    d.foreground.return_value = "demo"
    d.size.return_value = (200, 400)
    d.frame_size.return_value = d.size.return_value
    im = Image.new("RGB", (100, 200), "white")
    s = Session(d, lambda op, data: im if op == "image" else None)
    s.cancel.wait = Mock(return_value=False)
    monkeypatch.setattr(phone_ocr, "backend", lambda: "Vision")
    detect = Mock(return_value=[("设置", 1, (2, 1, 40, 18))])
    monkeypatch.setattr(phone_ocr, "vision", detect)
    s.detect = detect
    s.frame = im
    return s


def run(s, *steps, **opts):
    return s.run(dict(stats=True, **opts), steps, "one", ("balanced",))


def test_demand_and_permission(phone):
    phone.d.dump.return_value = TREE
    assert run(phone)["source"] == "ui"
    phone.d.dump.return_value = "<hierarchy/>"
    assert run(phone, source="ui")["source"] == "ui"
    assert run(phone, _disabled=["screenshot"])["source"] == "ui"
    for source in ["ocr", "hybrid"]:
        assert "禁用" in run(phone, source=source, _disabled=["screenshot"])["error"]
    phone.detect.assert_not_called()


def test_auto_cache_reprobe_and_expire(phone):
    first = run(phone)
    assert first["source"] == "ocr"
    assert first["stats"]["ocrCalls"] == 1
    second = run(phone)
    assert second["stats"]["ocrCacheHits"] == 1
    assert second["stats"]["treeReads"] == 0
    phone.frame.putpixel((5, 5), (0, 0, 0))
    assert run(phone)["stats"]["ocrCalls"] == 1
    phone.empty_until = 0
    phone.d.dump.return_value = TREE
    assert run(phone)["source"] == "ui"
    phone.last = time.monotonic() - 65
    phone.ocr.last = phone.last
    PhoneHub.expire(SimpleNamespace(sessions={"one": phone}))
    assert not phone.ocr.cache and not phone.history
    assert phone.page.source == "ui" and phone.page.nodes
    assert run(phone, source="ocr")["source"] == "ocr"
    phone.ocr.last = time.monotonic() - 65
    PhoneHub.expire(SimpleNamespace(sessions={"one": phone}))
    assert not phone.ocr.cache and not phone.history and not phone.page.nodes


def test_hybrid_dedup_and_secret(phone):
    phone.d.dump.return_value = TREE
    phone.detect.return_value = [
        ("设置", 1, (2, 1, 40, 18)),
        ("新文字", 0.9, (1, 40, 50, 60)),
        ("验证码 123456", 1, (1, 61, 50, 70)),
    ]
    result = run(phone, source="hybrid", **{"return": "full"})
    assert len(result["elements"]) == 3
    assert result["elements"][1]["confidence"] == 0.9
    assert "123456" not in str(result)
    phone.d.dump.return_value = TREE.replace(
        'text="设置"', 'password="true" text="秘密"'
    )
    assert "秘密" not in str(run(phone, source="hybrid"))
    assert phone.detect.call_count == 1


def test_region_and_scale(phone):
    phone.detect.return_value = [("发送", 1, (10, 5, 40, 15))]
    r = run(phone, source="ocr", target="发送", **{"return": "full"})
    assert r["elements"][0]["bounds"] == (20, 10, 80, 30)
    assert phone.detect.call_args.args[2] == 200
    r = run(phone, source="ocr", target="发送", region="bottom", **{"return": "full"})
    assert r["elements"][0]["bounds"] == (20, 276, 80, 296)
    assert phone.detect.call_args.args[2] == 67
    ref = r["elements"][0]["ref"]
    run(phone, dict(action="click", target=ref), source="ocr", region="bottom")
    phone.d.shell.assert_called_once_with("input", "tap", 50, 286)


def test_no_stale_or_low_confidence_tap(phone, monkeypatch):
    from io import BytesIO

    buf = BytesIO()
    phone.frame.save(buf, "PNG")
    monkeypatch.setattr(
        "ddtool.phone_control.capture_phone_png", lambda serial: buf.getvalue()
    )
    ref = run(phone, source="ocr")["elements"][0].split()[0]
    phone.frame.putpixel((1, 2), (0, 0, 0))
    phone.detect.return_value = [("返回", 0.5, (1, 2, 12, 15))]
    assert "失效" in run(phone, dict(action="click", target=ref), source="ocr")["error"]
    assert (
        "置信度"
        in run(phone, dict(action="click", target="返回"), source="ocr")["error"]
    )
    phone.d.foreground.side_effect = ["demo", "other"]
    assert (
        "已切换"
        in run(phone, dict(action="click", target="返回"), source="ocr")["error"]
    )
    phone.d.shell.assert_not_called()


def test_ocr_ambiguous_and_batch_guard(phone):
    phone.detect.return_value = [
        ("发送", 1, (1, 2, 20, 12)),
        ("发送", 1, (1, 50, 20, 60)),
    ]
    assert run(phone, dict(action="click", target="发送"))["status"] == "ambiguous"
    phone.detect.return_value = phone.detect.return_value[:1]
    phone.frame.putpixel((1, 2), (0, 0, 0))
    r = run(phone, dict(action="click", target="发送"), dict(action="home"))
    assert "敏感" in r["error"] and r["stoppedAt"] == 1
    phone.d.shell.assert_not_called()


def test_low_confidence_needs_native_confirmation(phone, monkeypatch):
    from io import BytesIO

    buf = BytesIO()
    Image.new("RGB", (200, 400), "white").save(buf, "PNG")
    monkeypatch.setattr(
        "ddtool.phone_control.capture_phone_png", lambda serial: buf.getvalue()
    )
    phone.detect.side_effect = [
        [("显示", 0.5, (2, 1, 40, 18))],
        [("显示", 1, (4, 2, 80, 36))],
    ]
    result = run(phone, dict(action="click", target="显示"), source="ocr")
    assert result["completed"] == 1
    phone.d.shell.assert_called_once_with("input", "tap", 42, 19)


def test_blank_ocr_cannot_prove_absence(phone):
    phone.detect.return_value = []
    assert run(phone, dict(action="wait_gone", target="发送"))["status"] == "failed"


def test_uninstalled_windows_fallback(phone, monkeypatch):
    monkeypatch.setattr(phone_ocr, "backend", lambda: None)
    assert "install-ocr" in run(phone)["hint"]
    assert "install-ocr" in run(phone, source="ocr")["error"]
    phone.detect.assert_not_called()


def test_small_jitter_keeps_ref(phone):
    phone.detect.side_effect = [
        [("显示", 1, (2, 1, 40, 18))],
        [("显示", 0.8, (3, 1, 41, 18))],
    ]
    a = run(phone)
    phone.frame.putpixel((1, 2), (0, 0, 0))
    b = run(phone)
    assert a["elements"] == b["elements"]
    assert a["version"] == b["version"]


@pytest.mark.parametrize("tree", [True, False], ids=["system-settings", "drawn-form"])
def test_agent_flow(phone, tree, monkeypatch):
    from ddtool import phone_text
    from ddtool.phone_control import validate
    from ddtool.phone_text import Editor

    from io import BytesIO

    def capture(serial):
        frame = BytesIO()
        phone.frame.save(frame, "PNG")
        return frame.getvalue()

    monkeypatch.setattr("ddtool.phone_control.capture_phone_png", capture)
    title = "系统设置" if tree else "意见反馈"
    phone.d.package.return_value = "demo"
    phone.d.ui = Mock()
    ui = phone.d.ui
    ui.clipboard = "old"
    ui.set_clipboard.side_effect = lambda text: setattr(ui, "clipboard", text)
    phone.cancel.wait = Mock(return_value=False)
    keyboard = False
    draft = ""
    presses = []

    def draw():
        rows = [
            (title, 3, 74),
            ("常用（2）", 3, 93),
            ("选项", 18, 108),
            ("高级", 3, 120),
            ("选项", 18, 134),
            (draft or "请输入内容", 5, 151),
            ("提交", 70, 151),
        ]
        if tree:
            phone.detect.return_value = []
            nodes = []
            for i, (label, x, y) in enumerate(rows):
                attrs = 'class="Button" clickable="true"'
                if i == 5:
                    attrs = f'class="EditText" focused="{str(keyboard).lower()}"'
                nodes.append(
                    f'<node package="demo" {attrs} text="{label}" bounds="[{x*2},{y*2}][{x*2+50},{y*2+16}]"/>'
                )
            phone.d.dump.return_value = "<hierarchy>" + "".join(nodes) + "</hierarchy>"
        else:
            phone.detect.return_value = [
                (label, 1, (x, y, x + 25, y + 8)) for label, x, y in rows
            ]
            phone.frame.putpixel(
                (1, 1), (len(draft), int(keyboard), sum(map(ord, draft)) % 256)
            )

    def write(field, value):
        nonlocal draft
        assert keyboard
        draft = value
        draw()

    def shell(*args):
        nonlocal keyboard
        if args[:2] == ("input", "tap"):
            presses.append(args[2:])
            if args[2:] == (35, 310):
                keyboard = True
                draw()
        if args == ("input", "keyevent", 279):
            write(None, ui.clipboard)
        return "mInputShown=" + str(keyboard).lower()

    def current(s):
        s.keyboard = s.focused = keyboard
        if not keyboard:
            raise ValueError("未聚焦")
        return Editor("window", "input", len(draft), 325)

    monkeypatch.setattr(phone_text, "current", current)
    phone.d.shell.side_effect = shell
    phone.d.set_text.side_effect = write
    draw()
    assert run(phone, dict(action="open", target=title))["status"] == "verified"
    assert run(phone, dict(action="click", target=title))["completed"] == 1
    found = run(phone, dict(action="find", target="选项"))
    assert len(found["matches"]) == 2
    before = len(presses)
    conflict = run(phone, dict(action="click", target="选项"))
    assert conflict["status"] == "ambiguous" and len(presses) == before
    assert all(
        {"label", "ref", "scope", "bounds", "center", "confidence"} <= c.keys()
        for c in conflict["candidates"]
    )
    scoped = run(phone, dict(action="click", target="选项", scope="常用", timeout=0))
    assert scoped["completed"] == 1 and presses[-1] == (61, 224)
    missed = run(phone, dict(action="click", target="不存在", timeout=0))
    assert missed["safeToRetry"] and not missed["targetVisible"]
    assert missed["candidates"][0]["bounds"] and missed["candidates"][0][
        "ref"
    ].startswith("@")
    if not tree:
        assert missed["ui"] == "empty"
    filled = run(
        phone, dict(action="fill", text="中文测试", title=title, editor="chat")
    )
    assert filled["status"] == "verified" and filled["draft"] == "中文测试"
    assert filled["keyboardVisible"] and filled["focused"]
    guard = dict(action="assert", target="提交", title=title, draft=draft)
    validate([guard])
    before = len(presses)
    bad = run(
        phone, dict(guard, title="错误", draft="错", target="不存在"), region="bottom"
    )
    assert bad["missing"] == ["title", "draft", "button"] and len(presses) == before
    for key, missing in [("target", "button"), ("title", "title"), ("draft", "draft")]:
        mismatch = run(phone, dict(guard, **{key: "不匹配"}), region="top")
        assert mismatch["missing"] == [missing] and mismatch["safeToRetry"]
    assert run(phone, guard, region="top")["status"] == "verified"
    submit = run(phone, dict(guard, action="click"), region="bottom")
    assert submit["status"] == "executed" and not submit["safeToRetry"]
    assert len(presses) == before + 1 and presses[-1] == (165, 310)
    assert submit["stats"]["images"] == 0
    draft = ""
    draw()
    taps = len(presses)
    assert run(phone, dict(action="fill", text="查找中文"))["status"] == "verified"
    assert len(presses) == taps
    phone.d.launcher.return_value = "demo"
    assert run(phone, dict(action="home"))["status"] == "verified"


def test_dump_error_and_sparse_ui(phone):
    phone.d.dump.side_effect = RuntimeError("dump error")
    assert run(phone)["ui"] == "empty"
    phone.empty_until = 0
    phone.d.dump.side_effect = None
    phone.d.dump.return_value = TREE
    phone.detect.return_value = [("别的", 1, (2, 25, 40, 35))]
    phone.frame.putpixel((0, 0), (0, 0, 0))
    assert run(phone, dict(action="find", target="别的"))["source"] == "hybrid"


def test_delayed_transition_does_not_repeat_gesture(phone, monkeypatch):
    original = phone.refresh

    def refresh(**kwargs):
        if phone.d.shell.call_count and phone.ocr.hits:
            phone.frame.putpixel((1, 1), (0, 0, 0))
            phone.detect.return_value = [("新页面", 1, (4, 4, 42, 17))]
        original(**kwargs)

    monkeypatch.setattr(phone, "refresh", refresh)
    result = run(phone, dict(action="click", target="设置"))
    assert result["status"] == "executed" and "新页面" in str(result)
    phone.d.shell.assert_called_once()


def visual_form(phone):
    from PIL import ImageDraw

    phone.d.size.return_value = phone.d.frame_size.return_value = (1080, 2160)
    phone.frame = Image.new("RGB", (720, 1440), "white")
    phone._gui = lambda op, data: phone.frame if op == "image" else None
    draw = ImageDraw.Draw(phone.frame)
    draw.ellipse((580, 100, 613, 133), outline="black", width=4)
    draw.line((609, 129, 621, 141), fill="black", width=5)
    draw.rounded_rectangle((48, 430, 674, 518), radius=9, outline="black", width=3)
    phone.detect.return_value = []


def test_visual_candidates_are_not_evidence(phone):
    visual_form(phone)
    r = run(phone, **{"return": "full"})
    assert r["source"] == "ocr"
    assert all(n["source"] == "vision" for n in r["elements"])
    search, field = r["elements"]
    assert search["label"] == "图标:搜索" and field["role"] == "FieldHint"
    assert abs(field["center"][0] - 540) < 6
    assert run(phone, dict(action="find", target="搜索"))["matches"] == [search["ref"]]
    assert run(phone, dict(action="assert", target="搜索"))["status"] == "failed"
    assert run(phone, dict(action="click", target=field["ref"]), dict(action="home"))[
        "safeToRetry"
    ]
    assert run(phone, dict(action="click", target="空白输入区"))["safeToRetry"]
    phone.d.shell.assert_not_called()
    r = run(phone, dict(action="click", target=field["ref"]))
    assert not r["safeToRetry"]
    phone.d.shell.assert_called_once_with("input", "tap", *field["center"])


def test_visual_cache_policy(phone, monkeypatch):
    from ddtool import phone_vision

    visual_form(phone)
    detect = Mock(wraps=phone_vision.detect)
    monkeypatch.setattr(phone_vision, "detect", detect)
    phone.d.dump.return_value = TREE
    assert run(phone, dict(action="find", target="设置"))["source"] == "ui"
    run(phone, source="ocr", region="top")
    detect.assert_not_called()
    assert run(phone, dict(action="find", target="图标:搜索"))["source"] == "hybrid"
    run(phone, source="ocr")
    assert detect.call_count == 1
    phone.frame.paste("white", (0, 0, 720, 1440))
    assert not run(phone, source="ocr")["elements"]
    assert detect.call_count == 2
    phone.ocr.close()
    assert phone.ocr._visual is None


def test_ocr_text_wins_and_secret_suppresses_shapes(phone):
    visual_form(phone)
    phone.detect.return_value = [("搜索", 1, (12, 30, 85, 70))]
    assert len(run(phone, dict(action="find", target="搜索"))["matches"]) == 1
    phone.frame.putpixel((0, 0), (0, 0, 0))
    phone.detect.return_value = [("密码", 1, (12, 30, 85, 70))]
    result = run(phone, **{"return": "full"})
    assert all(e.get("source") != "vision" for e in result["elements"])


def test_negative_shapes():
    from PIL import ImageDraw
    from ddtool.phone_vision import detect

    im = Image.new("RGB", (360, 720), "white")
    draw = ImageDraw.Draw(im)
    draw.rectangle((42, 42, 64, 64), outline="black", width=2)
    draw.ellipse((123, 42, 145, 64), outline="black", width=2)
    draw.line((134, 45, 134, 53, 140, 58), fill="black", width=2)
    draw.rounded_rectangle((25, 140, 320, 182), radius=5, outline="black", width=2)
    draw.text((42, 152), "Some text", fill="black")
    assert detect(im, im.size, []) == []


def test_vision_rgba_converts_to_rgb_bytes(monkeypatch):
    detect = Mock(return_value=[("设置", 1, (1, 2, 4, 6))])
    monkeypatch.setattr(phone_ocr, "backend", lambda: "Vision")
    monkeypatch.setattr(phone_ocr, "vision", detect)
    im = Image.new("RGBA", (6, 12), (11, 22, 33, 44))
    nodes = phone_ocr.Reader().recognize(im, "demo", im.size)
    raw, w, h = detect.call_args.args
    assert (w, h) == im.size
    assert raw == im.convert("RGB").tobytes()
    assert len(raw) == 6 * 12 * 3
    assert nodes[0].label == "设置"


def test_bottom_crop_rgb_bytes_and_bounds(monkeypatch):
    detect = Mock(return_value=[("发送", 1, (1, 1, 4, 3))])
    monkeypatch.setattr(phone_ocr, "backend", lambda: "Vision")
    monkeypatch.setattr(phone_ocr, "vision", detect)
    im = Image.new("RGB", (9, 15))
    for y in range(15):
        for x in range(9):
            im.putpixel((x, y), (x, y, 7))
    nodes = phone_ocr.Reader().recognize(im, "demo", (18, 30), "bottom")
    top = 15 * 2 // 3
    crop = im.crop((0, top, 9, 15))
    raw, w, h = detect.call_args.args
    assert (w, h) == crop.size
    assert raw == crop.tobytes()
    assert nodes[0].bounds == (2, (1 + top) * 2, 8, (3 + top) * 2)


def test_rapid_png_decodes_after_rgba_bottom_crop(monkeypatch):
    from io import BytesIO

    monkeypatch.setattr(phone_ocr, "backend", lambda: "RapidOCR")
    reader = phone_ocr.Reader()
    captured = {}

    def rapid(png):
        captured["png"] = png
        return [["确定", 1, [1, 2, 5, 4]]]

    reader.rapid = rapid
    im = Image.new("RGBA", (10, 18), (7, 8, 9, 10))
    im.putpixel((0, 17), (40, 50, 60, 0))
    nodes = reader.recognize(im, "demo", (20, 36), "bottom")
    png = captured["png"]
    assert png.startswith(b"\x89PNG")
    decoded = Image.open(BytesIO(png)).convert("RGB")
    top = 18 * 2 // 3
    crop = im.convert("RGB").crop((0, top, 10, 18))
    assert decoded.size == crop.size
    assert decoded.tobytes() == crop.tobytes()
    assert nodes[0].bounds == (2, (2 + top) * 2, 10, (4 + top) * 2)


def test_frame_wait_ignores_caret_and_bounds_animation(phone):
    frame = bytes(1000)
    moved = bytes([255]) * 1000
    for frames, waits in [
        ([None, None, None], 3),
        ([frame, bytes([255]) + frame[1:], frame], 3),
        ([frame, moved, moved, moved], 4),
        ([frame, frame, moved, moved, moved], 5),
        ([frame, moved] * 4, 7),
    ]:
        phone.gui = Mock(side_effect=frames)
        phone.cancel.wait.reset_mock()
        phone.wait_for_frame(0.22)
        assert phone.cancel.wait.call_count == waits


def test_find_does_not_hide_duplicate_above_keyboard(phone):
    phone.detect.return_value = [
        ("发送", 1, (5, 75, 40, 95)),
        ("发送", 1, (5, 160, 40, 180)),
    ]
    result = run(phone, dict(action="find", target="发送"), source="ocr")
    assert len(result["matches"]) == 2
    assert phone.detect.call_args.args[1:] == phone.frame.size
