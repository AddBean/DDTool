from __future__ import annotations

import sys
from pathlib import Path
from subprocess import list2cmdline

from ddtool.file_tools import FILE_GROUPS
from ddtool.shell_shortcuts import (
    PIN_LABEL, SMART_LABEL, TARGETS, ShortcutConfig, entry_token, pin_targets, smart_sections,
)


OWNER = "com.ddtool.app"
VERB = "DDTool.Shortcuts"
LOCATIONS = {
    "file": r"Software\Classes\*\shell",
    "directory": r"Software\Classes\Directory\shell",
    "background": r"Software\Classes\Directory\Background\shell",
    "desktop": r"Software\Classes\DesktopBackground\Shell",
}


def launch_command(executable: Path, scope: str, entry: str = "") -> str:
    command = list2cmdline([str(executable), "--shell-shortcut", scope, *([f"--entry={entry}"] if entry else [])])
    return command + {"file": ' "%1"', "directory": r' "%1\."', "background": r' "%V\."', "desktop": ""}[scope]


def plain_menu_label(label: str) -> str:
    label = "".join(char for char in label if char.isprintable()).strip().replace("&", "&&")[:80]
    return "＠" + label[1:] if label.startswith("@") else label


def _named_items(sections, names):
    items = []
    for section in sections:
        separate = bool(items)
        for key in section:
            if title := plain_menu_label(names.get(key, "")):
                items.append((entry_token(key), title, separate))
                separate = False
    return items


def menu_groups(config, labels):
    names = {key: value[0] for key, value in TARGETS.items()}
    names.update(labels or {})
    names["actions"] = "打开工作台"
    for group in (*FILE_GROUPS, "file", "directory", "project", "background"):
        yield "smart", group, _named_items(smart_sections(group), names)
        yield "pin", group, _named_items([pin_targets(config, group)], names)


def file_condition(group):
    extensions = (FILE_GROUPS[group][0] if group in FILE_GROUPS else
                  [ext for exts, _ in FILE_GROUPS.values() for ext in exts])
    query = " OR ".join(f'System.FileExtension:="{ext}"' for ext in extensions)
    return f"NOT ({query})" if group == "file" else f"({query})"


def _remove_children(winreg, root, path):
    # Only touch verbs created inside our own cascade. Leave unrelated keys alone.
    shell = path + r"\shell"
    try:
        with winreg.OpenKey(root, shell) as key:
            children = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except FileNotFoundError:
        return
    for name in children:
        if not name.startswith("DDTool."):
            continue
        child = shell + "\\" + name
        try:
            winreg.DeleteKey(root, child + r"\command")
        except FileNotFoundError:
            pass
        winreg.DeleteKey(root, child)
    winreg.DeleteKey(root, shell)


