"""Menu paths and ordered tray menu tree for quick actions."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .quick_actions import QuickAction


DEFAULT_MENU_NAME = "快捷操作"
LEGACY_SYSTEM_SHORTCUTS_MENU = "系统快捷"
SYSTEM_COMMANDS_MENU = "系统命令"
SYSTEM_SHORTCUTS_MENU = SYSTEM_COMMANDS_MENU  # 兼容旧导入名
SETTINGS_MENU = "工具设置"
RESERVED_TOP_MENUS = frozenset({"退出", SETTINGS_MENU})
BUILTIN_TOP_MENUS = (DEFAULT_MENU_NAME, "手机操作", SYSTEM_COMMANDS_MENU, SETTINGS_MENU)
FIXED_TRAY_MENUS = ("手机操作", SYSTEM_COMMANDS_MENU, DEFAULT_MENU_NAME, SETTINGS_MENU, "退出")
LOCKED_MENU_ROOTS = frozenset({SYSTEM_COMMANDS_MENU, "手机操作"})


class MenuTree:
    def __init__(self) -> None:
        self.children: dict[str, MenuTree] = {}
        self.entries: list[tuple[str, Any]] = []

    @property
    def has_items(self) -> bool:
        return bool(self.entries)

    def add(self, parts: tuple[str, ...], action: QuickAction) -> None:
        if not parts:
            self.entries.append(("action", action))
            return
        head, *tail = parts
        if head not in self.children:
            self.children[head] = MenuTree()
            self.entries.append(("menu", head))
        self.children[head].add(tuple(tail), action)


def parse_menu_path(raw: str) -> tuple[str, ...]:
    text = (raw or "").replace("\\", "/")
    parts = tuple(part.strip() for part in text.split("/") if part.strip())
    if parts and parts[0] == DEFAULT_MENU_NAME:
        return parts[1:]
    return parts


def normalize_menu_path(raw: str) -> str:
    return "/".join(parse_menu_path(raw))


def split_location(raw: str) -> tuple[str, str]:
    parts = parse_menu_path(raw)
    if not parts:
        return "", ""
    return parts[-1], "/".join(parts[:-1])


def action_menu_parts(action: QuickAction) -> tuple[str, ...]:
    return parse_menu_path(action.menu_path)


def action_full_path(action: QuickAction) -> str:
    parts = action_menu_parts(action)
    if not parts:
        return action.name
    return "/".join((*parts, action.name))


def collect_menu_paths(actions: list[QuickAction]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def _add(path: str) -> None:
        if path and path not in seen:
            seen.add(path)
            found.append(path)

    _add(SYSTEM_COMMANDS_MENU)
    for action in actions:
        parts = parse_menu_path(action.menu_path)
        for index in range(len(parts)):
            _add("/".join(parts[: index + 1]))
    return found


def build_action_tree(actions: list[QuickAction]) -> MenuTree:
    root = MenuTree()
    for action in actions:
        root.add(action_menu_parts(action), action)
    return root
