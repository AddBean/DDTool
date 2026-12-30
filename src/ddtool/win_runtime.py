"""Windows package checks shared by the build, frozen app and update worker."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

MANIFEST = "ddtool-runtime.json"
REQUIRED = {
    "PySide6/QtWidgets.pyd", "PySide6/Qt6Widgets.dll", "PySide6/Qt6Core.dll",
    "PySide6/Qt6Gui.dll", "PySide6/pyside6.abi3.dll", "shiboken6/shiboken6.abi3.dll",
    "PySide6/MSVCP140.dll", "PySide6/MSVCP140_1.dll", "VCRUNTIME140.dll",
    "VCRUNTIME140_1.dll", "python3.dll", "ddtool-version.txt",
}
_dll_handles = []


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_manifest(root: Path) -> None:
    files = set(REQUIRED)
    for folder in (root, root / "PySide6", root / "shiboken6"):
        for item in folder.iterdir():
            if item.suffix.lower() in (".dll", ".pyd") and item.name.lower().startswith(
                ("qt", "msvcp", "vcruntime", "concrt", "pyside", "shiboken", "python")
            ):
                files.add(item.relative_to(root).as_posix())
    checks = {name: digest(root / name) for name in sorted(files)}
    (root / MANIFEST).write_text(json.dumps(checks, indent=2), encoding="utf-8")


def verify(root: Path) -> int:
    checks = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(checks, dict) or not REQUIRED.issubset(checks):
        raise ValueError("Windows 运行库清单不完整")
    for name, expected in checks.items():
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()) or digest(path) != expected:
            raise ValueError(f"运行库校验失败：{name}")
    return len(checks)


def child_environment(root: Path) -> dict[str, str]:
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    roots = {root.resolve(), Path(getattr(sys, "_MEIPASS", root)).resolve()}

    def bundled(value: str) -> bool:
        path = Path(value.strip('"'))
        return path.is_absolute() and any(path.is_relative_to(base) for base in roots)

    for key in ("PATH", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        if key in env:
            parts = [part for part in env[key].split(os.pathsep) if not bundled(part)]
            if parts:
                env[key] = os.pathsep.join(parts)
            else:
                del env[key]
    return env


def log_startup(message: str) -> None:
    try:
        directory = Path(os.environ["APPDATA"]) / "DDTool" / "updates"
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "startup.log").open("a", encoding="utf-8") as log:
            log.write(f"{datetime.now().isoformat(timespec='seconds')} {message}\n")
    except (KeyError, OSError):
        pass


def prepare_startup() -> None:
    root = Path(sys._MEIPASS)
    try:
        version = (root / "ddtool-version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        version = "unknown"
    log_startup(f"version={version} exe={sys.executable} runtime={root}")
    if os.environ.get("DDTOOL_UPDATE_JOB"):
        count = verify(root)
        log_startup(f"Verified {count} runtime files")
    # Keep the handles alive for delayed imports and plugins, including when
    # launched by a worker predating the environment cleanup.
    for directory in (root, root / "PySide6", root / "shiboken6"):
        _dll_handles.append(os.add_dll_directory(str(directory)))
    # Resolve Qt from this build before other extensions can load similarly
    # named libraries. A loader failure now identifies the first failing DLL.
    for name in ("Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll"):
        path = root / "PySide6" / name
        try:
            _dll_handles.append(ctypes.WinDLL(str(path)))
        except OSError:
            log_startup(f"Failed to load {path}")
            raise


def startup_failure() -> None:
    log_startup(traceback.format_exc())
    try:
        count = verify(Path(sys._MEIPASS))
        log_startup(f"Verified {count} runtime files after startup failure")
    except Exception:
        log_startup(traceback.format_exc())


if __name__ == "__main__":
    write_manifest(Path(sys.argv[1]))
