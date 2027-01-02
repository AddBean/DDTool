"""Execute bounded phone tasks on one device worker, never on the Qt thread."""

from io import BytesIO
from subprocess import TimeoutExpired
from xml.etree.ElementTree import ParseError
import random
import re
import secrets
import time
from threading import Event
from PIL import Image
from .phone_page import Page, parse
from . import phone_ocr, phone_text
from .phone_screenshot import capture_phone_png
from .mcp_schema import ImageContext

KEYS = {"home": 3, "back": 4, "recent": 187}
DIRECTIONS = {"down": (0, -1), "up": (0, 1), "right": (-1, 0), "left": (1, 0)}
ACTIONS = "open close click tap long_press double_click fill type clear swipe scroll scroll_to back home recent key find wait wait_gone assert".split()
TARGETS = set(
    "open close click long_press double_click scroll_to find wait wait_gone assert".split()
)


def validate(steps):
    for s in steps:
        op = s["action"]
        if "instance" in s and op != "open":
            raise ValueError("instance 仅用于 open")
        if "editor" in s and (
            op not in ("fill", "clear")
            or s.get("target")
            or (s["editor"] == "chat" and not s.get("title"))
        ):
            raise ValueError("editor 只用于 fill/clear，聊天需要 title")
        if "draft" in s and not (
            op in ("assert", "click")
            and s.get("target")
            and s.get("title")
            and len(steps) == 1
        ):
            raise ValueError("草稿核对需单步 assert 或 click 并提供 title")
        if op in TARGETS and not s.get("target"):
            raise ValueError(op + " 需要 target")
        if op in ("fill", "type") and "text" not in s:
            raise ValueError(op + " 需要 text")
        if op == "key" and "code" not in s:
            raise ValueError("需要 code")
        if op == "tap" and not {"x", "y"} <= s.keys():
            raise ValueError("tap 需要 x 和 y")
        if (
            op in ("scroll", "swipe", "scroll_to")
            and s.get("direction", "down") not in DIRECTIONS
        ):
            raise ValueError("无效方向")


