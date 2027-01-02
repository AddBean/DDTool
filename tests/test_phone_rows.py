from ddtool.phone_page import Page, Node


def ocr(text, x, y, w=100, h=50):
    return Node(
        text, "", "OCR", (x, y, x + w, y + h), (), "", False, False, False, False, 1
    )


def native(text, x, y, *, clickable=False, w=100, h=50):
    return Node(
        text,
        "",
        "Button" if clickable else "TextView",
        (x, y, x + w, y + h),
        () if clickable else ("文本",),
        "",
        False,
        False,
        False,
        False,
    )


def page(*nodes, source="ocr"):
    p = Page(iter(f"@{i}" for i in range(1, 32)).__next__)
    p.replace("demo", list(nodes), source)
    return p


def stacked(label, button, y):
    return [label("语音", 40, y), button("管理", 400, y)]


def test_ocr_scope_hits_only_that_row():
    p = page(
        ocr("设置", 40, 40),
        *stacked(ocr, ocr, 160),
        ocr("通知", 40, 250),
        ocr("管理", 400, 250),
    )
    hits = list(p.matches("管理", "通知").values())
    assert len(hits) == 1
    assert hits[0].bounds[1] == 250
    first = list(p.matches("管理", "语音").values())
    assert len(first) == 1
    assert first[0].bounds[1] == 160


def test_ocr_missing_row_does_not_match():
    p = page(
        ocr("设置", 40, 40),
        *stacked(ocr, ocr, 160),
        ocr("通知", 40, 250),
        ocr("管理", 400, 250),
    )
    assert p.matches("管理", "隐私") == {}


def test_ocr_same_name_rows_keep_ambiguity():
    p = page(
        ocr("设置", 40, 40),
        ocr("通知", 40, 160),
        ocr("管理", 400, 160),
        ocr("通知", 40, 250),
        ocr("管理", 400, 250),
    )
    hits = p.matches("管理", "通知")
    assert len(hits) == 2
    assert {n.bounds[1] for n in hits.values()} == {160, 250}


def test_hybrid_native_labels_ocr_buttons():
    p = page(
        native("设置", 40, 40),
        native("语音", 40, 160),
        ocr("管理", 400, 160),
        native("通知", 40, 250),
        ocr("管理", 400, 250),
        source="hybrid",
    )
    hits = list(p.matches("管理", "通知").values())
    assert len(hits) == 1
    assert hits[0].bounds[1] == 250
    first = list(p.matches("管理", "语音").values())
    assert len(first) == 1
    assert first[0].bounds[1] == 160
    assert p.matches("管理", "隐私") == {}


def test_hybrid_ocr_labels_native_buttons():
    p = page(
        ocr("设置", 40, 40),
        ocr("语音", 40, 160),
        native("管理", 400, 160, clickable=True),
        ocr("通知", 40, 250),
        native("管理", 400, 250, clickable=True),
        source="hybrid",
    )
    hits = list(p.matches("管理", "通知").values())
    assert len(hits) == 1
    assert hits[0].bounds[1] == 250
    first = list(p.matches("管理", "语音").values())
    assert len(first) == 1
    assert first[0].bounds[1] == 160
    assert p.matches("管理", "隐私") == {}


def test_hybrid_same_name_rows_keep_ambiguity():
    p = page(
        native("设置", 40, 40),
        native("通知", 40, 160),
        ocr("管理", 400, 160),
        ocr("通知", 40, 250),
        native("管理", 400, 250, clickable=True),
        source="hybrid",
    )
    hits = p.matches("管理", "通知")
    assert len(hits) == 2
    assert {n.bounds[1] for n in hits.values()} == {160, 250}


def test_missing_action_does_not_pick_next_row():
    p = page(
        ocr("设置", 10, 40),
        ocr("语音", 40, 160),
        ocr("通知", 40, 250),
        ocr("管理", 400, 250),
    )
    assert not p.matches("管理", "语音")
    ref = next(iter(p.matches("管理")))
    assert p.candidates("管理", [ref])[0]["scope"] == "通知"
    rows = p.output("full")["elements"]
    assert rows[-1]["scope"] == "通知"
    assert not rows[-2]["scope"]


def test_weak_row_text_cannot_authorize_selection():
    from dataclasses import replace

    p = page(
        replace(ocr("通知", 40, 250), confidence=0.5),
        ocr("管理", 400, 250),
    )
    assert not p.matches("管理", "通知")


def test_flat_column_inherits_contrasting_heading_until_next_band():
    from PIL import Image, ImageDraw
    from ddtool.phone_ocr import sections

    nodes = [
        ocr("本地", 20, 20, h=32),
        ocr("文件", 20, 100),
        ocr("项目", 20, 210),
        ocr("云端", 20, 320, h=32),
        ocr("文件", 20, 400),
        ocr("项目", 20, 510),
    ]
    for background, band in [(255, 236), (25, 40)]:
        frame = Image.new("RGB", (200, 300), (background,) * 3)
        draw = ImageDraw.Draw(frame)
        assert not sections(frame, (400, 600), nodes)
        for y in (10, 160):
            draw.rectangle((0, y, 199, y + 20), fill=(band,) * 3)
        p = page(*nodes)
        p.replace("demo", nodes, "ocr", sections=sections(frame, (400, 600), nodes))
        assert list(p.matches("项目", "本地").values()) == [nodes[2]]
        assert list(p.matches("项目", "云端").values()) == [nodes[5]]
        assert not p.matches("项目", "文件")
        assert p.candidates("项目")[0]["scope"] == "本地"
        p.replace("demo", nodes, "ocr")
        assert not p.sections
