"""Explicit fallback for short, non-sensitive text in an Android editor without UI nodes."""

from contextlib import contextmanager
from dataclasses import dataclass
import re
import time
from io import BytesIO

from PIL import Image

from .phone_screenshot import capture_phone_png
from .phone_driver import main_display, Driver


@dataclass(frozen=True)
class Editor:
    window: str
    field: str
    cursor: int
    top: int


def editor_state(raw, package):
    windows, sep, ime_info = raw.partition("mInputShown=")
    raw = main_display(windows) + sep + ime_info
    window = re.search(r"mCurrentFocus=Window\{([^}]+)\}", raw)
    ime = re.search(r"(?:ITYPE_IME|type=ime) frame=\[0,(\d+)\].*?visible=true", raw)
    cur = re.search(r"mCursorSelStart=(\d+) mCursorSelEnd=(\d+)", raw)
    field = re.search(
        r"mCurrentTextBoxAttribute:\s+inputType=0x([0-9a-fA-F]+).*?packageName=([\w.]+).*?fieldId=(\S+)",
        raw,
        re.S,
    )
    if not (
        window
        and re.search(r"\bu0 " + re.escape(package) + "/", window[1])
        and ime
        and cur
        and cur[1] == cur[2]
        and field
        and field[2] == package
        and "mInputShown=true" in raw
        and "finished=false" in raw
    ):
        raise ValueError("无法确认主实例的输入焦点，请先点入普通文本框并展开键盘")
    kind = int(field[1], 16)
    if kind & 15 != 1 or kind & 0xFF0 in (0x80, 0x90, 0xE0):
        raise ValueError("敏感或非普通文本框，请手动输入")
    return Editor(window[1], field[3], int(cur[1]), int(ime[1]))


def current(s):
    raw = s.d.shell(
        "dumpsys window displays | grep -E 'Display: mDisplayId=|mCurrentFocus|ITYPE_IME frame|type=ime frame'; "
        "dumpsys input_method | grep -E 'mInputShown=|mCurrentTextBoxAttribute:|inputType=0x|packageName=.*fieldId=|mCursorSelStart=|mServedInputConnectionWrapper='"
    )
    if isinstance(raw, str):
        s.keyboard = (
            True
            if "mInputShown=true" in raw
            else False
            if "mInputShown=false" in raw
            else None
        )
    result = editor_state(raw, s.page.package)
    s.focused = True
    return result


def placeholder(s):
    hints = [
        n
        for n in s.page.nodes.values()
        if n.confidence is not None
        and not n.secret
        and re.fullmatch(
            r"(?:请输入.{0,20}|搜索(?:关键词|内容)?|输入框|输入(?:消息|内容)|(?:可)?按住\s*转文字|Search|Type here)[… .]*",
            n.label,
            re.I,
        )
    ]
    return hints[0] if len(hints) == 1 else None


def field_matches(s, field, value):
    hits = [
        n
        for n in s.page.nodes.values()
        if n.editable
        and not n.secret
        and n.rid == field.rid
        and (n.focused or n.bounds == field.bounds)
        and not n.empty
        and n.label == value
    ]
    return len(hits) == 1


def describe(s, result):
    action = s.step.get("action", "snapshot")
    fields = [n for n in s.page.nodes.values() if n.editable]
    focused = [n for n in fields if n.focused]
    if fields:
        s.focused = bool(focused)
    if (
        (action == "snapshot" or (s.effect and action in ("click", "tap")))
        and not fields
        and isinstance(s.d, Driver)
    ):
        s.keyboard = s.focused = None
        try:
            current(s)
        except Exception:
            pass
    if s.keyboard is None and (focused and s.effect or action == "fill"):
        try:
            raw = s.d.shell("dumpsys input_method | grep mInputShown=")
            if isinstance(raw, str):
                s.keyboard = (
                    True
                    if "mInputShown=true" in raw
                    else False
                    if "mInputShown=false" in raw
                    else None
                )
        except Exception:
            pass
    result.update(keyboardVisible=s.keyboard, focused=s.focused)
    if action == "fill":
        if len(focused) == 1 and not focused[0].secret and not focused[0].empty:
            s.visible_draft = focused[0].label
        if s.visible_draft is not None:
            result["draft"] = s.visible_draft


def has_title(s, title):
    hits = exact(s, title)
    if len(hits) != 1 or hits[0].editable:
        return False
    n = hits[0]
    w, h = s.size
    # A browser or embedded view can add a toolbar above the page heading.
    above = [
        a
        for a in s.page.nodes.values()
        if not a.visual and a.label and a.bounds[3] <= n.bounds[1]
    ]
    heading = abs(n.bounds[0] + n.bounds[2] - w) < w * 0.24 and (
        n.bounds[3] < h * 0.13
        or (
            above
            and n.bounds[1] < h * 0.4
            and max(a.bounds[1] for a in above) < min(a.bounds[3] for a in above)
            and n.bounds[3] - n.bounds[1]
            > 1.15 * max(a.bounds[3] - a.bounds[1] for a in above)
        )
    )
    return (
        heading
        or "title" in n.rid.lower()
        or "heading" in n.role.lower()
        or (
            any(
                not a.visual and a.bounds[1] >= n.bounds[3]
                for a in s.page.nodes.values()
            )
            and not any(
                not a.visual
                and a.bounds[3] <= n.bounds[1]
                and a.label
                and not re.fullmatch(r"\d+:\d+", a.label)
                for a in s.page.nodes.values()
            )
        )
    )