def register_classic(config: ShortcutConfig, executable: Path, *, only_matching: bool = False,
                       labels: dict[str, str] | None = None) -> None:
    import winreg

    root = winreg.HKEY_CURRENT_USER
    desired = {}
    existing = {}
    grouped = list(menu_groups(config, labels)) if config.enabled and config.mode == "pinned" else []
    groups = {(kind, group): items for kind, group, items in grouped}
    icon = f'"{executable}",0'
    for scope, parent in LOCATIONS.items():
        if config.enabled:
            if groups:
                if scope == "file":
                    for group in (*FILE_GROUPS, "file"):
                        if groups.get(("smart", group)):
                            token = entry_token("smart:" + group)
                            desired[rf"{parent}\{VERB}.{token}"] = (scope, SMART_LABEL, "smart", group)
                elif scope == "directory" and groups.get(("smart", "directory")):
                    token = entry_token("smart:directory")
                    desired[rf"{parent}\{VERB}.{token}"] = (scope, SMART_LABEL, "smart", "directory")
                pin_group = "directory" if scope == "directory" else "file" if scope == "file" else "background"
                if groups.get(("pin", pin_group)):
                    token = entry_token("pin:" + pin_group)
                    desired[rf"{parent}\{VERB}.{token}"] = (scope, PIN_LABEL, "pin", pin_group)
            else:
                desired[rf"{parent}\{VERB}"] = (scope, plain_menu_label(config.label), "", "")
        try:
            with winreg.OpenKey(root, parent) as parent_key:
                names = [winreg.EnumKey(parent_key, index) for index in range(winreg.QueryInfoKey(parent_key)[0])]
        except FileNotFoundError:
            continue
        for name in names:
            prefix, _, token = name.rpartition(".")
            if name != VERB and not (prefix == VERB and len(token) == 24 and all(char in "0123456789abcdef" for char in token)):
                continue
            key_path = rf"{parent}\{name}"
            with winreg.OpenKey(root, key_path) as key:
                try:
                    owner = winreg.QueryValueEx(key, "DDToolOwner")[0]
                except FileNotFoundError:
                    owner = None
                if owner != OWNER:
                    if key_path in desired:
                        raise ValueError("同名系统菜单已存在，未覆盖其他注册项。")
                    continue
            existing[key_path] = (scope, "" if name == VERB else token)

    for key_path, (scope, label, kind, group) in desired.items():
        with winreg.CreateKey(root, key_path) as key:
            winreg.SetValueEx(key, "DDToolOwner", 0, winreg.REG_SZ, OWNER)
            winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, plain_menu_label(label))
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, icon)
            if scope in {"directory", "file"}:
                winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Single")
            if group:
                winreg.SetValueEx(key, "Executable", 0, winreg.REG_SZ, str(executable))
                winreg.SetValueEx(key, "SubCommands", 0, winreg.REG_SZ, "")
                if scope == "file" and kind == "smart":
                    winreg.SetValueEx(key, "AppliesTo", 0, winreg.REG_SZ, file_condition(group))
        if group:
            if key_path in existing:
                _remove_children(winreg, root, key_path)
            for index, (token, title, separate) in enumerate(groups[(kind, group)]):
                child = rf"{key_path}\shell\DDTool.{index:04d}"
                with winreg.CreateKey(root, child) as key:
                    winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, title)
                    winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, icon)
                    if separate:
                        winreg.SetValueEx(key, "SeparatorBefore", 0, winreg.REG_SZ, "")
                with winreg.CreateKey(root, child + r"\command") as key:
                    winreg.SetValueEx(key, "", 0, winreg.REG_SZ, launch_command(executable, scope, token))
            continue
        with winreg.CreateKey(root, rf"{key_path}\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, launch_command(executable, scope))

    for key_path in existing.keys() - desired.keys():
        scope, token = existing[key_path]
        command_path = rf"{key_path}\command"
        with winreg.OpenKey(root, key_path) as key:
            try:
                owner_exe = winreg.QueryValueEx(key, "Executable")[0]
            except FileNotFoundError:
                owner_exe = None
        if owner_exe:
            if only_matching and owner_exe != str(executable):
                continue
            _remove_children(winreg, root, key_path)
        elif only_matching:
            try:
                with winreg.OpenKey(root, command_path) as key:
                    if winreg.QueryValueEx(key, "")[0] != launch_command(executable, scope, token):
                        continue
            except FileNotFoundError:
                continue
        try:
            winreg.DeleteKey(root, command_path)
        except FileNotFoundError:
            pass
        winreg.DeleteKey(root, key_path)

    if not only_matching and config.enabled and getattr(sys, "frozen", False):
        from ddtool.windows_menu import KEY
        with winreg.CreateKey(root, KEY) as key:
            # The native handler selects one section, never a command line.
            smart, pins = [], []
            for kind, group, items in grouped:
                if not items:
                    continue
                selector = "|".join(FILE_GROUPS[group][0]) if group in FILE_GROUPS else group
                bucket = smart if kind == "smart" else pins
                bucket.append(":" + selector)
                # Tab after the fixed-width token marks the first item of a new section.
                bucket.extend(token + ("\t" if separate else "") + title for token, title, separate in items)
            winreg.SetValueEx(key, "Entries", 0, winreg.REG_MULTI_SZ, smart)
            winreg.SetValueEx(key, "PinEntries", 0, winreg.REG_MULTI_SZ, pins)


def apply_registration(config: ShortcutConfig, executable: Path, *, only_matching: bool = False,
                       labels: dict[str, str] | None = None) -> str:
    from ddtool import windows_menu

    register_classic(config, executable, only_matching=only_matching, labels=labels)
    if windows_menu.supported() and getattr(sys, "frozen", False):
        try:
            windows_menu.synchronize(executable, plain_menu_label(config.label) if config.enabled else "",
                                     only_matching=only_matching)
        except (OSError, ValueError) as exc:
            if not config.enabled:
                raise
            return f"经典菜单已启用，请右键点“显示更多选项”。一级菜单不可用：{exc}"
    return ""
