import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from ddtool import updater, updates, win_runtime


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.target = self.root / "测试 1"
        self.target.mkdir()
        self.exe = self.target / "DDTool.exe"
        self.exe.write_bytes(b"old")
        self.extra = self.target / "private.txt"
        self.extra.write_bytes(b"keep")
        self.runtime = self.target / "_internal"
        self.runtime.mkdir()
        (self.runtime / "stale.dll").write_bytes(b"old")
        self.new = self.root / "new"
        for name in win_runtime.REQUIRED:
            path = self.new / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"dll")
        win_runtime.write_manifest(self.new)
        self.package = self.root / "test.zip"
        with zipfile.ZipFile(self.package, "w") as archive:
            archive.writestr("DDTool/DDTool.exe", b"new")
            archive.writestr("DDTool/_internal/new.dat", b"data")
            for path in self.new.rglob("*"):
                if path.is_file():
                    archive.write(path, "DDTool/_internal/" + path.relative_to(self.new).as_posix())

    def install(self):
        staged = updater.stage_zip(self.package, self.root)
        updater.install(self.package, self.exe, self.root, "v2.0.0", staged)

    def test_portable_success_preserves_user_files(self):
        with patch.object(updater, "launch") as start:
            (self.root / "started").touch()
            self.install()
            start.assert_called_once_with(self.exe, self.root, "v2.0.0")
        self.assertEqual(self.exe.read_bytes(), b"new")
        self.assertEqual(self.extra.read_bytes(), b"keep")

        self.assertFalse((self.runtime / "stale.dll").exists())
        self.assertFalse(list(self.target.glob(".ddtool-previous-*")))

    def test_progress_covers_install_verification_and_restart(self):
        staged = updater.stage_zip(self.package, self.root)
        messages = []
        (self.root / "started").touch()
        with patch.object(updater, "launch"):
            updater.install(self.package, self.exe, self.root, "v2.0.0", staged, messages.append)
        self.assertEqual(messages, ["正在安装更新，请稍候…", "正在校验安装文件…", "正在启动新版本…"])

    def test_missing_or_corrupt_widgets_prevents_launch(self):
        staged = updater.stage_zip(self.package, self.root)
        dll = staged / "_internal/PySide6/Qt6Widgets.dll"
        for data in (None, b"corrupt"):
            if data is None:
                dll.unlink()
            else:
                dll.write_bytes(data)
            with patch.object(updater, "launch") as start, self.assertRaisesRegex(
                (FileNotFoundError, ValueError), "Qt6Widgets"
            ):
                updater.install(self.package, self.exe, self.root, "v2.0.0", staged)
            start.assert_not_called()
            self.assertEqual(self.exe.read_bytes(), b"old")
            self.assertEqual(list(self.runtime.iterdir()), [self.runtime / "stale.dll"])

    def test_setup_failure_restores_only_previous_runtime(self):
        def fail(*args, **kwargs):
            self.assertFalse(self.runtime.exists())
            self.runtime.mkdir()
            (self.runtime / "partial.dll").touch()
            self.exe.write_bytes(b"partial")
            raise subprocess.CalledProcessError(1, "setup")

        with patch.object(updater.subprocess, "run", side_effect=fail), self.assertRaises(subprocess.CalledProcessError):
            updater.install(self.root / "setup.exe", self.exe, self.root, "v2.0.0", None)
        self.assertEqual(self.exe.read_bytes(), b"old")
        self.assertEqual(list(self.runtime.iterdir()), [self.runtime / "stale.dll"])

    def test_environment_only_removes_bundled_paths(self):
        keep = str(self.root / "user")
        with patch.dict(os.environ, PATH=os.pathsep.join([keep, str(self.runtime)]),
                        QT_PLUGIN_PATH=str(self.runtime / "PySide6/plugins"), QT_QPA_PLATFORM="offscreen"):
            env = win_runtime.child_environment(self.runtime)
            self.assertEqual(env["PATH"], keep)
            self.assertNotIn("QT_PLUGIN_PATH", env)
            self.assertEqual(env["QT_QPA_PLATFORM"], "offscreen")
            self.assertIn("QT_PLUGIN_PATH", os.environ)

    def test_loader_failure_identifies_dll_even_when_hashes_match(self):
        with patch.dict(os.environ, APPDATA=str(self.root), DDTOOL_UPDATE_JOB="job-test"), \
                patch.object(win_runtime.sys, "_MEIPASS", str(self.new), create=True), \
                patch.object(win_runtime.os, "add_dll_directory", create=True), \
                patch.object(win_runtime, "_dll_handles", []), \
                patch.object(win_runtime.ctypes, "WinDLL", create=True,
                             side_effect=[object(), object(), OSError("load failed")]) as load:
            with self.assertRaises(OSError):
                win_runtime.prepare_startup()
            load.assert_called_with(str(self.new / "PySide6/Qt6Widgets.dll"))
        log = (self.root / "DDTool/updates/startup.log").read_text(encoding="utf-8")
        self.assertIn("Failed to load", log)
        self.assertIn("Qt6Widgets.dll", log)

    def test_old_helper_startup_diagnostic_survives_rollback(self):
        with patch.dict(os.environ, APPDATA=str(self.root), DDTOOL_UPDATE_JOB="job-test"), \
                patch.object(win_runtime.sys, "_MEIPASS", str(self.new), create=True):
            (self.new / "PySide6/Qt6Widgets.dll").unlink()
            try:
                win_runtime.prepare_startup()
            except FileNotFoundError:
                win_runtime.startup_failure()
        log = (self.root / "DDTool/updates/startup.log").read_text(encoding="utf-8")
        self.assertIn("Qt6Widgets.dll", log)
        self.assertIn("version=dll", log)

    def test_failure_to_launch_rolls_back(self):
        with patch.object(updater, "launch", side_effect=PermissionError), self.assertRaises(PermissionError):
            self.install()
        self.assertEqual(self.exe.read_bytes(), b"old")
        self.assertFalse((self.target / "_internal/new.dat").exists())
        self.assertEqual(self.extra.read_bytes(), b"keep")

    def test_invalid_archive_path_is_rejected(self):
        with zipfile.ZipFile(self.package, "a") as archive:
            archive.writestr("DDTool/../unexpected", "bad")
        with self.assertRaises(ValueError):
            self.install()

    def test_success_requires_expected_version(self):
        job = self.root / "job-1"
        job.mkdir()
        (job / "install").touch()
        for version, ok in (("1.2.3", False), ("2.0.0", True)):
            with patch.dict(os.environ, DDTOOL_UPDATE_JOB=str(job), DDTOOL_UPDATE_VERSION="v2.0.0"):
                self.assertEqual(updates.acknowledge_start(self.root, version), ok)
                self.assertEqual((job / "started").exists(), ok)
        updates.clean_jobs(self.root)
        self.assertTrue(job.exists())
        (job / "done").touch()
        updates.clean_jobs(self.root)
        self.assertFalse(job.exists())

    def test_mac_package_and_optional_notes(self):
        names = updates.asset_names("darwin", "arm64", True)
        self.assertEqual(names, updates.asset_names("darwin", "arm64", False))
        self.assertTrue(names[0].endswith(".dmg"))
        raw = json.dumps({"sizes": {names[0]: 1200}, "notes": "更新日志"}).encode()
        checks = {names[0]: "a" * 64, "update.json": hashlib.sha256(raw).hexdigest()}
        for data, expected in [(raw, (1200, "更新日志")), (b"wrong", (None, ""))]:
            page = io.BytesIO()
            page.geturl = lambda: updates.RELEASE_PAGE.replace("latest", "tag/v2.0.0")
            with patch.object(updates, "_open", return_value=page), \
                    patch.object(updates, "_manifest_digests", return_value=checks), \
                    patch.object(updates, "_metadata", return_value=data):
                result = updates.find_release("1.2.3", names)
            self.assertEqual((result.size, result.notes), expected)

    def test_cancel_after_last_chunk_keeps_no_partial_package(self):
        data = b"package"
        release = updates.Release("v2.0.0", "DDTool-Windows-x64.zip", len(data), hashlib.sha256(data).hexdigest())
        progress = []
        with patch.object(updates, "_open", return_value=io.BytesIO(data)), self.assertRaisesRegex(ValueError, "取消"):
            updates.download_release(release, self.root, lambda: bool(progress), lambda *args: progress.append(args))
        self.assertEqual(progress[0][:2], (len(data), len(data)))
        self.assertFalse(list((self.root / release.tag).iterdir()))

    def test_mac_read_only_mount(self):
        with patch.object(updates.sys, "frozen", True, create=True), patch.object(updates.sys, "platform", "darwin"), \
                patch.object(updates.os, "statvfs", create=True) as stat, \
                patch.object(updates.os, "ST_RDONLY", 1, create=True):
            stat.return_value.f_flag = 1
            with self.assertRaisesRegex(ValueError, "复制"):
                updates.check_location(Path("/Volumes/Test/豆荚工具.app/Contents/MacOS/DDTool"))

    def test_interrupted_download_removes_partial_file(self):
        release = updates.Release("v2.0.0", "DDTool-Windows-x64.zip", 10, "a" * 64)
        with patch.object(updates, "_open") as response:
            response.return_value.__enter__.return_value.read.side_effect = [b"data", ConnectionResetError]
            with self.assertRaises(ConnectionResetError):
                updates.download_release(release, self.root)
        self.assertFalse(list((self.root / release.tag).iterdir()))

    def test_locked_file_restores_earlier_writes(self):
        import shutil

        copy = shutil.copy2

        def lock(source, dest):
            if "stage" in source.parts and source.name == "new.dat":
                raise PermissionError("locked")
            return copy(source, dest)

        with patch.object(updater.shutil, "copy2", side_effect=lock), self.assertRaises(PermissionError):
            self.install()
        self.assertEqual(self.exe.read_bytes(), b"old")
        self.assertEqual(self.extra.read_bytes(), b"keep")