def require_title(s, title):
    if not has_title(s, title):
        s.missing = ["title"]
        raise ValueError("未核对到唯一页面标题，已停止")


def in_row(n, editor, height):
    return editor.top - height * 0.072 < (n.bounds[1] + n.bounds[3]) / 2 < editor.top


def exact(s, text):
    return [
        n
        for n in s.page.nodes.values()
        if not n.visual
        and n.label == text
        and not n.secret
        and (n.confidence is None or n.confidence >= 0.65)
    ]


@contextmanager
def clipboard(ui, value):
    previous = ui.clipboard
    try:
        ui.set_clipboard(value)
        if ui.clipboard != value:
            raise ValueError("未确认剪贴板内容")
        yield
    finally:
        if ui.clipboard == value:
            ui.set_clipboard(previous or "")


def check_editor(s, editor):
    s.check()
    if current(s) != editor:
        raise ValueError("窗口、焦点或光标已变化，请重新核对")


def search_text(s):
    w, h = s.size
    im = Image.open(BytesIO(capture_phone_png(s.d.serial)))
    if im.size != s.size:
        raise ValueError("设备方向已变")
    crop = im.crop((int(w * 0.16), int(h * 0.043), int(w * 0.78), int(h * 0.096)))
    return [
        n.label.strip("、，,| ")
        for n in s.ocr.recognize(crop, s.page.package, crop.size)
    ]


def draft_visible(s, editor, value):
    w, h = s.size
    if any(in_row(n, editor, h) for n in exact(s, value)):
        return True
    # The caret blinks and a temporary clipboard hint can cover the lower edge.
    # Only repeat observations. Never repeat the actual input.
    for attempt in range(2):
        s.check()
        frame = Image.open(BytesIO(capture_phone_png(s.d.serial)))
        if frame.size != s.size:
            return False
        crop = frame.crop(
            (
                int(0.125 * w),
                max(0, editor.top - int(0.061 * h)),
                int(0.72 * w),
                editor.top - int(0.014 * h),
            )
        )
        words = s.ocr.recognize(crop, s.page.package, crop.size)
        if len(words) == 1 and words[0].label == value and words[0].confidence >= 0.65:
            return True
        if not attempt:
            s.cancel.wait(0.18)
    return False


def edit(s, step):
    if s.page.source == "ui" or not s.allow_ocr or s.region != "full":
        raise ValueError("无控件输入需使用完整画面 OCR")
    mode = step["editor"]
    title = step.get("title", "")
    if title:
        require_title(s, title)
    try:
        editor = current(s)
    except ValueError:
        if s.keyboard is not False or not getattr(s, "focus_attempted", False):
            raise
        s.check()
        if s.cancel.wait(0.24):
            raise ValueError("聚焦已停止")
        editor = current(s)
    w, h = s.size
    key = (s.client, editor.window, editor.field, title, mode)
    if step["action"] == "clear":
        value = s.draft.get(key)
        if (
            not value
            or editor.cursor != len(value)
            or not (
                draft_visible(s, editor, value)
                if mode == "chat"
                else value in search_text(s)
            )
        ):
            raise ValueError("仅能清空当前会话已核对的草稿")
        check_editor(s, editor)
        s.draft.clear()
        s.effect = True
        s.d.shell("input", "keyevent", *(["67"] * len(value)))
        s.settle()
        updated = current(s)
        if (
            updated.window != editor.window
            or updated.field != editor.field
            or updated.cursor
            or any(in_row(n, editor, h) for n in exact(s, "发送"))
        ):
            raise ValueError("已尝试清空，结果未确认")
        return
    value = step["text"]
    if (
        not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9，。！？,.!？? \-]{1,48}", value)
        or value != value.strip()
        or re.search(r"验证码|密码|\d{4,}", value)
    ):
        raise ValueError("仅支持不含敏感信息的短单行普通文本")
    if editor.cursor or any(in_row(n, editor, h) for n in exact(s, "发送")):
        raise ValueError("输入框已有内容，请先核对草稿")
    if not s.d.ui:
        s.d.dump()
    if not s.d.ui:
        raise ValueError("剪贴板通道不可用")
    check_editor(s, editor)
    with clipboard(s.d.ui, value):
        # The IME's action key can itself read "Search". Paste once into
        # the verified Android editor, never long-press an OCR label.
        s.effect = True
        s.d.shell("input", "keyevent", 279)
        s.observed = False
        s.unconfirmed = "已执行粘贴，剪贴板恢复未确认，请核对内容，勿重复输入"
        time.sleep(0.25)
    s.unconfirmed = "已执行输入，未核对完整草稿，请勿重复输入"
    s.settle()
    s.focused = s.keyboard = None
    visible = [n for n in exact(s, value) if n.bounds[3] <= editor.top]
    if not visible:
        s.check()
        if s.cancel.wait(0.22):
            return
        s.refresh(native=bool(s.ocr.frames and not visible))
        visible = [n for n in exact(s, value) if n.bounds[3] <= editor.top]
    try:
        updated = current(s)
    except (RuntimeError, ValueError, OSError):
        return
    if title and not has_title(s, title):
        s.missing = ["title"]
        return
    if (updated.window, updated.field, updated.cursor) != (
        editor.window,
        editor.field,
        len(value),
    ):
        return
    visible = [n for n in visible if n.bounds[3] <= updated.top]
    if len(visible) == 1:
        s.editor_bounds = visible[0].bounds
    if mode == "chat":
        if not draft_visible(s, updated, value):
            return
    elif len(visible) != 1 and not (mode == "search" and value in search_text(s)):
        return
    s.visible_draft = value
    s.draft = {key: value}
    s.draft_bounds = s.editor_bounds
    s.text_verified = True
    s.unconfirmed = ""


