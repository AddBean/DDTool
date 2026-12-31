"""Standalone update worker. Only the standard library is bundled here."""
from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from queue import SimpleQueue
from typing import Callable
from pathlib import Path


def wait_for_exit(pid: int) -> None:
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            if ctypes.get_last_error() == 87:
                return
            raise ctypes.WinError()
        try:
            if kernel.WaitForSingleObject(ctypes.c_void_p(handle), 60000) == 0:
                return
        finally:
            kernel.CloseHandle(ctypes.c_void_p(handle))
    else:
        for _ in range(600):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(.1)
    raise TimeoutError("旧版本仍在运行，请退出后重试。")


def stage_mac(package: Path, work: Path) -> Path:
    mount = work / "volume"
    subprocess.run(["/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint",
                    mount, package], check=True, timeout=120)
    staged = work / "new.app"
    try:
        source = mount / "豆荚工具.app"
        if source.is_symlink() or not (source / "Contents/MacOS/DDTool").is_file():
            raise ValueError("磁盘映像中未找到豆荚工具。")
        subprocess.run(["/usr/bin/ditto", source, staged], check=True, timeout=180)
    finally:
        subprocess.run(["/usr/bin/hdiutil", "detach", mount], check=True, timeout=60)
    return staged


def swap_mac(old: Path, new: Path, backup: Path) -> None:
    # Use a sibling for the new bundle so the final rename is on the same volume.
    sibling = old.with_name(".ddtool-" + new.parent.name)
    if sibling.exists() or sibling.is_symlink() or backup.exists():
        raise FileExistsError("更新暂存路径已存在。")
    if os.access(old.parent, os.W_OK) and os.access(old, os.W_OK):
        try:
            subprocess.run(["/usr/bin/ditto", new, sibling], check=True)
            shutil.move(old, backup)
            try:
                sibling.rename(old)
            except Exception:
                shutil.move(backup, old)
                raise
        finally:
            if sibling.exists():
                shutil.rmtree(sibling)
        return
    if old.parent != Path("/Applications") or old.name != "豆荚工具.app":
        raise PermissionError("请将应用移至可写目录后重试。")
    # Keep the backup owned by the user. Only the swap inside /Applications
    # needs authorization, and the replacement always starts as the user.
    subprocess.run(["/usr/bin/ditto", old, backup], check=True)
    script = """
    on run argv
        set src to quoted form of (item 1 of argv)
        set dst to quoted form of "/Applications/豆荚工具.app"
        set cmd to "set -e; tmp=$(/usr/bin/mktemp -d /Applications/.ddtool.XXXXXXXX); "
        set cmd to cmd & "/usr/bin/ditto " & src & " $tmp/new.app; "
        set cmd to cmd & "/bin/mv " & dst & " $tmp/old.app; "
        set cmd to cmd & "/bin/mv $tmp/new.app " & dst & " || { /bin/mv $tmp/old.app " & dst & "; exit 1; }; "
        do shell script cmd & "/bin/rm -rf $tmp" with administrator privileges
    end run"""
    subprocess.run(["/usr/bin/osascript", "-e", script, new], check=True)


def stage_zip(package: Path, work: Path) -> Path:
    with zipfile.ZipFile(package) as archive:
        for entry in archive.infolist():
            parts = entry.filename.replace("\\", "/").split("/")
            if parts[0] != "DDTool" or ".." in parts or ":" in entry.filename:
                raise ValueError("ZIP 中的程序路径无效。")
        archive.extractall(work / "stage")
    source = work / "stage/DDTool"
    if not (source / "DDTool.exe").is_file() or not (source / "_internal").is_dir():
        raise ValueError("便携更新包不完整。")
    return source


def replace_files(source: Path, target: Path, backup: Path, rollback: ExitStack) -> None:
    # Back up only files that this archive replaces, even in a shared directory.
    for item in source.rglob("*"):
        relative = item.relative_to(source)
        dest = target / relative
        if not dest.resolve().is_relative_to(target.resolve()) or dest.is_symlink():
            raise ValueError("更新目录中存在重定向路径。")
        if item.is_dir():
            dest.mkdir(exist_ok=True)
            continue
        if dest.exists():
            saved = backup / relative
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, saved)
            rollback.callback(shutil.copy2, saved, dest)
        else:
            rollback.callback(dest.unlink, missing_ok=True)
        shutil.copy2(item, dest)


def prepare_windows(target: Path, work: Path) -> None:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    # This standalone worker never loads Qt. Clear its one-file extraction
    # directory before spawning PowerShell, Setup or the new app.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel.SetDllDirectoryW(None):
        raise ctypes.WinError(ctypes.get_last_error())
    script = Path(sys._MEIPASS) / "prepare-upgrade.ps1"
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", script, target, work / "locked.txt"], check=True,
                   env=launch_env(target), creationflags=subprocess.CREATE_NO_WINDOW)


def launch_env(target: Path) -> dict[str, str]:
    if sys.platform == "win32":
        from ddtool.win_runtime import child_environment

        return child_environment(target / "_internal")
    return dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")


def restore_runtime(target: Path, previous: Path) -> None:
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink(missing_ok=True)
    if previous.exists():
        previous.rename(target)


