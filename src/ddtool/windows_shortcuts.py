from __future__ import annotations

import sys
from pathlib import Path
from subprocess import list2cmdline

from ddtool.shell_shortcuts import ShortcutConfig, entry_token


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


def register_classic(config: ShortcutConfig, executable: Path, *, only_matching: bool = False,
                       labels: dict[str, str] | None = None) -> None:
    import winreg

    root = winreg.HKEY_CURRENT_USER
    desired = {}
    existing = {}
    labels = labels or {}
    entries = []
    for scope, parent in LOCATIONS.items():
        if config.enabled:
            if config.mode == "pinned":
                for target in config.targets:
                    if target in labels:
                        token = entry_token(target)
                        label = plain_menu_label(labels[target]) or plain_menu_label(config.label)
                        if scope == "file":
                            entries.append(token + label)
                        desired[rf"{parent}\{VERB}.{token}"] = (scope, label, token)
            else:
                desired[rf"{parent}\{VERB}"] = (scope, plain_menu_label(config.label), "")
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

    for key_path, (scope, label, token) in desired.items():
        with winreg.CreateKey(root, key_path) as key:
            winreg.SetValueEx(key, "DDToolOwner", 0, winreg.REG_SZ, OWNER)
            winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, label)
            if scope in {"directory", "file"}:
                winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Single")
        with winreg.CreateKey(root, rf"{key_path}\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, launch_command(executable, scope, token))

    for key_path in existing.keys() - desired.keys():
        scope, token = existing[key_path]
        command_path = rf"{key_path}\command"
        if only_matching:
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
            # Fixed-width entry token followed by the display name. Never store commands here.
            winreg.SetValueEx(key, "Entries", 0, winreg.REG_MULTI_SZ, entries)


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