def submit(s, step):
    title, value = step["title"], step["draft"]
    target = step.get("target", "发送")
    w, h = s.size
    buttons = [
        n
        for n in exact(s, target)
        if not n.editable
        and "禁用" not in n.flags
        and (not step.get("scope") or s.page.within(n, step["scope"]))
    ]
    fields = [n for n in s.page.nodes.values() if n.editable]
    title_ok = has_title(s, title)
    editor = None
    if fields:
        valid = (
            len(fields) == 1
            and not fields[0].secret
            and not fields[0].empty
            and fields[0].label == value
        )
        buttons = [n for n in buttons if "文本" not in n.flags]
    else:
        try:
            editor = current(s)
        except (ValueError, RuntimeError, OSError):
            s.focused = None
        valid = False
        if editor:
            keys = [
                (s.client, editor.window, editor.field, title, m)
                for m in ("chat", "auto")
            ]
            # Re-identify the saved editor even when the keyboard moves it.
            drafts = [
                n
                for n in exact(s, value)
                if n.bounds[3] <= editor.top
                and (
                    in_row(n, editor, h) or n.bounds == getattr(s, "draft_bounds", None)
                )
            ]
            valid = (
                (not title_ok or any(s.draft.get(k) == value for k in keys))
                and editor.cursor == len(value)
                and len(drafts) == 1
            )
            buttons = [
                n
                for n in buttons
                if n.bounds[3] <= editor.top
                and (
                    in_row(n, editor, h)
                    or any(
                        max(d.bounds[1], n.bounds[1]) < min(d.bounds[3], n.bounds[3])
                        for d in drafts
                    )
                )
            ]
            if valid and len(buttons) == 1:
                d, n = drafts[0], buttons[0]
                if not (
                    d.bounds[2] <= n.bounds[0]
                    and max(d.bounds[1], n.bounds[1]) < min(d.bounds[3], n.bounds[3])
                ):
                    buttons = []
    s.missing = [
        k
        for k, ok in (
            ("title", title_ok),
            ("draft", valid),
            ("button", len(buttons) == 1),
        )
        if not ok
    ]
    if s.batch or s.missing or s.region != "full":
        raise ValueError("提交前核对未通过：" + ",".join(s.missing))
    if step.get("action") == "assert":
        return [r for r, n in s.page.nodes.items() if n is buttons[0]]
    if fields or target != "发送":
        if editor:
            check_editor(s, editor)
        s.draft.clear()
        s.click(buttons[0], "click")
        s.unconfirmed = "已点击，未核实提交结果，勿重复提交"
        s.settle()
        return

    def bubbles():
        return [
            n
            for n in exact(s, value)
            if n.bounds[2] > w * 0.70
            and n.bounds[1] > h * 0.1
            and n.bounds[3] < editor.top - h * 0.072
        ]

    before = len(bubbles())
    check_editor(s, editor)
    s.draft.clear()
    s.click(buttons[0], "click")
    s.unconfirmed = "已点击，未核实提交结果，勿重复提交"
    s.settle()
    for attempt in range(3):
        require_title(s, title)
        if len(bubbles()) > before and not any(
            in_row(n, editor, h) for n in exact(s, "发送")
        ):
            s.unconfirmed = ""
            s.text_verified = True
            return
        if attempt < 2:
            s.check()
            s.cancel.wait(0.32)
            s.refresh()
    s.unconfirmed = "已点击发送，未确认新增气泡，请勿重复发送"
    raise ValueError(s.unconfirmed)