def backup_windows(exe: Path, work: Path, rollback: ExitStack) -> Path:
    # Same-volume renames also work for portable installs on another drive.
    runtime = exe.parent / "_internal"
    if runtime.resolve() != exe.parent.resolve() / "_internal" or exe.is_symlink():
        raise ValueError("更新目录中存在重定向路径。")
    backup = Path(tempfile.mkdtemp(prefix=".ddtool-previous-", dir=exe.parent))
    rollback.callback(backup.rmdir)
    (work / "backup-path.txt").write_text(str(backup), encoding="utf-8")
    for item in (exe, runtime):
        saved = backup / item.name
        if item.exists():
            item.rename(saved)
        rollback.callback(restore_runtime, item, saved)
    return backup


def launch(exe: Path, work: Path, version: str) -> subprocess.Popen:
    env = launch_env(exe.parent)
    env.update(DDTOOL_UPDATE_VERSION=version, DDTOOL_UPDATE_JOB=str(work))
    return subprocess.Popen([exe], cwd=exe.parent, env=env)


def install(package: Path, exe: Path, work: Path, version: str, staged: Path | None,
            report: Callable[[str], None] = lambda _: None) -> None:
    report("正在安装更新，请稍候…")
    with ExitStack() as rollback:
        if package.suffix == ".dmg":
            bundle = exe.parents[2]
            backup = work / "previous.app"
            swap_mac(bundle, staged, backup)
            rollback.callback(swap_mac, bundle, backup, work / "failed.app")
        else:
            prepare_windows(exe.parent, work)
            backup = backup_windows(exe, work, rollback)
            if package.suffix == ".zip":
                replace_files(staged, exe.parent, work / "previous", rollback)
            else:
                subprocess.run([package, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                                "/NOCLOSEAPPLICATIONS", f"/DIR={exe.parent}", f"/LOG={work / 'setup.log'}"],
                               check=True, env=launch_env(exe.parent))
            from ddtool.win_runtime import verify

            report("正在校验安装文件…")
            count = verify(exe.parent / "_internal")
            (work / "verified.txt").write_text(str(count), encoding="ascii")
        report("正在启动新版本…")
        child = launch(exe, work, version)
        for _ in range(600):
            if (work / "started").exists():
                rollback.pop_all()
                if package.suffix != ".dmg":
                    shutil.rmtree(backup, ignore_errors=True)
                return
            if child.poll() is not None:
                raise RuntimeError("新版本未能启动。")
            time.sleep(.1)
        # A live process may still be starting. Never overwrite its running files.
        rollback.pop_all()
        raise TimeoutError("未收到启动确认，已保留备份。")


def install_with_progress(pid: int, package: Path, exe: Path, work: Path,
                          version: str, staged: Path | None) -> bool:
    # Keep the window independent of the Qt runtime being replaced.
    import tkinter as tk
    from tkinter import ttk

    messages = SimpleQueue()

    def run():
        (work / "ready").touch()
        wait_for_exit(pid)
        if not (work / "install").exists():
            return False
        install(package, exe, work, version, staged, messages.put)
        return True

    root = tk.Tk()
    try:
        root.title("豆荚工具 · 应用更新")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", lambda: None)
        panel = ttk.Frame(root, padding=24)
        panel.pack()
        ttk.Label(panel, text=f"正在更新豆荚工具 {version}", font="TkHeadingFont").pack(anchor="w")
        bar = ttk.Progressbar(panel, length=340, mode="indeterminate")
        bar.pack(fill="x", pady=14)
        status = ttk.Label(panel, text="正在等待旧版本退出…")
        status.pack(anchor="w")
        root.update_idletasks()
        x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
        y = (root.winfo_screenheight() - root.winfo_reqheight()) // 2
        root.geometry(f"+{max(0, x)}+{max(0, y)}")
        bar.start()
        root.lift()
        # Only signal readiness once the window has been drawn.
        root.update()
        with ThreadPoolExecutor(max_workers=1) as executor:
            task = executor.submit(run)

            def refresh():
                while not messages.empty():
                    status.configure(text=messages.get())
                if task.done():
                    bar.stop()
                    root.quit()
                else:
                    root.after(80, refresh)

            root.after(0, refresh)
            root.mainloop()
            return task.result()
    finally:
        root.destroy()


def notify(message: str, package: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/osascript", "-e", '''on run argv
            display alert "更新失败" message (item 1 of argv)
        end run''', message])
        subprocess.run(["/usr/bin/open", "-R", package])
    else:
        ctypes.windll.user32.MessageBoxW(None, message, "更新失败", 16)
        os.startfile(str(package.parent))


def main() -> int:
    pid, path, program, version, digest = sys.argv[1:]
    package, exe = Path(path), Path(program)
    work = Path(sys.executable).parent
    if (not work.name.startswith("job-") or package.parent.parent != work.parent
            or package.parent.name != version or exe.name not in {"DDTool", "DDTool.exe"}
            or not exe.is_file() or (work / "ready").exists()):
        return 1
    try:
        with package.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("安装包校验失败。")
        staged = None
        if package.suffix == ".dmg":
            staged = stage_mac(package, work)
        elif package.suffix == ".zip":
            staged = stage_zip(package, work)
        elif package.suffix != ".exe":
            raise ValueError("不支持的安装包。")
        if not install_with_progress(int(pid), package, exe, work, version, staged):
            return 1
    except Exception as error:
        (work / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        if (work / "install").exists():
            notify(f"{error}\n可手动安装或从备份恢复。日志及备份目录：{work}", package)
        return 1
    package.unlink(missing_ok=True)
    for name in ("new.app", "previous.app", "previous", "stage"):
        shutil.rmtree(work / name, ignore_errors=True)
    (work / "done").touch()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
