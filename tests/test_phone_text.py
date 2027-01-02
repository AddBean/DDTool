from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from ddtool.phone_text import editor_state, clipboard, require_title, submit, Editor
from ddtool.phone_driver import Driver
from ddtool.phone_page import Page, Node
from ddtool.phone_control import validate
from ddtool import phone_text

STATE = """Display: mDisplayId=29 stacks=0
cur=540x1170
mCurrentFocus=null
Display: mDisplayId=0 stacks=5
cur=1080x2340
mCurrentFocus=Window{a u0 demo/.Screen}
InsetsSource type=ITYPE_IME frame=[0,1411][1080,2340] visible=true
mInputShown=true
mCurrentTextBoxAttribute:
inputType=0x24001
packageName=demo fieldId=4
finished=false
mCursorSelStart=3 mCursorSelEnd=3"""


def test_main_display_first_is_virtual():
    d = Driver("sample")
    d.shell = Mock(return_value=STATE)
    assert d.foreground() == "demo" and d.frame_size() == (1080, 2340)
    assert d.size() == (1080, 2340)
    assert editor_state(STATE, "demo").cursor == 3


@pytest.mark.parametrize(
    "before,after",
    [
        ("0x24001", "0x81"),
        ("0x24001", "0x12"),
        ("u0", "u999"),
        ("mInputShown=true", "mInputShown=false"),
        ("End=3", "End=1"),
        ("packageName=demo", "packageName=other"),
    ],
)
def test_reject_unsafe_inputs(before, after):
    with pytest.raises(ValueError):
        editor_state(STATE.replace(before, after), "demo")


def test_restore_only_if_unchanged():
    ui = SimpleNamespace(clipboard="old")
    ui.set_clipboard = lambda x: setattr(ui, "clipboard", x)
    with pytest.raises(ValueError), clipboard(ui, "draft"):
        raise ValueError()
    assert ui.clipboard == "old"
    with clipboard(ui, "draft"):
        ui.clipboard = "user change"
    assert ui.clipboard == "user change"


def test_primary_open_checks_component():
    d = Driver("sample")
    d.shell = Mock(return_value="other/.Main")
    with pytest.raises(ValueError):
        d.open_primary("demo.app")
    d.shell = Mock(return_value="demo.app/.Main")
    d.open_primary("demo.app")
    assert (
        "--user" in d.shell.call_args.args
        and d.shell.call_args.args[-1] == "demo.app/.Main"
    )


def node(text, x, y):
    return Node(
        text, "", "OCR", (x, y, x + 100, y + 50), (), "", False, False, False, False, 1
    )


def test_contacts_excludes_search_and_groups():
    p = Page(iter("@123456").__next__)
    p.replace(
        "demo",
        [
            node("小豆", 160, 100),
            node("联系人", 40, 250),
            node("小豆", 190, 360),
            node("群聊", 40, 540),
            node("小豆", 190, 680),
        ],
        "ocr",
    )
    assert [n.bounds[1] for n in p.matches("小豆", "联系人").values()] == [360]
    assert not p.matches("豆", "联系人")


def test_draft_guard(monkeypatch):
    p = Page(iter("abcdefg").__next__)
    p.replace(
        "demo",
        [node("小豆", 480, 120), node("草稿", 160, 1300), node("发送", 935, 1300)],
        "ocr",
    )
    s = SimpleNamespace(
        page=p,
        size=(1080, 2340),
        client="me",
        batch=False,
        allow_ocr=True,
        region="full",
        draft={("me", "w", "f", "小豆", "chat"): "草稿"},
        click=Mock(),
        settle=Mock(),
        cancel=Mock(),
        refresh=Mock(),
        check=Mock(),
    )
    monkeypatch.setattr(phone_text, "current", lambda s: Editor("w", "f", 2, 1411))
    with pytest.raises(ValueError):
        require_title(s, "其他")
    with pytest.raises(ValueError):
        submit(s, dict(title="小豆", draft="不同"))
    s.click.assert_not_called()
    with pytest.raises(ValueError, match="勿重复"):
        submit(s, dict(title="小豆", draft="草稿"))
    with pytest.raises(ValueError):
        submit(s, dict(title="小豆", draft="草稿"))
    assert s.click.call_count == 1


def test_no_unguarded_batch():
    with pytest.raises(ValueError):
        validate(
            [
                dict(action="click", target="发送", title="小豆", draft="草稿"),
                dict(action="home"),
            ]
        )
    with pytest.raises(ValueError):
        validate([dict(action="fill", editor="chat", text="草稿")])


def test_delayed_chat_title_is_read_again_without_repeating_tap():
    from ddtool.phone_control import Session

    s = Session(Mock(), Mock())
    s.page.replace("demo", [node("小豆", 190, 365)], "ocr")
    s.d.size.return_value = (1080, 2340)
    s.override = "balanced"
    s.default = "balanced"
    s.deadline = float("inf")
    s.cancel.wait = Mock()
    s.refresh = Mock(
        side_effect=lambda: s.page.replace("demo", [node("小豆", 480, 120)], "ocr")
    )
    assert s.execute(dict(action="assert", target="小豆", title="小豆"))
    s.refresh.assert_called_once_with()
    s.d.shell.assert_not_called()


def test_contact_mirror_miss_uses_native_frame_once():
    from ddtool.phone_control import Session

    s = Session(Mock(), Mock())
    s.deadline = float("inf")
    s.ocr.frames = 1
    s.page.replace("demo", [node("小豆", 160, 100)], "ocr")
    s.refresh = Mock(
        side_effect=lambda **kw: s.page.replace(
            "demo", [node("联系人", 40, 250), node("小豆", 190, 360)], "ocr"
        )
    )
    assert (
        s.locate(dict(action="click", scope="联系人", target="小豆")).bounds[1] == 360
    )
    s.refresh.assert_called_once_with(native=True)
    s.d.shell.assert_not_called()


def test_display_size_fallback():
    d = Driver("sample")
    d.shell = Mock(return_value="Physical size: 1080x2340\nOverride size: 720x1560")
    assert d.size() == (720, 1560)
    d.shell.return_value = "display unavailable"
    with pytest.raises(ValueError, match="屏幕尺寸"):
        d.size()
