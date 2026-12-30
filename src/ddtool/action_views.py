"""Build QML rows from quick actions without touching Qt settings or signals."""

from . import cron, quick_actions as actions, triggers
from .action_hierarchy import ActionHierarchy, builtin_group


def action_items(entries: list[actions.QuickAction]) -> list[dict]:
    direct = {
        preset.id: preset.command
        for preset in actions.DEFAULT_QUICK_ACTIONS
        if preset.id
        in {
            "preset-phone-screenshot",
            "preset-keep-awake",
            "preset-finder-macos",
            "preset-downloads-macos",
            "preset-applications-macos",
            "preset-network-settings-macos",
            "preset-activity-monitor",
            "preset-taskmgr",
        }
    }
    return [
        {
            "direct": direct.get(action.id) == action.command,
            "key": action.id,
            "name": action.name,
            "group": action.menu_path or "未分组",
            "menuPath": action.menu_path,
            "location": actions.action_full_path(action),
            "command": action.command,
            "shell": action.shell,
            "terminal": action.terminal,
            "keepTerminal": action.keep_terminal,
            "hotkey": action.hotkey,
            "runOnStartup": action.run_on_startup,
            "schedule": action.schedule,
            "events": list(action.events),
            "eventLabel": " · ".join(triggers.LABELS[e] for e in action.events),
            "scheduleLabel": cron.describe(action.schedule) if action.schedule else "",
            "preset": action.id.startswith("preset-"),
            "builtin": action.command.startswith("ddtool:"),
        }
        for action in entries
    ]


def _group_row(key, parent, depth, name, group, *, preset):
    return {
        "treeKey": key, "parentKey": parent, "depth": depth, "key": "",
        "groupRow": True, "name": name, "preset": preset, "group": group,
    }


def action_tree(action_rows: list[dict], hierarchy: ActionHierarchy) -> list[dict]:
    rows = [_group_row("u:", "", 0, "自定义操作", "", preset=False)]
    items = {item["key"]: item for item in action_rows}
    for key, parent, depth in hierarchy.walk():
        item = items.get(key[2:]) if key.startswith("a:") else None
        if item is None:
            name = key.rsplit("/", 1)[-1] if "/" in key else key[2:]
            rows.append(_group_row(key, parent or "u:", depth + 1, name, key[2:], preset=False))
        else:
            rows.append({**item, "treeKey": key, "parentKey": parent or "u:",
                         "depth": depth + 1, "groupRow": False})

    rows.append(_group_row("b:", "", 0, "内置工具", "", preset=True))
    categories = {}
    for item in items.values():
        if item["preset"]:
            categories.setdefault(builtin_group(item["key"]), []).append(item)
    for name, entries in categories.items():
        parent = f"b:{name}"
        rows.append(_group_row(parent, "b:", 1, name, name, preset=True))
        rows.extend({**item, "treeKey": f"a:{item['key']}", "parentKey": parent, "depth": 2,
                     "groupRow": False, "group": name} for item in entries)
    return rows


def shell_targets(entries: list[actions.QuickAction], targets: dict) -> list[dict]:
    return [{"key": key, "label": label, "detail": detail} for key, (label, detail) in targets.items()] + [
        {
            "key": f"action:{action.id}",
            "label": action.name,
            "detail": builtin_group(action.id)
            if action.id.startswith("preset-")
            else action.menu_path or "自定义操作",
        }
        for action in entries
    ]