class Session:
    def __init__(self, d, gui):
        self.d = d
        self._gui = gui
        self.use_mirror = True
        self.ref = secrets.randbelow(900000) + 10000
        self.page = Page(self.next_ref)
        self.history = {}
        self.draft = {}
        self.ocr = phone_ocr.Reader()
        self.allow_ocr = True
        self.source = "ui"
        self.reads = self.after_action = self.empty_until = 0
        self.empty_package = ""
        self.paused = Event()
        self.cancel = Event()
        self.running = False
        self.mirror = None
        self.profiles = {}
        self.profile = None
        self.last = time.monotonic()

    def gui(self, op, data):
        if self.use_mirror or op == "progress":
            return self._gui(op, data)

    def next_ref(self):
        self.ref += 1
        return "@" + str(self.ref)

    def check(self):
        if self.cancel.is_set():
            raise ValueError("已停止")
        if self.paused.is_set():
            while (
                self.paused.is_set()
                and not self.cancel.wait(0.1)
                and time.monotonic() < self.deadline
            ):
                pass
            if self.cancel.is_set() or self.paused.is_set():
                raise ValueError("已停止或暂停超时")
            previous = self.page.version
            self.refresh()
            if self.page.version != previous:
                raise ValueError("接管后页面已变化，请重新定位")
        if time.monotonic() >= self.deadline:
            raise ValueError("任务超时")

    def sufficient(self, controls):
        if any(n.secret for n in controls):
            return True
        step = getattr(self, "step", {})
        if (
            not step.get("target")
            and step.get("return") == "full"
            and any(not n.label and not n.flags for n in controls)
        ):
            return True
        if not any(n.label or n.editable for n in controls):
            return False
        if (
            step.get("target", "").startswith("@")
            and self.page.source == "hybrid"
            and step["target"] in self.page.nodes
        ):
            return False
        if "draft" in step and not all(
            any(n.label == step[k] for n in controls)
            for k in ("title", "target", "draft")
        ):
            return False
        if step.get("action") == "fill" and not any(n.editable for n in controls):
            return False
        target = step.get("target", "")
        if (
            (
                target.startswith("图标:")
                or target in ("搜索", "新增", "返回", "更多", "关闭", "空白输入区")
            )
            and step.get("action", "find") in ("find", "click")
            and not any(n.label == target for n in controls)
        ):
            return False
        if (
            len(controls) <= 3
            and target
            and not target.startswith(("@", "id="))
            and step.get("action") not in ("open", "close", "scroll_to")
            and not any("文本" not in n.flags and n.label for n in controls)
        ):
            return any(target in n.label for n in controls) and not step.get("scope")
        return True

    def refresh(self, *, native=False):
        self.observed = False
        self.observed_size = getattr(self, "size", None)
        self._refresh(native=native)
        self.observed = True

    def _refresh(self, *, native=False):
        package = ""
        controls = []
        source = self.source
        if source == "auto" and self.empty_until > time.monotonic() and self.allow_ocr:
            package = self.d.foreground()
            if not package or package != self.empty_package:
                self.empty_until = 0
                package = ""
        if source == "ocr":
            package = self.d.foreground()
        elif not package:
            try:
                package, controls = parse(self.d.dump())
            except (RuntimeError, OSError, ValueError, TimeoutExpired, ParseError):
                if source == "ui" or not self.allow_ocr:
                    raise
            self.reads += 1
            if source == "ui" or (
                source == "auto" and (not self.allow_ocr or self.sufficient(controls))
            ):
                self.page.replace(package, controls)
                return
            if not package or not controls:
                package = self.d.foreground()
            if source == "auto" and package and not controls:
                # Empty accessibility trees can be expensive. Probe again after a short interval.
                self.empty_package = package
                self.empty_until = time.monotonic() + 8
        if not self.allow_ocr:
            raise ValueError("截图工具已禁用，不能使用 OCR")
        if not phone_ocr.backend():
            if source == "auto":
                self.page.replace(package, controls)
                self.ocr_warning = phone_ocr.INSTALL_HINT
                return
            raise ValueError(phone_ocr.INSTALL_HINT)
        if not package:
            raise ValueError("无法确定前台应用，暂停识别")
        if any(n.secret for n in controls):
            self.page.replace(package, controls)
            return
        frame = None if native else self.gui("image", self.after_action)
        if frame is None:
            frame = Image.open(BytesIO(capture_phone_png(self.d.serial)))
        else:
            self.ocr.frames += 1
        if controls:
            if self.d.foreground() != package:
                raise ValueError("识别时应用已切换，请重新查看页面")
        size = self.d.frame_size()
        self.observed_size = size
        words = self.ocr.recognize(frame, package, size, self.region)
        if self.d.foreground() != package or self.d.frame_size() != size:
            raise ValueError("识别时应用已切换或画面旋转，请重新查看页面")
        if self.region == "full" and not any(n.secret for n in words):
            hints = self.ocr.proposals(frame, size, words)
            if hints:
                words = words + hints
        hybrid = source == "hybrid" or bool(controls)
        nodes = phone_ocr.merge(controls, words) if hybrid else words
        groups = phone_ocr.sections(frame, size, nodes) if self.region == "full" else {}
        self.page.replace(
            package, nodes, "hybrid" if hybrid else "ocr", sections=groups
        )

    def wait_for_frame(self, delay):
        # Spend the last part of the normal delay sampling existing mirror frames.
        # A blinking caret should not delay OCR. Never request ADB screenshots here.
        interval = 0.06
        stable = 0
        if self.cancel.wait(delay - 2 * interval):
            raise ValueError("操作已提交后停止，请核对页面")
        previous = self.gui("preview", self.after_action)
        for sample in range(6):
            if self.cancel.wait(interval):
                raise ValueError("操作已提交后停止，请核对页面")
            current = self.gui("preview", self.after_action)
            if current is None:
                if sample:
                    return
                continue
            if previous is not None:
                changed = sum(abs(a - b) > 16 for a, b in zip(previous, current))
                # A single quiet interval can be a duplicate mirror frame.
                stable = stable + 1 if changed <= len(current) * 0.01 else 0
                if stable >= 2:
                    return
            previous = current

    def settle(self, *, scrolling=False):
        delay = (
            self.rng.uniform(0.18, 0.35)
            if self.mode == "testing"
            else (0.08 if self.mode == "fast" else 0.22)
        )
        before = self.page.version
        self.after_action = time.monotonic()
        if (
            not scrolling
            and self.use_mirror
            and self.page.source != "ui"
            and self.mode != "fast"
            and self.step["action"] in ("click", "tap", "back")
        ):
            self.wait_for_frame(delay)
        elif self.cancel.wait(delay):
            raise ValueError("操作已提交后停止，请核对页面")
        self.refresh()
        if (
            not scrolling
            and self.page.source != "ui"
            and self.page.version == before
            and self.step["action"] in ("click", "tap", "back", "fill", "open", "home")
        ):
            self.check()
            if self.cancel.wait(0.26):
                raise ValueError("操作后停止，请核对页面")
            self.refresh()
        if (self.d.ui and self.page.source == "ui") or scrolling:
            for _ in range(10 if scrolling else 3):
                v = self.page.version
                if self.cancel.wait(0.18 if scrolling else 0.09):
                    raise ValueError("操作已提交后停止，请核对页面")
                self.refresh()
                if self.page.version == v:
                    break
            else:
                if scrolling:
                    raise ValueError("滚动后页面仍在变化，请重新定位")

    def gesture(self, x, y, x2=None, y2=None, ms=50):
        w, h = self.size
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError("坐标越界")
        self.check()
        end = (x, y) if x2 is None else (x2, y2)
        start = (x / w, y / h)
        self.effect = True
        channel = self.gui("point", (*start, end[0] / w, end[1] / h))
        if channel:
            from .mirror_session import touch

            queue, width, height = channel
            if abs(width / height - w / h) > 0.04:
                raise ValueError("镜像方向尚未同步")

            def send(kind, f):
                queue.put(
                    touch(
                        kind,
                        (x + (end[0] - x) * f) / w,
                        (y + (end[1] - y) * f) / h,
                        width,
                        height,
                    )
                )

            send(0, 0)
            count = 1 if x2 is None else max(2, ms // 20)
            try:
                for i in range(1, count + 1):
                    if self.cancel.wait(ms / count / 1000) or self.paused.is_set():
                        raise ValueError("手势已中断")
                    if count > 1:
                        send(2, i / count)
            finally:
                send(1, i / count)
        elif x2 is None and ms < 100 and self.mode != "testing":
            self.d.shell("input", "tap", x, y)
        else:
            self.d.shell("input", "swipe", x, y, *end, ms)

    def scroll(self, direction, swipe=False, *, seeking=False):
        dx, dy = DIRECTIONS[direction]
        if swipe:
            dx, dy = -dx, -dy
        w, h = self.size
        span = self.rng.uniform(0.18, 0.29) if self.mode == "testing" else 0.23
        if seeking:
            span = 0.135
        self.gesture(
            int(w * (0.5 - dx * span)),
            int(h * (0.5 - dy * span)),
            int(w * (0.5 + dx * span)),
            int(h * (0.5 + dy * span)),
            480
            if seeking
            else (self.rng.randint(290, 460) if self.mode == "testing" else 350),
        )
        self.settle(scrolling=True)

    def locate(self, s):
        op = s["action"]
        target = s["target"]
        end = time.monotonic() + s.get("timeout", 0 if op in ("assert", "find") else 4)
        direction = s.get("direction", "down")
        remaining = s.get("maxScroll", 8 if op == "scroll_to" else 0)
        reverse = "direction" not in s
        package = self.page.package
        scoped = bool(s.get("scope")) and self.page.source != "ui"
        native_checked = False
        seen = set()
        while True:
            self.check()
            if op == "wait_gone" and not any(
                not n.visual for n in self.page.nodes.values()
            ):
                raise ValueError("页面无可识别内容，无法确认目标消失")
            if (
                op == "wait_gone"
                and target.startswith("@")
                and target not in self.page.nodes
            ):
                return
            if scoped and self.page.package != package:
                raise ValueError("分区查找期间应用已切换")
            hits = self.page.matches(target, s.get("scope", ""))
            if (
                scoped
                and not hits
                and not native_checked
                and self.ocr.frames
                and end > time.monotonic()
            ):
                # Mirror compression can obscure the section header. Re-read only.
                native_checked = True
                self.refresh(native=True)
                continue
            if op in ("assert", "wait", "wait_gone") and any(
                n.visual for n in hits.values()
            ):
                raise ValueError("图形候选不能作为文字校验证据")
            if s.get("excludeEditor"):
                hits = {
                    ref: n
                    for ref, n in hits.items()
                    if not n.editable
                    and not (
                        n.confidence is not None
                        and target == self.step.get("text")
                        and (not self.editor_bounds or n.bounds == self.editor_bounds)
                    )
                }
            if op == "wait_gone":
                if not hits:
                    return
            elif hits:
                if op in ("find", "wait", "assert", "scroll_to"):
                    return list(hits)
                if len(hits) > 1:
                    self.candidates = list(hits)[:8]
                    raise ValueError("多个匹配，请指定编号")
                node = next(iter(hits.values()))
                if "禁用" in node.flags:
                    raise ValueError("目标已禁用")
                if node.visual:
                    if (
                        op != "click"
                        or self.batch
                        or (
                            not target.startswith("@")
                            and not (
                                node.label == "图标:搜索" and node.confidence >= 0.87
                            )
                        )
                    ):
                        self.candidates = list(hits)
                        raise ValueError("图形仅为候选，请核对后单步 click @编号")
                    return node
                if not target.startswith(("@", "id=")) and node.label != target:
                    self.candidates = list(hits)[:1]
                    raise ValueError("仅部分匹配，请确认编号")
                return node
            elif remaining:
                remaining -= 1
                seen.add(self.page.scroll_key())
                self.scroll(direction, seeking=True)
                if self.page.package != package:
                    raise ValueError("滚动时应用已切换，停止查找")
                if self.page.scroll_key() in seen:
                    if not reverse:
                        break
                    direction = "up"
                    reverse = False
                    seen.clear()
                continue
            if (
                s.get("scope")
                and op == "click"
                and "timeout" not in s
                and any(n.label == target for n in self.page.nodes.values())
            ):
                break
            if end <= time.monotonic():
                break
            time.sleep(0.2)
            self.refresh()
        self.hint = (
            "已到边界或查找上限，请核对页面和目标原文，必要时 back 返回上级"
            if op == "scroll_to" or s.get("maxScroll")
            else f"当前屏未匹配。列表可用 scroll_to {target[:60]} 双向查找，子页先 back。"
        )
        raise ValueError("等待消失超时" if op == "wait_gone" else "未找到目标")

    def click(self, n, op):
        if n.confidence is not None:
            if not n.secret and n.confidence < 0.65:
                # Re-read once at native resolution. Never retry the gesture itself.
                frame = Image.open(BytesIO(capture_phone_png(self.d.serial)))
                n = self.ocr.confirm(frame, self.page.package, self.size, n)
            if n.secret or n.confidence < 0.65:
                raise ValueError("敏感内容或识别置信度不足，已停止点击")
            if (
                self.d.foreground() != self.page.package
                or self.d.frame_size() != self.size
            ):
                raise ValueError("前台应用或屏幕尺寸已变化，请重新定位")
        left, t, r, b = n.bounds
        x, y = (left + r) // 2, (t + b) // 2
        ms = 550 if op == "long_press" else 50
        if self.mode == "testing":
            x += int((r - left) * self.rng.uniform(-0.15, 0.15))
            y += int((b - t) * self.rng.uniform(-0.15, 0.15))
            ms += self.rng.randint(0, 30)
        if self.batch and re.search(
            r"^(发送|删除|确认支付|付款|允许|转账|提交订单|send|delete|pay|allow)$",
            n.label,
            re.I,
        ):
            raise ValueError("敏感操作已中止，请核实授权并单独执行")
        self.gesture(x, y, ms=ms)
        if op == "double_click":
            time.sleep(0.06)
            self.gesture(x, y)

    def execute(self, s):
        op = s["action"]
        self.text_verified = False
        self.focus_attempted = False
        self.mode = self.override or self.profiles.get(self.page.package, self.default)
        self.check()
        if "draft" in s and self.page.source != "ui" and self.ocr.frames:
            # A blinking caret and mirror compression can hide the draft. Recheck the
            # whole page before any guard, never after dispatching the gesture.
            expected = (s["title"], s["draft"], s["target"])
            if any(len(phone_text.exact(self, text)) != 1 for text in expected):
                package = self.page.package
                self.refresh(native=True)
                if self.page.package != package:
                    raise ValueError("核对期间应用已切换")
        if s.get("title") and "draft" not in s:
            self.size = self.d.size()
            if op in ("assert", "wait"):
                deadline = time.monotonic() + s.get("timeout", 3)
                package = self.page.package
                while (
                    not phone_text.has_title(self, s["title"])
                    and time.monotonic() < deadline
                ):
                    self.check()
                    self.cancel.wait(0.15)
                    self.refresh()
                    if self.page.package != package:
                        raise ValueError("等待标题期间应用已切换")
            phone_text.require_title(self, s["title"])
        if op == "assert" and "draft" in s:
            return phone_text.submit(self, s)
        if op in ("find", "wait", "wait_gone", "assert", "scroll_to"):
            return self.locate(s)
        if op not in ("home", "back", "close") and (
            self.page.package.endswith("permissioncontroller")
            or any(
                re.search(
                    "安全验证|请完成验证|人机验证|异常操作|风险提示|滑动验证", n.label
                )
                for n in self.page.nodes.values()
            )
        ):
            raise ValueError("遇到权限或验证页面，已暂停，请人工处理")
        if "editor" in s and op == "clear":
            return phone_text.edit(self, s)
        if "draft" in s:
            return phone_text.submit(self, s)
        if op in ("open", "close"):
            pkg = self.d.package(s["target"])
            self.check()
            self.effect = True
            if op == "open" and s.get("instance") == "primary":
                self.d.open_primary(pkg)
            elif op == "open":
                self.d.shell(
                    "am",
                    "start",
                    "-W",
                    "-a",
                    "android.intent.action.MAIN",
                    "-c",
                    "android.intent.category.LAUNCHER",
                    "-p",
                    pkg,
                )
            else:
                self.d.shell("am", "force-stop", pkg)
        elif op in KEYS or op == "key":
            self.effect = True
            code = KEYS.get(op, s.get("code"))
            if not self.gui("key", code):
                self.d.shell("input", "keyevent", code)
        elif op in ("swipe", "scroll"):
            self.scroll(s.get("direction", "down"), op == "swipe")
            return
        elif op == "tap":

            def pixel(value, dim):
                return (
                    round(float(value[:-1]) * (dim - 1) / 100)
                    if isinstance(value, str)
                    else value
                )

            self.gesture(pixel(s["x"], self.size[0]), pixel(s["y"], self.size[1]))
        elif op in ("click", "long_press", "double_click"):
            self.click(self.locate(s), op)
        elif op in ("type", "fill", "clear"):
            inputs = [n for n in self.page.nodes.values() if n.editable]
            chosen = self.locate(s) if s.get("target") else None
            if (
                not chosen
                and op == "fill"
                and len(inputs) == 1
                and not inputs[0].secret
            ):
                chosen = inputs[0]
            if not chosen and op == "fill" and not inputs and self.page.source != "ui":
                self.hint = "核对输入区候选，先 click @编号 或 tap x y 聚焦，再检查键盘"
                chosen = phone_text.placeholder(self)
                if chosen:
                    try:
                        phone_text.current(self)
                    except ValueError:
                        if self.keyboard is not False:
                            raise
                    else:
                        chosen = None
            if chosen and not chosen.focused:
                if not chosen.editable and chosen.confidence is None:
                    raise ValueError("目标不是输入控件，请核对后先聚焦")
                if chosen.secret or "禁用" in chosen.flags:
                    raise ValueError("无法自动聚焦敏感或禁用字段")
                package = self.page.package
                self.focus_attempted = True
                self.click(chosen, "click")
                self.settle()
                if self.page.package != package:
                    raise ValueError("聚焦后应用已切换")
                if s.get("title"):
                    phone_text.require_title(self, s["title"])
            fields = [n for n in self.page.nodes.values() if n.editable and n.focused]
            if (
                not fields
                and op == "fill"
                and self.page.source != "ui"
                and not any(n.editable for n in self.page.nodes.values())
            ):
                return phone_text.edit(self, dict(s, editor=s.get("editor", "auto")))
            if len(fields) != 1 or (
                chosen and chosen.editable and fields[0].rid != chosen.rid
            ):
                self.hint = "请核对输入框 bounds，先 click @编号 或 tap x y 聚焦"
                raise ValueError("未找到唯一聚焦输入框")
            field = fields[0]
            value = "" if op == "clear" else s["text"]
            self.check()
            if (
                op == "fill"
                and not field.secret
                and phone_text.field_matches(self, field, value)
            ):
                self.text_verified = True
                return
            if op == "type":
                if field.secret:
                    raise ValueError("敏感字段不使用剪贴板，请手动填写")
                self.effect = True
                if not self.gui("paste", value):
                    raise ValueError("追加输入需开启镜像，或用 fill 替换")
            elif self.mode == "testing" and not field.secret and 1 < len(value) <= 32:
                # Exercise live search/debounce without touching the clipboard.
                for end in range(1, len(value) + 1):
                    self.check()
                    self.effect = True
                    self.d.set_text(field, value[:end])
                    if end < len(value):
                        self.cancel.wait(self.rng.uniform(0.08, 0.18))
                        self.refresh()
                        if not any(
                            n.editable
                            and n.focused
                            and n.rid == field.rid
                            and n.bounds == field.bounds
                            and n.label == value[:end]
                            for n in self.page.nodes.values()
                        ):
                            raise ValueError("输入框已变化，停止逐字测试")
            else:
                self.effect = True
                try:
                    self.d.set_text(field, value)
                    if op == "fill":
                        self.unconfirmed = "输入已执行，尚未确认结果，勿重复输入"
                except (ValueError, RuntimeError):
                    self.settle()
                    if op == "fill" and phone_text.field_matches(self, field, value):
                        self.text_verified = True
                        return
                    raise
        else:
            raise ValueError("未知操作")
        self.settle()
        if (
            op == "open"
            and s.get("instance") == "primary"
            and not self.d.is_primary(pkg)
        ):
            raise ValueError("主实例未确认，已停止")
        if op == "open" and self.page.package == "android":
            choices = [
                ref for ref, n in self.page.nodes.items() if n.rid == "icon" and n.label
            ]
            if len(choices) > 1:
                self.candidates = choices
                raise ValueError("系统要求选择应用实例，请确认使用哪个账号")
        if op in ("open", "close") and (self.page.package == pkg) != (op == "open"):
            raise ValueError("应用状态未确认，请检查当前页面")
        if op == "clear" and not any(
            n.editable and n.focused and n.rid == field.rid and n.empty
            for n in self.page.nodes.values()
        ):
            raise ValueError("已提交清空，未验证到空输入框")
        if op == "home":
            launcher = self.d.launcher()
            if not launcher or launcher != self.page.package:
                raise ValueError("已发送 Home，未确认回到系统桌面")
        if op == "fill" and not field.secret:
            self.text_verified = phone_text.field_matches(self, field, value)
            if self.text_verified:
                self.unconfirmed = ""
                self.visible_draft = value
            else:
                self.unconfirmed = "输入已执行，未核对到完整内容，请勿重复输入"

    def evidence(self, step, matches, before):
        op = step["action"]
        if step.get("checkpoint"):
            matches = self.locate(
                dict(
                    action="wait",
                    target=step["checkpoint"],
                    excludeEditor=op in ("fill", "type"),
                    timeout=step.get("timeout", 4),
                )
            )
        if matches:
            return "verified", [self.page.nodes[r].line(r)[:100] for r in matches[:3]]
        if self.text_verified:
            return "verified", "已看到新增消息气泡" if "draft" in step else "已核对输入"
        if op in ("home", "open", "close", "clear", "wait_gone"):
            return "verified", self.page.package if op in ("open", "home") else op
        if op == "fill":
            if any(
                n.editable and n.focused and not n.secret and n.label == step["text"]
                for n in self.page.nodes.values()
            ):
                return "verified", "输入内容已核对"
        if self.page.version == before:
            return "unchanged", None
        return "executed", None

    def run(self, args, steps, client, defaults):
        self.client = client
        self.reads = 0
        self.ocr.reset_stats()
        self.allow_ocr = "screenshot" not in args.get("_disabled", ())
        self.ocr_warning = ""
        self.source = args.get("source", "auto")
        self.step = steps[0] if steps else args
        self.text_verified = False
        self.effect = self.observed = False
        self.missing = []
        self.unconfirmed = ""
        self.keyboard = None
        self.focused = None
        self.visible_draft = None
        self.editor_bounds = None
        self.region = (
            "full"
            if any(
                "title" in st or "editor" in st or st["action"] == "fill"
                for st in steps
            )
            else args.get("region", "full")
        )
        started = time.monotonic()
        self.batch = len(steps) > 1
        self.running = True
        self.paused.clear()
        self.cancel.clear()
        self.deadline = time.monotonic() + 90
        self.rng = random.Random(args.get("seed"))
        self.default = self.profile or defaults[0]
        self.override = args.get("profile")
        self.mode = self.override or self.default
        self.candidates = []
        self.hint = ""
        mode = args.get("return", "auto" if steps else "compact")
        result = dict(serial=self.d.serial, completed=0)
        previous = self.history.get(client) if self.allow_ocr else None
        try:
            if not self.allow_ocr:
                self.ocr.close()
                self.history.clear()
                if self.source in ("ocr", "hybrid") or mode == "image":
                    raise ValueError("截图工具已禁用")
            if mode == "image" and not steps:
                return self.image(args, result)
            self.refresh()
            last_package = self.page.package
            for i, s in enumerate(steps, 1):
                self.step = s
                self.keyboard = self.focused = self.visible_draft = (
                    self.editor_bounds
                ) = None
                self.gui("progress", f"{i}/{len(steps)} · {s['action']}")
                if s["action"] in (
                    "assert",
                    "tap",
                    "click",
                    "long_press",
                    "double_click",
                    "fill",
                    "clear",
                    "type",
                    "swipe",
                    "scroll",
                    "scroll_to",
                ) or s.get("maxScroll"):
                    self.size = self.d.size()
                if (
                    i > 1
                    and self.d.ui
                    and s["action"]
                    in (
                        "tap",
                        "click",
                        "fill",
                        "type",
                        "clear",
                        "double_click",
                        "long_press",
                    )
                ):
                    self.refresh()
                if (
                    self.batch
                    and s["action"] in ("tap", "key", "double_click")
                    and i > 1
                    and self.page.package != last_package
                    and steps[i - 2]["action"] != "open"
                ):
                    raise ValueError("应用已切换，请先核对新页面")
                last_package = self.page.package
                before = self.page.version
                matches = self.execute(s)
                if self.unconfirmed and not s.get("checkpoint"):
                    result.update(status="executed", hint=self.unconfirmed, completed=i)
                    if i < len(steps):
                        result.update(exitCode=1, stoppedAt=i + 1)
                    break
                status, proof = self.evidence(s, matches, before)
                self.unconfirmed = ""
                result.update(completed=i, status=status)
                result.pop("matches", None)
                if matches and i == len(steps):
                    result["matches"] = matches[:20]
                if mode != "none" and (self.batch or s.get("checkpoint")):
                    entry = dict(step=i, action=s["action"], status=status)
                    if proof:
                        entry["evidence"] = proof
                    result.setdefault("checkpoints", []).append(entry)
            if result.get("status") == "unchanged":
                result["hint"] = "页面未变化，核对候选和焦点，避免重复提交"
            if mode == "image":
                return self.image(args, result)
            if (
                steps
                and steps[-1]["action"] == "find"
                and mode == "auto"
                and not result.get("exitCode")
            ):
                result.update(
                    self.page.output(
                        "compact",
                        target=steps[-1]["target"],
                        scope=steps[-1].get("scope", ""),
                        limit=args.get("limit", 20),
                    )
                )
                return result
            result.update(
                self.page.output(
                    mode,
                    previous,
                    args.get("offset", 0),
                    args.get("limit", 40),
                    args.get("target", "") if not steps else "",
                    args.get("scope", ""),
                )
            )
            if (
                mode in ("compact", "auto", "diff", "full")
                and not args.get("offset")
                and (steps or not args.get("target"))
            ):
                self.history[client] = (self.page.package, self.page.nodes)
        except Exception as exc:
            result.update(
                exitCode=1,
                error=str(exc)[:180]
                if isinstance(exc, ValueError)
                else "设备操作中断，检查连接和权限，勿重复提交",
                candidates=self.candidates,
            )
            result["status"] = "ambiguous" if len(self.candidates) > 1 else "failed"
            result["hint"] = (
                "请核对候选，使用 @编号 定位"
                if self.candidates
                else self.hint or "请先 snapshot 核对页面，已执行的操作不会回滚"
            )
            if self.unconfirmed and not self.step.get("checkpoint"):
                result.update(status="executed", hint=self.unconfirmed, completed=i)
                if i == len(steps):
                    result.pop("exitCode", None)
                    result.pop("error", None)
            if steps and result.get("exitCode"):
                result["stoppedAt"] = min(len(steps), result["completed"] + 1)
            if (
                isinstance(exc, ValueError)
                and mode != "none"
                and self.reads + self.ocr.calls + self.ocr.hits
                and self.observed
                and self.page.source == "ui"
            ):
                result.update(self.page.output("compact", limit=15))
            else:
                self.history.pop(client, None)
        finally:
            self.running = False
            self.last = time.monotonic()
            if steps:
                result.update(
                    sideEffects="possible" if self.effect else "none",
                    safeToRetry=not self.effect,
                )
            if (
                self.step.get("checkpoint")
                and result.get("exitCode")
                and getattr(self, "text_verified", False)
                and self.step.get("action") == "fill"
            ):
                result["inputVerified"] = True
            if self.missing and not self.unconfirmed:
                result["hint"] = "核对 missing 和候选文字，请勿盲目提交"
            if self.missing:
                result["missing"] = self.missing
            if self.observed:
                if (
                    not self.page.nodes
                    and self.page.source == "ui"
                    or self.page.source == "ocr"
                    and self.source == "auto"
                ):
                    result["ui"] = "empty"
                if (
                    (not steps and self.page.source != "ui")
                    or self.step.get("action")
                    in ("fill", "clear", "type", "tap", "click")
                    or "draft" in self.step
                ):
                    phone_text.describe(self, result)
                if (
                    result.get("exitCode")
                    or result.get("status") == "unchanged"
                    or self.unconfirmed
                ):
                    target = self.step.get("target", "")
                    refs = self.candidates
                    if not refs and self.step.get("action") == "fill":
                        hint = phone_text.placeholder(self)
                        refs = [
                            r
                            for r, n in self.page.nodes.items()
                            if n.editable
                            or n is hint
                            or (n.visual and n.role == "FieldHint")
                        ]
                    result.update(
                        self.page.output("summary"),
                        candidates=self.page.candidates(target, refs),
                    )
                    if (
                        any(c.get("source") == "vision" for c in result["candidates"])
                        and not self.effect
                        and self.step.get("action") == "fill"
                    ):
                        result["hint"] = (
                            "空白框仅为候选，核对后 click @编号，确认焦点再 fill"
                        )
                    result["targetVisible"] = None
                    if target:
                        result["targetVisible"] = any(
                            r == target
                            or n.label == target
                            or "id=" + n.rid == target
                            or (n.visual and n.label == "图标:" + target)
                            for r, n in self.page.nodes.items()
                        )
                        if (
                            self.step.get("scope")
                            and result["targetVisible"]
                            and not self.effect
                        ):
                            result["hint"] = "核对候选区域，调整 scope 或使用 @编号"
                    if not result["candidates"]:
                        result["bounds"] = (
                            [0, 0, *self.observed_size] if self.observed_size else None
                        )
            if not self.observed and (result.get("exitCode") or self.unconfirmed):
                result.update(
                    pageUnavailable=True,
                    app=None,
                    targetVisible=None,
                    candidates=[],
                    bounds=None,
                )
            if self.ocr_warning:
                result["hint"] = self.ocr_warning
            if args.get("stats"):
                result["stats"] = dict(
                    elapsedMs=round((self.last - started) * 1000),
                    treeReads=self.reads,
                    ocrCalls=self.ocr.calls,
                    ocrCacheHits=self.ocr.hits,
                    ocrMs=self.ocr.elapsed,
                    visionMs=self.ocr.vision_ms,
                    mirrorFrames=self.ocr.frames,
                    images=int("outputSize" in result),
                    backend="UIAutomator2" if self.d.ui else "ADB",
                )
            self.gui("progress", "")
        return result

    def image(self, args, result):
        image = self.gui("image", None)
        if image is None:
            image = Image.open(BytesIO(capture_phone_png(self.d.serial)))
        result["deviceSize"] = self.d.size()
        result["size"] = image.size
        if "crop" in args:
            x, y, w, h = args["crop"]
            if not w or not h or x + w > image.width or y + h > image.height:
                raise ValueError("裁剪范围无效")
            image = image.crop((x, y, x + w, y + h))
            result["crop"] = args["crop"]
        image.thumbnail((1280, 1280))
        result["outputSize"] = image.size
        buf = BytesIO()
        image.save(buf, format="PNG")
        return ImageContext(result, buf.getvalue())
