"""Short, local Android snapshots. Never expose the original hierarchy."""

from dataclasses import dataclass
import re
import xml.etree.ElementTree as ET


@dataclass(frozen=True)
class Node:
    label: str
    rid: str
    role: str
    bounds: tuple
    flags: tuple
    scope: str
    editable: bool
    focused: bool
    secret: bool
    empty: bool
    confidence: float | None = None

    @property
    def visual(self):
        return self.confidence is not None and self.role in ("Icon", "FieldHint")

    def near(self, other):
        if self.label != other.label or self.visual != other.visual:
            return False
        tolerance = max(2, min(24, (self.bounds[3] - self.bounds[1]) // 3))
        return all(abs(a - b) <= tolerance for a, b in zip(self.bounds, other.bounds))

    def line(self, ref):
        name = self.label or ("id=" + self.rid if self.rid else self.role)
        return f"{ref} {name}" + "".join(f" [{s}]" for s in self.flags)


def parse(xml):
    root = ET.fromstring(xml)
    nodes = []
    package = ""
    seen = set()

    def visit(item, scope="", clickable=False):
        nonlocal package
        if item.get("visible-to-user") == "false":
            return
        package = package or item.get("package", "")
        role = item.get("class", "").split(".")[-1]
        rid = item.get("resource-id", "").split("/")[-1]
        editable = role.endswith("EditText") or item.get("editable") == "true"
        secret = item.get("password") == "true" or bool(
            re.search("password|passcode|otp|验证码|密码", rid, re.I)
        )
        raw = item.get("text") or item.get("content-desc") or item.get("hint", "")
        if secret or re.search(
            r"(验证码|校验码|动态码|verification code).*\d|\d.*(验证码|校验码|动态码|verification code)",
            raw,
            re.I,
        ):
            secret = True
            raw = "敏感内容"
        label = " ".join(raw.split())[:160]
        if re.fullmatch(r"\d{4,8}", label) and ("验证码" in scope or editable):
            secret = True
            label = "敏感内容"
        coords = tuple(map(int, re.findall(r"-?\d+", item.get("bounds", ""))))
        own = item.get("clickable") == "true"
        scroll = item.get("scrollable") == "true"
        focused = item.get("focused") == "true"
        flags = []
        if editable:
            flags.append("输入" + ("·焦点" if focused else ""))
        if scroll:
            flags.append("可滚动")
        if item.get("checkable") == "true":
            flags.append("开启" if item.get("checked") == "true" else "关闭")
        if item.get("selected") == "true":
            flags.append("选中")
        if item.get("enabled") == "false":
            flags.append("禁用")
        if not (clickable or own or editable or scroll):
            flags.append("文本")
        if (
            len(coords) == 4
            and coords[2] > max(coords[0], 0)
            and coords[3] > max(coords[1], 0)
        ):
            key = (label or rid or role, coords)
            if (
                label
                or editable
                or scroll
                or (own and not len(item))
                or item.get("checkable") == "true"
            ) and key not in seen:
                seen.add(key)
                nodes.append(
                    Node(
                        label,
                        rid,
                        role,
                        coords,
                        tuple(flags),
                        scope,
                        editable,
                        focused,
                        secret,
                        editable and not secret and not item.get("text"),
                    )
                )
        child_scope = (scope + " " + (label or rid)).strip()[-180:]
        for child in item:
            visit(child, child_scope, own or clickable)

    visit(root)
    return package, nodes


class Page:
    def __init__(self, new_ref):
        self.new_ref = new_ref
        self.nodes = {}
        self.package = ""
        self.version = 0
        self.source = "ui"
        self.sections = {}

    def update(self, xml):
        self.replace(*parse(xml))

    def replace(self, package, nodes, source="ui", *, sections=None):
        self.sections = sections or {}
        self.source = source
        if package == self.package and list(self.nodes.values()) == nodes:
            return

        # MIUI retains underlying rows while an overlay takes focus.
        def editor(rows):
            return [(n.rid, n.bounds) for n in rows if n.editable and n.focused]

        old = (
            {node: ref for ref, node in self.nodes.items()}
            if package == self.package and editor(nodes) == editor(self.nodes.values())
            else {}
        )
        remaining = {n: r for n, r in old.items() if n.confidence is not None}
        updated = {}
        for n in nodes:
            ref = old.get(n)
            if n.confidence is not None:
                # Compressed frames can move a text box a few pixels between reads.
                near = [other for other in remaining if n.near(other)]
                if len(near) == 1:
                    ref = remaining.pop(near[0])
                elif len(near) > 1:
                    ref = None
            updated[ref or self.new_ref()] = n
        if self.package != package or list(self.nodes) != list(updated):
            self.version += 1
        self.nodes = updated
        self.package = package

    def scroll_key(self):
        # Ignore changing coordinates, clocks and overscroll animations.
        return tuple(
            (n.rid, n.label)
            for n in self.nodes.values()
            if not n.visual and n.label and not re.fullmatch(r"\d+:\d+(:\d+)?", n.label)
        )

    def section(self, n):
        if n in self.sections:
            return self.sections[n]
        # Prefer structural parents. Flat lists often indent rows below a heading.
        x, y, _, b = n.bounds
        above = [
            a
            for a in self.nodes.values()
            if not a.visual
            and a.label
            and not a.secret
            and a.bounds[3] <= y
            and a.bounds[0] <= x + 8
        ]
        for a in sorted(above, key=lambda a: a.bounds[3], reverse=True):
            left, top, _, bottom = a.bounds
            if (
                left < x - 8
                or ("文本" in a.flags and "文本" not in n.flags)
                or bottom - top > (b - y) * 1.2
            ):
                return a.label
        return ""

    def row_label(self, n):
        # A trailing action belongs to the leading label on the same baseline.
        # Require substantial overlap in both directions to exclude tall containers.
        x, y, _, b = n.bounds

        def aligned(a):
            _, top, right, bottom = a.bounds
            return (
                right <= x
                and a.label
                and not a.secret
                and not a.visual
                and not a.editable
                and min(bottom, b) - max(top, y) >= 0.6 * max(bottom - top, b - y)
            )

        return min(
            (a for a in self.nodes.values() if aligned(a)),
            key=lambda a: a.bounds[0],
            default=None,
        )

    def within(self, n, scope):
        def norm(text):
            return re.sub(
                r"[（(]\d+[）)]$", "", "".join(text.split()).rstrip("：:")
            ).casefold()

        key = norm(scope)
        if not key:
            return False
        if scope in n.scope or key == norm(n.scope):
            return True
        row = self.row_label(n)
        if row:
            if norm(row.label) == key:
                return row.confidence is None or row.confidence >= 0.65
            # A preceding row is not a heading for the next row's action.
            return key == norm(self.section(row))
        if n in self.sections:
            return key == norm(self.sections[n])
        # A section heading can share its left margin with its first item.
        above = [
            a
            for a in self.nodes.values()
            if not a.visual and a.label and not a.secret and a.bounds[3] <= n.bounds[1]
        ]
        prev = max(above, key=lambda a: a.bounds[3], default=None)
        if (
            prev
            and norm(prev.label) == key
            and prev.bounds[0] <= n.bounds[0] + 8
            and n.bounds[1] - prev.bounds[3] <= 4 * (n.bounds[3] - n.bounds[1])
        ):
            return True
        return key == norm(self.section(n))

    def display_scope(self, n):
        if n.scope:
            return n.scope
        row = self.row_label(n)
        return row.label if row else self.sections.get(n, "")

    def candidates(self, target="", refs=()):
        rows = list(self.nodes.items())
        rows.sort(
            key=lambda item: (
                item[0] not in refs,
                item[0] != target and item[1].label != target,
                not (item[1].editable or (target and target in item[1].label)),
            )
        )
        out = []
        for ref, n in rows[: min(8, len(refs)) if refs else 6]:
            x, y, r, b = n.bounds
            out.append(
                dict(
                    ref=ref,
                    label=n.label or n.rid or n.role,
                    confidence=n.confidence,
                    **(dict(source="vision", role=n.role) if n.visual else {}),
                    bounds=n.bounds,
                    center=[(x + r) // 2, (y + b) // 2],
                    scope=self.display_scope(n) or self.section(n),
                )
            )
        return out

    def matches(self, target, scope=""):
        if target.startswith("@"):
            if target not in self.nodes:
                raise ValueError("元素编号已失效，请重新查看快照")
            return (
                {target: self.nodes[target]}
                if not scope or self.within(self.nodes[target], scope)
                else {}
            )
        exact = {}
        partial = {}
        visual = {}
        for ref, n in self.nodes.items():
            if scope and not target.startswith("id=") and target not in n.label:
                continue
            if scope and not self.within(n, scope):
                continue
            if n.visual:
                if target == n.label or (
                    n.role == "Icon" and n.label == "图标:" + target
                ):
                    visual[ref] = n
                continue
            if target.startswith("id="):
                if n.rid == target[3:].split("/")[-1]:
                    exact[ref] = n
            elif target == n.label:
                exact[ref] = n
            elif target in n.label and (not scope or n.confidence is None):
                partial[ref] = n
        return exact or visual or partial

    def output(self, mode, previous=None, offset=0, limit=40, target="", scope=""):
        if mode == "none":
            return {}
        result = dict(app=self.package, version=self.version, source=self.source)
        if mode == "summary":
            return result
        rows = self.matches(target, scope) if target else self.nodes
        lines = [n.line(r) for r, n in rows.items()]
        if previous and mode in ("auto", "diff") and not target and not offset:
            app, old = previous
            changes = ["- " + r for r in old if r not in rows] + [
                "+ " + n.line(r) for r, n in rows.items() if r not in old
            ]
            if app == self.package and len(changes) <= min(len(rows), limit):
                return dict(result, diff=changes)
        if mode == "full":
            lines = [
                dict(
                    ref=r,
                    label=n.label,
                    id=n.rid,
                    role=n.role,
                    center=[
                        (n.bounds[0] + n.bounds[2]) // 2,
                        (n.bounds[1] + n.bounds[3]) // 2,
                    ],
                    **(
                        {"clickable": True}
                        if not n.label
                        and "文本" not in n.flags
                        and "可滚动" not in n.flags
                        and not n.editable
                        else {}
                    ),
                    bounds=n.bounds,
                    state=n.flags,
                    scope=self.display_scope(n),
                    **(
                        dict(
                            source="vision" if n.visual else "ocr",
                            confidence=n.confidence,
                        )
                        if n.confidence is not None
                        else {}
                    ),
                )
                for r, n in rows.items()
            ]
        if offset:
            result["offset"] = offset
        result["elements"] = lines[offset : offset + limit]
        if len(lines) > offset + limit:
            result["nextOffset"] = offset + limit
        if not self.nodes:
            result["hint"] = "无控件，可显式请求 image"
        return result
