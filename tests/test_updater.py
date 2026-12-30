import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from ddtool import updater, updates


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.target = self.root / "测试 1"
        self.target.mkdir()
        self.exe = self.target / "DDTool.exe"
        self.exe.write_bytes(b"old")
        self.extra = self.target / "private.txt"
        self.extra.write_bytes(b"keep")
        self.package = self.root / "test.zip"
        with zipfile.ZipFile(self.package, "w") as archive:
            archive.writestr("DDTool/DDTool.exe", b"new")
            archive.writestr("DDTool/_internal/new.dat", b"data")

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
