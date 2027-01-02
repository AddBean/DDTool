from io import BytesIO
from threading import RLock
from unittest.mock import Mock

from PIL import Image

from ddtool import phone_ocr
from ddtool.phone_control import Session

SIZE = (200, 400)
IME = 240
VALUE = "蓝牙"


def ime(cursor):
    return f"""Display: mDisplayId=0 stacks=1
cur=200x400
mCurrentFocus=Window{{a u0 demo/.Screen}}
InsetsSource type=ITYPE_IME frame=[0,{IME}][200,400] visible=true
mInputShown=true
mCurrentTextBoxAttribute:
inputType=0x24001
packageName=demo fieldId=4
finished=false
mCursorSelStart={cursor} mCursorSelEnd={cursor}"""


def png(frame):
    buf = BytesIO()
    frame.save(buf, "PNG")
    return buf.getvalue()


def session(monkeypatch, nodes, cursor_after):
    d = Mock(serial="one", ui=Mock(), lock=RLock())
    d.dump.return_value = "<hierarchy/>"
    d.foreground.return_value = "demo"
    d.size.return_value = d.frame_size.return_value = SIZE
    d.ui.clipboard = "old"
    d.ui.set_clipboard.side_effect = lambda text: setattr(d.ui, "clipboard", text)
    frame = Image.new("RGB", SIZE, "white")
    s = Session(d, lambda op, data: frame if op == "image" else None)
    s.cancel.wait = Mock(return_value=False)
    state = {"cursor": 0, "rows": list(nodes)}

    def shell(*args):
        if args[:2] == ("input", "keyevent"):
            state["cursor"] = cursor_after
            state["rows"] = list(state["after"])
            frame.putpixel((1, 1), (1, 1, 1))
            return ""
        return ime(state["cursor"])

    d.shell.side_effect = shell
    detect = Mock(side_effect=lambda *a: list(state["rows"]))
    monkeypatch.setattr(phone_ocr, "backend", lambda: "Vision")
    monkeypatch.setattr(phone_ocr, "vision", detect)
    monkeypatch.setattr(
        "ddtool.phone_control.capture_phone_png", lambda serial: png(frame)
    )
    monkeypatch.setattr(
        "ddtool.phone_text.capture_phone_png", lambda serial: png(frame)
    )
    monkeypatch.setattr("ddtool.phone_text.time.sleep", lambda _: None)
    s.detect = detect
    s.state = state
    return s


def fill(s, after):
    s.state["after"] = after
    return s.run(
        {},
        [dict(action="fill", text=VALUE, editor="search")],
        "one",
        ("balanced",),
    )


def test_keyboard_candidate_search_uses_paste_key_once(monkeypatch):
    s = session(monkeypatch, [("搜索", 1, (40, 280, 90, 310))], 0)
    fill(s, [("搜索", 1, (40, 280, 90, 310))])
    s.d.ui.long_click.assert_not_called()
    assert [
        c.args for c in s.d.shell.call_args_list if c.args[:2] == ("input", "keyevent")
    ] == [("input", "keyevent", 279)]


def test_keyboard_value_without_cursor_move_is_not_verified(monkeypatch):
    s = session(monkeypatch, [("搜索", 1, (40, 280, 90, 310))], 0)
    result = fill(s, [(VALUE, 1, (40, 280, 90, 310))])
    assert not s.text_verified
    assert result.get("status") != "verified"


def test_cursor_and_editor_text_can_verify(monkeypatch):
    s = session(monkeypatch, [("搜索栏", 1, (20, 20, 80, 44))], len(VALUE))
    result = fill(s, [(VALUE, 1, (40, 24, 90, 48))])
    assert (
        s.text_verified
        and result["status"] == "verified"
        and result.get("draft") == VALUE
    )


def test_clipboard_restore_failure_after_paste(monkeypatch):
    s = session(monkeypatch, [("搜索", 1, (20, 20, 80, 44))], len(VALUE))

    def write(text):
        if text == "old":
            raise OSError("clipboard unavailable")
        s.d.ui.clipboard = text

    s.d.ui.set_clipboard.side_effect = write
    result = fill(s, [(VALUE, 1, (40, 24, 90, 48))])
    assert result["status"] == "executed" and not result["safeToRetry"]
    assert result["pageUnavailable"] and "剪贴板" in result["hint"]
