import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from ddtool.updates import RELEASE_API, RELEASE_PAGE, Release, asset_names, download_release, find_release, parse_release


class UpdateTests(unittest.TestCase):
    def test_mac_update_without_build_machine_ca_files(self):
        import os
        import ssl
        from ddtool.https_client import download_context

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with patch("ddtool.https_client.sys.platform", "darwin"), \
                patch.dict(os.environ, {"SSL_CERT_FILE": "", "SSL_CERT_DIR": ""}), \
                patch("ddtool.https_client.Path.is_file", return_value=True), \
                patch("ssl.create_default_context", return_value=context), \
                patch.object(context, "load_verify_locations") as load:
            self.assertIs(download_context(), context)
            load.assert_called_once_with(cafile=str(Path("/etc/ssl/cert.pem")))
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_mac_respects_explicit_ca_configuration(self):
        import os
        from ddtool.https_client import download_context

        with patch("ddtool.https_client.sys.platform", "darwin"), \
                patch.dict(os.environ, {"SSL_CERT_FILE": "/custom/ca.pem"}), \
                patch("ssl.create_default_context") as create:
            self.assertIs(download_context(), create.return_value)
            create.return_value.load_verify_locations.assert_not_called()

    def test_release_selection_prefers_installer_and_compares_numeric_versions(self):
        setup, portable = asset_names("win32", "AMD64", installed=True)
        data = {"tag_name": "v1.10.0", "assets": [{"name": portable, "size": 12}, {"name": setup, "size": 18}]}
        self.assertEqual(parse_release(data, "1.9.0", (setup, portable)).name, setup)
        self.assertEqual(parse_release(data, "1.9.0", (portable,)).name, portable)
        self.assertIsNone(parse_release(data, "1.10.0", (setup,)))
        self.assertIsNone(parse_release({**data, "prerelease": True}, "1.9.0", (setup,)))
        with self.assertRaises(ValueError):
            parse_release(data, "1.9.0", asset_names("darwin", "arm64"))

    def test_download_checks_digest_and_publishes_only_complete_files(self):
        content = b"sample ddtool package"
        name = asset_names("win32", "AMD64", installed=True)[0]
        release = Release("v1.10.0", name, len(content), hashlib.sha256(content).hexdigest())
        with tempfile.TemporaryDirectory() as directory, patch("ddtool.updates._open") as open_url:
            open_url.return_value = io.BytesIO(content[::-1])
            with self.assertRaises(ValueError):
                download_release(release, Path(directory))
            self.assertEqual(list((Path(directory) / release.tag).iterdir()), [])
            open_url.return_value = io.BytesIO(content)
            self.assertEqual(download_release(release, Path(directory)).read_bytes(), content)

    def test_check_prefers_public_release_over_api(self):
        setup, portable = asset_names("win32", "AMD64", installed=True)
        content = b"release contents"
        digest = hashlib.sha256(content).hexdigest()
        page = io.BytesIO()
        page.geturl = lambda: RELEASE_PAGE.replace("latest", "tag/v1.10.0")
        manifest = f"{digest}  release-assets/{portable}\n{digest}  release-assets/{setup}\n".encode()
        with patch("ddtool.updates._metadata", side_effect=[manifest, AssertionError("不应再请求 GitHub API")]) as metadata, \
                patch("ddtool.updates._open", return_value=page):
            release = find_release("1.9.0", (setup, portable))
        self.assertEqual(release, Release("v1.10.0", setup, None, digest))
        metadata.assert_called_once()
        with tempfile.TemporaryDirectory() as directory, patch("ddtool.updates._open") as open_url:
            open_url.return_value = io.BytesIO(content[:-1])
            with self.assertRaisesRegex(ValueError, "完整性校验失败"):
                download_release(release, Path(directory))
            open_url.return_value = io.BytesIO(content)
            self.assertEqual(download_release(release, Path(directory)).read_bytes(), content)

    def test_public_release_falls_back_to_api_then_fails_clearly(self):
        page = io.BytesIO()
        page.geturl = lambda: "https://github.com/another/repo/releases/tag/v1.10.0"
        api_error = HTTPError(RELEASE_API, 403, "Forbidden", {}, None)
        with patch("ddtool.updates._open", return_value=page), \
                patch("ddtool.updates._metadata", side_effect=api_error), \
                self.assertRaisesRegex(ValueError, "检查网络后重试"):
            find_release("1.9.0", asset_names("win32", "AMD64"))
