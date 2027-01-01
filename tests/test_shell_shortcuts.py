from __future__ import annotations

import json
import os
import plistlib
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication

from ddtool.local_activation import receive_activations
from ddtool.macos_shortcuts import OWNER, WORKFLOW_NAME, apply_registration as apply_macos, write_workflow
from ddtool.shell_shortcuts import (
    MAX_MESSAGE, OLD_PINS, PIN_LABEL, SMART_LABEL, Activation, ShortcutConfig, entry_token, menu_targets, pin_targets,
)
from ddtool.windows_shortcuts import LOCATIONS, VERB, apply_registration as apply_windows, launch_command, plain_menu_label


class ShellShortcutTests(unittest.TestCase):
    def test_configuration_round_trip_and_validation(self) -> None:
        config = ShortcutConfig(True, "开发工具", "chooser", ("power", "folder"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shortcuts.json"
            config.save(path)
            self.assertEqual(ShortcutConfig.load(path), config)
        for override in ({"mode": "command"}, {"targets": ["power", "power"]},
                         {"targets": [{"key": "power"}]}, {"label": "a&b"}, {"targets": []}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                ShortcutConfig.parse({**config.values(), **override})
        self.assertEqual(ShortcutConfig.parse({**config.values(), "mode": "folder", "targets": []}).mode, "folder")

    def test_activation_keeps_quoted_unicode_and_rejects_other_payloads(self) -> None:
        path = "C:\\中文 空格\\' $;"
        request = Activation.parse(["--shell-shortcut", "directory", path])
        self.assertEqual(Activation.decode(request.encode()), request)
        self.assertEqual(Activation.decode(Activation("desktop").encode()), Activation("desktop"))
        for payload in (b'["exec","/tmp"]\n', b'["finder",1]\n', b'["directory",""]\n', b"{}", b"a" * MAX_MESSAGE):
            with self.subTest(size=len(payload)), self.assertRaises(ValueError):
                Activation.decode(payload)
        self.assertIsNone(Activation("directory", ".").existing_directory())

    def test_windows_command_uses_folder_placeholders_not_a_shell(self) -> None:
        executable = Path(r"C:\Program Files\DDTool\DDTool.exe")
        for scope, expected in (("desktop", ""), ("background", r' "%V\."'), ("directory", r' "%1\."')):
            with self.subTest(scope=scope):
                self.assertEqual(launch_command(executable, scope), f'"{executable}" --shell-shortcut {scope}{expected}')

    def test_windows_menu_labels_do_not_expand_resources_or_mnemonics(self) -> None:
        self.assertEqual(plain_menu_label(" @资源&工具\n "), "＠资源&&工具")

    @unittest.skipUnless(sys.platform == "win32", "requires the Windows registry")
    def test_windows_real_registry_isolated_registration(self) -> None:
        import winreg

        base = rf"Software\DDToolTest-{uuid4()}"
        locations = {scope: rf"{base}\{scope}" for scope in LOCATIONS}
        executable = Path(r"C:\Program Files\DDTool\DDTool.exe")
        config = ShortcutConfig(True, "开发工作台")
        foreign = rf"{locations['desktop']}\{VERB}"
        with patch("ddtool.windows_shortcuts.LOCATIONS", locations):
            try:
                apply_windows(config, executable)
                for scope, parent in locations.items():
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{parent}\{VERB}") as key:
                        self.assertEqual(winreg.QueryValueEx(key, "MUIVerb")[0], config.label)
                        if scope == "directory":
                            self.assertEqual(winreg.QueryValueEx(key, "MultiSelectModel")[0], "Single")
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{parent}\{VERB}\command") as key:
                        self.assertEqual(winreg.QueryValueEx(key, "")[0], launch_command(executable, scope))
                apply_windows(replace(config, label="我的入口"), executable)
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, foreign) as key:
                    self.assertEqual(winreg.QueryValueEx(key, "MUIVerb")[0], "我的入口")
                pinned = replace(config, mode="pinned", targets=("folder", "action:sample"))
                labels = {"folder": "打开目录", "action:sample": "构建"}
                apply_windows(pinned, executable, labels=labels)
                cascades = []
                for scope, parent in locations.items():
                    group = {"file": "image", "directory": "directory"}.get(scope, "background")
                    if scope != "background" and scope != "desktop":
                        smart = rf"{parent}\{VERB}.{entry_token('smart:' + group)}"
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, smart) as key:
                            self.assertEqual(winreg.QueryValueEx(key, "MUIVerb")[0], SMART_LABEL)
                            self.assertEqual(winreg.QueryValueEx(key, "SubCommands")[0], "")
                            self.assertEqual(winreg.QueryValueEx(key, "Icon")[0], f'"{executable}",0')
                            if scope == "file":
                                self.assertIn(".jpg", winreg.QueryValueEx(key, "AppliesTo")[0])
                        smart_keys = [key for key in menu_targets(pinned, group) if key.startswith("tool:")]
                        for i, target in enumerate(smart_keys):
                            child = rf"{smart}\shell\DDTool.{i:04d}"
                            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, child + r"\command") as key:
                                self.assertEqual(winreg.QueryValueEx(key, "")[0], launch_command(executable, scope, entry_token(target)))
                        cascades.append(smart)
                    pin_group = "directory" if scope == "directory" else "file" if scope == "file" else "background"
                    pin = rf"{parent}\{VERB}.{entry_token('pin:' + pin_group)}"
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, pin) as key:
                        self.assertEqual(winreg.QueryValueEx(key, "MUIVerb")[0], PIN_LABEL)
                        self.assertEqual(winreg.QueryValueEx(key, "SubCommands")[0], "")
                    for i, target in enumerate(pin_targets(pinned, pin_group)):
                        child = rf"{pin}\shell\DDTool.{i:04d}"
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, child + r"\command") as key:
                            self.assertEqual(winreg.QueryValueEx(key, "")[0], launch_command(executable, scope, entry_token(target)))
                    cascades.append(pin)
                apply_windows(replace(pinned, targets=()), executable)
                apply_windows(ShortcutConfig(), executable.with_name("other.exe"), only_matching=True)
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, cascades[0]):
                    pass
                apply_windows(ShortcutConfig(), executable, only_matching=True)
                for parent in locations.values():
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, parent) as key:
                        self.assertEqual(winreg.QueryInfoKey(key)[0], 0)
                apply_windows(ShortcutConfig(), executable)
                for parent in locations.values():
                    with self.assertRaises(FileNotFoundError):
                        winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{parent}\{VERB}")
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, foreign) as key:
                    winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, "foreign")
                with self.assertRaises(ValueError):
                    apply_windows(config, executable)
                apply_windows(ShortcutConfig(), executable)
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, foreign) as key:
                    self.assertEqual(winreg.QueryValueEx(key, "MUIVerb")[0], "foreign")
            finally:
                apply_windows(ShortcutConfig(), executable)
                for path in [foreign, *locations.values(), base]:
                    try:
                        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
                    except FileNotFoundError:
                        pass

    def test_packaged_defaults_and_legacy_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "menu.json"
            defaults = ShortcutConfig.load(path, packaged=True)
            self.assertTrue(defaults.enabled)
            self.assertEqual(defaults.mode, "pinned")
            self.assertEqual(defaults.targets, ())
            self.assertEqual(ShortcutConfig.parse(defaults.values()), defaults)
            path.write_text(json.dumps(ShortcutConfig(True).values()))
            self.assertEqual(ShortcutConfig.load(path, packaged=True), defaults)
            path.write_text(json.dumps({**ShortcutConfig(True, mode="pinned", targets=OLD_PINS).values(), "version": 2}))
            self.assertEqual(ShortcutConfig.load(path, packaged=True), defaults)
            ShortcutConfig(True, mode="folder").save(path)
            self.assertEqual(ShortcutConfig.load(path, packaged=True).targets, ("folder",))
            for config in (ShortcutConfig(), defaults, replace(defaults, targets=("action:build",), direct_run=True)):
                config.save(path)
                self.assertEqual(ShortcutConfig.load(path, packaged=True), config)

    def test_smart_tools_follow_file_rules_and_deduplicate_legacy_pins(self):
        from ddtool.file_tools import FILE_GROUPS, file_keys
        config = ShortcutConfig(True, mode="pinned", targets=("power", "tool:compress", "folder", "tool:zip"))
        for group, (extensions, _) in FILE_GROUPS.items():
            for ext in extensions:
                expected = [f"tool:{key}" for key in file_keys(Path("sample" + ext.upper()))]
                targets = menu_targets(config, group)
                self.assertEqual(targets[0], expected[0])
                self.assertCountEqual(targets, [*expected, "power", "folder"])
                self.assertLess(targets.index("power"), targets.index("folder"))
        self.assertNotIn("tool:compress", menu_targets(config, "file"))
        self.assertIn("tool:assembleDebug", menu_targets(config, "project"))
        self.assertNotIn("tool:assembleDebug", menu_targets(config, "directory"))
        self.assertFalse(any(key.startswith("tool:") for key in menu_targets(config, "background")))
        self.assertEqual(pin_targets(config, "file"), ["power", "folder"])
        self.assertIn("tools", pin_targets(config, "directory"))
        self.assertTrue(all(key.startswith("tool:") for key in menu_targets(config, "image")[:-2]))

    def test_macos_switches_between_separate_and_single_services(self):
        with tempfile.TemporaryDirectory() as directory, patch("ddtool.macos_shortcuts._refresh_services"), \
                patch("ddtool.macos_shortcuts._file_type", side_effect=lambda ext: "type" + ext):
            services = Path(directory)
            exe = services / "豆 荚.app/Contents/MacOS/DDTool"
            config = ShortcutConfig(True, mode="pinned", targets=("folder", "tool:zip"))
            apply_macos(ShortcutConfig(True), exe, services)
            apply_macos(config, exe, services)
            image = services / f"DDTool-{entry_token('tool:compress')}.workflow/Contents/Info.plist"
            info = plistlib.loads(image.read_bytes())
            types = info["NSServices"][0]["NSSendFileTypes"]
            self.assertIn("type.jpg", types)
            self.assertNotIn("type.mp4", types)
            self.assertTrue(info["CFBundleName"].startswith(SMART_LABEL + " · "))
            folder = services / f"DDTool-{entry_token('folder')}.workflow/Contents/Info.plist"
            self.assertTrue(plistlib.loads(folder.read_bytes())["CFBundleName"].startswith(PIN_LABEL + " · "))
            for key in config.targets:
                token = entry_token(key)
                contents = services / f"DDTool-{token}.workflow" / "Contents"
                info = plistlib.loads((contents / "Info.plist").read_bytes())
                self.assertEqual(info["CFBundleIdentifier"], f"{OWNER}.{token}")
                script = plistlib.loads((contents / "document.wflow").read_bytes())
                command = script["actions"][0]["action"]["ActionParameters"]["COMMAND_STRING"]
                self.assertIn(f'finder --entry={token} "$1"', command)
            apply_macos(ShortcutConfig(True), exe, services)
            self.assertEqual(list(services.iterdir()), [services / WORKFLOW_NAME])

    def test_macos_workflow_is_installed_updated_removed_and_checks_ownership(self) -> None:
        config = ShortcutConfig(True, "开发工具")
        with tempfile.TemporaryDirectory() as directory, patch("ddtool.macos_shortcuts._refresh_services") as refresh:
            services = Path(directory)
            executable = services / "豆 荚.app" / "Contents" / "MacOS" / "DDTool"
            apply_macos(config, executable, services)
            destination = services / WORKFLOW_NAME
            info_path = destination / "Contents" / "Info.plist"
            info = plistlib.loads(info_path.read_bytes())
            self.assertEqual(info["CFBundleIdentifier"], OWNER)
            self.assertEqual(info["NSServices"][0]["NSSendFileTypes"], ["public.item"])
            apply_macos(replace(config, label="我的入口"), executable, services)
            self.assertEqual(plistlib.loads(info_path.read_bytes())["CFBundleName"], "我的入口")
            apply_macos(ShortcutConfig(), executable, services)
            self.assertFalse(destination.exists())
            self.assertEqual(refresh.call_count, 3)
            destination.mkdir()
            with self.assertRaises(ValueError):
                apply_macos(config, executable, services)
            apply_macos(ShortcutConfig(), executable, services)
            self.assertTrue(destination.is_dir())

    @unittest.skipUnless(sys.platform == "darwin", "requires the macOS Automator runner")
    def test_automator_passes_exact_folder_argument(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            folder = parent / "中文 空格 ' $;"
            folder.mkdir()
            output = parent / "argv.txt"
            workflow = parent / "Test.workflow"
            script = 'printf "%s" "$2" > "$1"'
            write_workflow(workflow, "测试入口", ["/bin/sh", "-c", script, "ddtool-test", str(output)])
            apk = folder / "安装包 & $.apk"
            apk.touch()
            for selection in (folder, apk):
                result = subprocess.run(["/usr/bin/automator", "-i", str(selection), str(workflow)],
                                        capture_output=True, timeout=30, check=False)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
                self.assertEqual(output.read_text(encoding="utf-8"), str(selection))

    def test_secondary_instance_forwards_context_and_receives_ack(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        name = f"ddtool-test-{uuid4().hex}"
        received = []
        receive_activations(server, received.append)
        self.assertTrue(server.listen(name), server.errorString())
        self.addCleanup(server.close)
        request = Activation("directory", "C:\\中文 文件夹")
        script = (
            "import sys; from PySide6.QtCore import QCoreApplication; "
            "from ddtool.local_activation import send_activation; from ddtool.shell_shortcuts import Activation; "
            "app = QCoreApplication([]); sys.exit(not send_activation(sys.argv[1], Activation(*sys.argv[2:])))"
        )
        with subprocess.Popen([sys.executable, "-c", script, name, request.scope, request.directory]) as client:
            deadline = time.monotonic() + 6
            while client.poll() is None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
            if client.poll() is None:
                client.kill()
            self.assertEqual(client.wait(), 0)
        self.assertEqual(received, [request])
