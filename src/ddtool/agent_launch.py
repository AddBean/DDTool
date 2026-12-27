"""Detect local coding agents and launch them in a terminal to fix UI annotations."""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from .quick_actions import TERMINAL_AUTO, macos_terminal_launch_args

AGENTS: tuple[tuple[str, str], ...] = (
    ("Claude Code", "claude"),
    ("Codex", "codex"),
    ("Cursor", "agent"),
)

_MAX_TASK_FILES = 20


def _login_shell_which(command: str) -> str:
    if sys.platform == "win32":
        return ""
    shell = os.environ.get("SHELL") or "/bin/zsh"
    try:
        completed = subprocess.run(
            [shell, "-lc", f"command -v {shlex.quote(command)}"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if completed.returncode != 0:
        return ""
    for line in reversed(completed.stdout.splitlines()):
        candidate = line.strip()
        if candidate and Path(candidate).exists():
            return candidate
    return ""


def _common_fallback_path(command: str) -> str:
    if sys.platform == "win32":
        return ""
    candidates = [
        Path.home() / ".local" / "bin" / command,
        Path("/opt/homebrew/bin") / command,
        Path("/usr/local/bin") / command,
    ]
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return ""


def find_agent_executable(command: str) -> str:
    found = shutil.which(command)
    if found:
        return found
    found = _login_shell_which(command)
    if found:
        return found
    return _common_fallback_path(command)


def detect_agents() -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for name, command in AGENTS:
        path = find_agent_executable(command)
        items.append(
            {
                "name": name,
                "command": command,
                "path": path,
                "installed": bool(path),
            }
        )
    return items


def build_fix_prompt(base_prompt: str, serial: str = "") -> str:
    text = base_prompt.strip()
    if not text:
        return ""
    instruction = "仅修改代码，不安装到手机。"
    if serial:
        instruction = (
            f"用户已选择修完后编译并安装，仅允许安装到 Android 设备 {serial}。"
            f"确认设备在线后用 adb -s {shlex.quote(serial)} install -r 安装本次构建的调试 APK。"
            "禁止使用未指定设备的安装命令。设备不可用、项目不匹配或构建失败时停止安装并说明原因，不要换设备。"
        )
    return f"{text}\n\n将已修复的标注通过 MCP 回写为「待验证」。{instruction}\n"


def write_task_file(folder: Path, content: str) -> Path:
    tasks_dir = folder / "fix-tasks"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    task_file = tasks_dir / f"fix-{stamp}-{os.getpid()}.md"
    task_file.write_text(content, encoding="utf-8")
    existing = sorted(
        tasks_dir.glob("fix-*.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for stale in existing[_MAX_TASK_FILES:]:
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            pass
    return task_file


def short_instruction(task_file: Path) -> str:
    return (
        f"请阅读并严格按照文件 {task_file} 中的 UI 标注要求修改当前项目代码，"
        "改完后按文件中的说明通过豆荚 MCP 回写标注状态，并遵循任务中的安装设置。"
    )


def _write_macos_launch_script(project_dir: Path, executable: str, instruction: str) -> str:
    fd, raw_path = tempfile.mkstemp(prefix="ddtool-agent-", suffix=".command")
    os.close(fd)
    script_path = Path(raw_path)
    body = "\n".join(
        [
            "#!/bin/zsh",
            f"cd -- {shlex.quote(str(project_dir))} || exit 1",
            f"{shlex.quote(executable)} {shlex.quote(instruction)}",
            'rm -f -- "$0"',
            'exec "${SHELL:-/bin/zsh}" -l',
            "",
        ]
    )
    script_path.write_text(body, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR)
    return str(script_path)


def _write_windows_launch_script(project_dir: Path, executable: str, instruction: str) -> str:
    fd, raw_path = tempfile.mkstemp(prefix="ddtool-agent-", suffix=".ps1")
    os.close(fd)
    script_path = Path(raw_path)
    ps_dir = str(project_dir).replace("'", "''")
    ps_exe = executable.replace("'", "''")
    ps_msg = instruction.replace("'", "''")
    body = "\n".join(
        [
            "[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)",
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)",
            f"Set-Location -LiteralPath '{ps_dir}'",
            f"& '{ps_exe}' '{ps_msg}'",
            "",
        ]
    )
    script_path.write_text(body, encoding="utf-8-sig")
    return str(script_path)


def launch_agent_in_terminal(
    executable: str,
    project_dir: Path,
    task_file: Path,
    *,
    platform: str | None = None,
) -> None:
    target_platform = platform or sys.platform
    instruction = short_instruction(task_file)
    if target_platform == "darwin":
        script = _write_macos_launch_script(project_dir, executable, instruction)
        args = macos_terminal_launch_args(script, TERMINAL_AUTO)
        subprocess.Popen(
            args,
            cwd=str(Path.home()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return
    if target_platform == "win32":
        script = _write_windows_launch_script(project_dir, executable, instruction)
        ps_cmd = [
            "powershell.exe",
            "-NoLogo",
            "-NoExit",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            script,
        ]
        wt = shutil.which("wt.exe") or shutil.which("wt")
        if wt:
            args = [wt, "-d", str(project_dir), *ps_cmd]
        else:
            args = ["cmd.exe", "/c", "start", "", *ps_cmd]
        subprocess.Popen(
            args,
            cwd=str(project_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    raise RuntimeError(f"当前平台暂不支持自动打开终端: {target_platform}")
