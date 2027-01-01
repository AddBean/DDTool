from __future__ import annotations

import ctypes
import os
import plistlib
import re
import shlex
import sys
import tempfile
from functools import cache
from pathlib import Path
from uuid import uuid4

from ddtool.file_tools import FILE_GROUPS
from ddtool.shell_shortcuts import PIN_LABEL, SMART_LABEL, TARGETS, ShortcutConfig, entry_token, menu_targets


WORKFLOW_NAME = "DDTool Folder Shortcuts.workflow"
OWNER = "com.ddtool.app.folder-shortcuts"
FILE_INPUT = "com.apple.Automator.fileSystemObject"


@cache
def _file_type(extension: str) -> str:
    # Ask Launch Services for the local UTI, including third-party associations.
    if sys.platform != "darwin":
        return ""
    core = ctypes.CDLL("/System/Library/Frameworks/CoreServices.framework/CoreServices")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ptr = ctypes.c_void_p
    utf8 = 0x08000100
    cf.CFStringCreateWithCString.argtypes = [ptr, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFStringCreateWithCString.restype = ptr
    cf.CFStringGetCString.argtypes = [ptr, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    cf.CFStringGetCString.restype = ctypes.c_bool
    cf.CFRelease.argtypes = [ptr]
    cf.CFRelease.restype = None
    create = core.UTTypeCreatePreferredIdentifierForTag
    create.argtypes = [ptr, ptr, ptr]
    create.restype = ptr
    tag = ptr.in_dll(core, "kUTTagClassFilenameExtension")
    suffix = cf.CFStringCreateWithCString(None, extension[1:].encode(), utf8)
    if not suffix:
        return ""
    uti = create(tag, suffix, None)
    cf.CFRelease(suffix)
    if not uti:
        return ""
    try:
        result = ctypes.create_string_buffer(512)
        return result.value.decode() if cf.CFStringGetCString(uti, result, len(result), utf8) else ""
    finally:
        cf.CFRelease(uti)


def finder_targets(config):
    types = {}
    for group, (extensions, _) in FILE_GROUPS.items():
        identifiers = {uti for ext in extensions if (uti := _file_type(ext))}
        for target in menu_targets(config, group, compact=True):
            if not target.startswith("tool:"):
                types[target] = {"public.item"}
                continue
            key = target[5:]
            if key not in {"zip", "sha256"} and identifiers:
                types.setdefault(target, set()).update(identifiers)
    types.update({"tool:manifest": {"public.folder"}, "tool:zip": {"public.item"},
                  "tool:sha256": {"public.data"}, "tools": {"public.item"}})
    return types


def write_workflow(destination: Path, label: str, launcher: list[str], owner: str = OWNER,
                   file_types: tuple[str, ...] = ("public.item",)) -> None:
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
            "NSSendFileTypes": list(file_types),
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
            names = {key: item[0] for key, item in TARGETS.items()}
            names.update(labels or {})
            names["tools"] = "全部适用操作"
            used = set()
            for key, types in finder_targets(config).items():
                if key not in names:
                    continue
                token = entry_token(key)
                prefix = SMART_LABEL if key == "tools" or key.startswith("tool:") else PIN_LABEL
                title = f"{prefix} · {names[key].replace('/', '／')}"
                label = title
                index = 1
                while label in used:
                    index += 1
                    label = f"{title} ({index})"
                used.add(label)
                desired[services / f"DDTool-{token}.workflow"] = (
                    label, [*launcher, f"--entry={token}"], f"{OWNER}.{token}", tuple(sorted(types))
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
