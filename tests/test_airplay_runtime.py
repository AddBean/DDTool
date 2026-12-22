import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

from ddtool import airplay_runtime as runtime
from scripts import airplay_bundle as bundle


class AirPlayRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, GITHUB_ENV=str(self.root / "env")))
        self.archive = self.root / "example.zip"
        with zipfile.ZipFile(self.archive, "w") as file:
            file.writestr("bin/uxplay", b"fake")
            file.writestr("libexec/gstreamer-1.0/gst-plugin-scanner", b"fake")
        self.enterContext(patch.object(runtime, "app_base_dir", return_value=self.root / "build"))
        self.enterContext(patch.object(runtime, "mirror_cache", return_value=self.root / "cache"))
        self.enterContext(patch.object(runtime, "current_version", return_value="1.10.0"))
        self.enterContext(patch.object(runtime.sys, "platform", "darwin"))

    def test_bundle_below_limit_and_reuse_without_network(self):
        bundle.publish(self.archive, self.root)
        self.assertTrue(runtime.manifest()["embedded"])
        with patch("urllib.request.urlopen", side_effect=AssertionError):
            binary, env = runtime.resolve(threading.Event(), Mock())
            self.assertEqual(binary.read_bytes(), b"fake")
            self.assertTrue(Path(env["GST_PLUGIN_SCANNER_1_0"]).is_file())
            (self.root / "build/airplay" / runtime.ASSET).unlink()
            self.assertEqual(runtime.resolve(threading.Event(), Mock())[0], binary)

    def test_installer_boundary_and_verified_download(self):
        bundle.publish(self.archive, self.root)
        dmg = self.root / "dist/豆荚工具.dmg"
        pkg = self.root / "dist/DDTool-macOS-arm64.pkg"
        with patch.object(bundle, "LIMIT", 100):
            dmg.write_bytes(bytes(100))
            pkg.write_bytes(bytes(80))
            bundle.check_installers(self.root)
            self.assertTrue(runtime.manifest()["embedded"])
            pkg.write_bytes(bytes(101))
            bundle.check_installers(self.root)
            self.assertFalse((self.root / "build/airplay" / runtime.ASSET).exists())
            with self.assertRaises(RuntimeError):
                bundle.check_installers(self.root)
            pkg.write_bytes(bytes(80))
            bundle.check_installers(self.root)
        self.assertFalse(runtime.manifest()["embedded"])
        self.assertTrue((self.root / "dist" / runtime.ASSET).is_file())
        with patch("urllib.request.urlopen", side_effect=[io.BytesIO(b"bad"), io.BytesIO(self.archive.read_bytes())]) as fetch:
            with self.assertRaises(ValueError):
                runtime.resolve(threading.Event(), Mock())
            binary, _ = runtime.resolve(threading.Event(), Mock())
            self.assertTrue(binary.is_file())
            self.assertTrue(fetch.call_args.args[0].endswith("/v1.10.0/" + runtime.ASSET))

    def test_windows_download_once_and_reuse(self):
        with zipfile.ZipFile(self.archive, "w") as file:
            file.writestr("bin/uxplay.exe", b"receiver")
            file.writestr("bin/gst-plugin-scanner.exe", b"scanner")
        package = self.archive.read_bytes()
        path = self.root / "build/airplay/runtime.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(dict(embedded=False, size=len(package), directory="airplay-win",
                                        sha256=hashlib.sha256(package).hexdigest())))
        with patch.object(runtime.sys, "platform", "win32"), \
                patch("urllib.request.urlopen", return_value=io.BytesIO(package)) as fetch:
            self.assertIn("自动下载", runtime.describe())
            binary, env = runtime.resolve(threading.Event(), Mock())
            self.assertEqual(binary.read_bytes(), b"receiver")
            self.assertEqual(Path(env["GST_PLUGIN_SCANNER_1_0"]).read_bytes(), b"scanner")
            self.assertIn("已就绪", runtime.describe())
            self.assertEqual(runtime.resolve(threading.Event(), Mock())[0], binary)
            fetch.assert_called_once()
            self.assertTrue(fetch.call_args.args[0].endswith("/v1.10.0/DDTool-Windows-x64.airplay.zip"))

    def test_no_manifest_uses_system_installation(self):
        with patch.object(runtime, "find_executable", return_value=Path("/usr/local/bin/uxplay")):
            self.assertEqual(runtime.resolve(threading.Event(), Mock()), (Path("/usr/local/bin/uxplay"), None))
