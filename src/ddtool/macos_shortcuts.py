from __future__ import annotations

import ctypes
import os
import plistlib
import re
import shlex
import tempfile
from pathlib import Path
from uuid import uuid4

from ddtool.shell_shortcuts import TARGETS, ShortcutConfig, entry_token


WORKFLOW_NAME = "DDTool Folder Shortcuts.workflow"
OWNER = "com.ddtool.app.folder-shortcuts"
FILE_INPUT = "com.apple.Automator.fileSystemObject"


def write_workflow(destination: Path, label: str, launcher: list[str], owner: str = OWNER) -> None:
    contents = destination / "Contents"
    contents.mkdir(parents=True)
    metadata = {
        "CFBundleIdentifier": owner,
        "CFBundleName": label,
        "CFBundleVersion": "1",
        "NSServices": [{
            "NSMenuItem": {"default": label},
            "NSMessage": "runWorkflowAsService",
            "NSRequiredContext": {"NSApplicationIdentifier": "com.apple.finder"},
            "NSSendFileTypes": ["public.item"],
        }],
    }
    workflow = {
        "AMApplicationVersion": "2.10",
        "AMDocumentVersion": "2",
        "connectors": {},
        "actions": [{"action": {
            "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action",
            "ActionName": "Run Shell Script",
            "BundleIdentifier": "com.apple.RunShellScript",
            "AMActionVersion": "2.0.3",
            "ActionParameters": {
                "CheckedForUserDefaultShell": True,
                "COMMAND_STRING": f'if [ "$#" -eq 1 ] && {{ [ -d "$1" ] || [ -f "$1" ]; }}; then\n  exec {shlex.join(launcher)} "$1"\nfi',
                "inputMethod": 1,
                "shell": "/bin/sh",
                "source": "",
            },
            "AMAccepts": {"Container": "List", "Optional": True, "Types": ["com.apple.cocoa.string"]},
            "AMProvides": {"Container": "List", "Types": ["com.apple.cocoa.string"]},
            "InputUUID": str(uuid4()),
            "OutputUUID": str(uuid4()),
            "UUID": str(uuid4()),
        }}],
        "workflowMetaData": {
            "serviceApplicationBundleID": "com.apple.finder",
            "serviceApplicationPath": "/System/Library/CoreServices/Finder.app",
            "serviceInputTypeIdentifier": FILE_INPUT,
            "serviceOutputTypeIdentifier": "com.apple.Automator.nothing",
            "serviceProcessesInput": False,
            "workflowTypeIdentifier": "com.apple.Automator.servicesMenu",
        },
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(metadata))
    (contents / "document.wflow").write_bytes(plistlib.dumps(workflow))


def _owned(path: Path, owner: str) -> bool:
    contents = path / "Contents"
    info = contents / "Info.plist"
    try:
        return not any(item.is_symlink() for item in (path, contents, info)) and (
            plistlib.loads(info.read_bytes()).get("CFBundleIdentifier") == owner
        )
    except (OSError, ValueError, AttributeError, plistlib.InvalidFileException):
        return False


def apply_registration(config: ShortcutConfig, executable: Path, services: Path | None = None,
                       *, labels: dict[str, str] | None = None) -> None:
    services = services if services is not None else Path.home() / "Library" / "Services"
    desired = {}
    if config.enabled:
        bundle = executable.parents[2] if len(executable.parents) >= 3 else executable
        if bundle.suffix != ".app" or executable.parent != bundle / "Contents" / "MacOS":
            raise ValueError("请将豆荚工具放入“应用程序”后再开启 Finder 入口。")
        if str(bundle).startswith("/Volumes/") or "AppTranslocation" in bundle.parts:
            raise ValueError("请退出应用，从“应用程序”重新打开后再开启 Finder 入口。")
        services.mkdir(parents=True, exist_ok=True)
        launcher = ["/usr/bin/open", "-n", "-a", str(bundle), "--args", "--shell-shortcut", "finder"]
        if config.mode == "pinned":
            names = labels if labels is not None else {key: item[0] for key, item in TARGETS.items()}
            used = set()
            for key in config.targets:
                if key not in names:
                    continue
                token = entry_token(key)
                title = names[key].replace("/", "／")
                label = title
                index = 1
                while label in used:
                    index += 1
                    label = f"{title} ({index})"
                used.add(label)
                desired[services / f"DDTool-{token}.workflow"] = (
                    label, [*launcher, f"--entry={token}"], f"{OWNER}.{token}"
                )
        else:
            desired[services / WORKFLOW_NAME] = (config.label, launcher, OWNER)
    elif not services.exists():
        return

    existing = set()
    for path in services.iterdir():
        match = re.fullmatch(r"DDTool-([a-f0-9]{24})[.]workflow", path.name)
        if not match and path.name != WORKFLOW_NAME:
            continue
        if _owned(path, f"{OWNER}.{match[1]}" if match else OWNER):
            existing.add(path)
    if any(path not in existing and (path.exists() or path.is_symlink()) for path in desired):
        raise ValueError("同名 Finder 快捷操作已存在，未覆盖其他工作流。")
    if not existing and not desired:
        return

    # Stage the entire set before replacing any registered service.
    with tempfile.TemporaryDirectory(dir=services) as directory:
        staging = Path(directory)
        backup = staging / "previous"
        backup.mkdir()
        for path, args in desired.items():
            write_workflow(staging / path.name, *args)
        installed = []
        try:
            for path in existing:
                os.replace(path, backup / path.name)
            for path in desired:
                os.replace(staging / path.name, path)
                installed.append(path)
        except OSError:
            for path in installed:
                os.replace(path, staging / path.name)
            for path in backup.iterdir():
                os.replace(path, services / path.name)
            raise
    _refresh_services()


def _refresh_services() -> None:
    framework = ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
    refresh = framework.NSUpdateDynamicServices
    refresh.argtypes = []
    refresh.restype = None
    refresh()
