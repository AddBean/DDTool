import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ddtool import agent_launch


class AgentLaunchTests(unittest.TestCase):
    def test_build_fix_prompt_respects_install_setting(self):
        result = agent_launch.build_fix_prompt("请按编号修改 UI")
        self.assertIn("请按编号修改 UI", result)
        self.assertIn("不安装到手机", result)
        self.assertIn("adb -s demo install", agent_launch.build_fix_prompt("fix", "demo"))
        self.assertEqual(agent_launch.build_fix_prompt("   "), "")

    def test_detect_agents_uses_executable_lookup(self):
        def fake_find(cmd):
            return f"/usr/local/bin/{cmd}" if cmd in ("claude", "codex") else ""

        with mock.patch.object(agent_launch, "find_agent_executable", side_effect=fake_find):
            agents = agent_launch.detect_agents()

        by_name = {a["name"]: a for a in agents}
        self.assertTrue(by_name["Claude Code"]["installed"])
        self.assertEqual(by_name["Claude Code"]["path"], "/usr/local/bin/claude")
        self.assertTrue(by_name["Codex"]["installed"])
        self.assertFalse(by_name["Cursor"]["installed"])

    def test_write_task_file_persists_and_prunes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            task = agent_launch.write_task_file(folder, "任务内容")
            self.assertTrue(task.is_file())
            self.assertEqual(task.read_text(encoding="utf-8"), "任务内容")

    def test_launch_macos_writes_command_script_and_spawns_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp) / "my app"
            project_dir.mkdir()
            task_file = Path(tmp) / "fix.md"
            task_file.write_text("demo", encoding="utf-8")

            with mock.patch.object(agent_launch.subprocess, "Popen") as popen, mock.patch.object(
                agent_launch, "macos_terminal_launch_args", return_value=["open", "-a", "Terminal", "script.command"]
            ) as build_args:
                agent_launch.launch_agent_in_terminal(
                    "/opt/homebrew/bin/claude",
                    project_dir,
                    task_file,
                    platform="darwin",
                )

            build_args.assert_called_once()
            script_path = Path(build_args.call_args.args[0])
            try:
                content = script_path.read_text(encoding="utf-8")
                self.assertIn("cd -- ", content)
                self.assertIn("/opt/homebrew/bin/claude", content)
                self.assertIn(str(task_file), content)
            finally:
                script_path.unlink(missing_ok=True)
            popen.assert_called_once()

    def test_launch_windows_prefers_wt_when_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            task_file = Path(tmp) / "fix.md"
            task_file.write_text("demo", encoding="utf-8")

            with mock.patch.object(agent_launch.subprocess, "Popen") as popen, mock.patch.object(
                agent_launch.shutil, "which", return_value="C:\\Windows\\wt.exe"
            ):
                agent_launch.launch_agent_in_terminal(
                    "C:\\Users\\me\\codex.exe",
                    project_dir,
                    task_file,
                    platform="win32",
                )

            popen.assert_called_once()
            args = popen.call_args.args[0]
            self.assertEqual(args[0], "C:\\Windows\\wt.exe")
            self.assertIn("-File", args)
            script_path = Path(args[args.index("-File") + 1])
            try:
                content = script_path.read_text(encoding="utf-8-sig")
                self.assertIn("C:\\Users\\me\\codex.exe", content)
                self.assertIn(str(task_file), content)
            finally:
                script_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
