from __future__ import annotations

import base64
import unittest
from io import BytesIO
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import MagicMock, patch

from PIL import Image

from ddtool.phone_screenshot import capture_phone_png, copy_png_to_clipboard


class PhoneScreenshotTests(unittest.TestCase):
    def setUp(self):
        buffer = BytesIO()
        Image.new("RGB", (1, 1), (10, 20, 30)).save(buffer, format="PNG")
        self.png = buffer.getvalue()
        self.enterContext(patch("ddtool.phone_screenshot.find_executable", return_value=Path("adb")))
        self.run = self.enterContext(patch("ddtool.phone_screenshot.subprocess.run"))

    def test_capture_normalizes_crlf_png(self):
        for data in (self.png, self.png.replace(b"\n", b"\r\n")):
            self.run.return_value = CompletedProcess([], 0, b"warning\r\n" + data + b"extra", b"")
            self.assertEqual(capture_phone_png("phone"), self.png)

    def test_capture_fallback_keeps_device(self):
        for first in (b"", b"warning only", self.png[:-4]):
            self.run.side_effect = [
                CompletedProcess([], 0, b"List of devices attached\nphone\tdevice\n"),
                CompletedProcess([], 0, first, b""),
                CompletedProcess([], 0, self.png, b""),
            ]
            self.assertEqual(capture_phone_png(), self.png)
            self.assertEqual(self.run.call_args.args[0][1:], ["-s", "phone", "shell", "-T", "screencap", "-p"])

    @patch("ddtool.phone_screenshot.IS_WINDOWS", True)
    def test_windows_text_transport_after_binary_failure(self):
        encoded = base64.encodebytes(self.png).replace(b"\n", b"\r\n")
        self.run.side_effect = [
            CompletedProcess([], 0, self.png[:32], b""),
            CompletedProcess([], 0, b"", b""),
            CompletedProcess([], 0, encoded, b""),
        ]
        self.assertEqual(capture_phone_png("usb-device"), self.png)
        self.assertEqual(self.run.call_args.args[0][1:], ["-s", "usb-device", "shell", "-T", "screencap -p | base64"])

    @patch("ddtool.phone_screenshot.IS_WINDOWS", True)
    def test_windows_rejects_corrupt_base64(self):
        self.run.return_value = CompletedProcess([], 0, b"not an image!", b"")
        with self.assertRaisesRegex(RuntimeError, "不完整"):
            capture_phone_png("usb-device")
        self.assertEqual(self.run.call_count, 3)

    def test_capture_errors(self):
        self.run.return_value = CompletedProcess([], 0, b"Permission denied", b"")
        with self.assertRaisesRegex(RuntimeError, "拒绝截屏"):
            capture_phone_png("phone")
        self.run.assert_called_once()
        self.run.return_value = CompletedProcess([], 0, b"one\tdevice\ntwo\tdevice\n", b"")
        with self.assertRaisesRegex(RuntimeError, "多台"):
            capture_phone_png()
        self.run.return_value = CompletedProcess([], 0, self.png[:-6], b"")
        with self.assertRaisesRegex(RuntimeError, "不完整"):
            capture_phone_png("phone")

    def test_copy_png_to_clipboard_sets_image_and_png_mime(self) -> None:
        from PySide6.QtGui import QImage

        png = self.png
        clipboard = MagicMock()
        with patch("ddtool.phone_screenshot.QGuiApplication.clipboard", return_value=clipboard):
            copy_png_to_clipboard(png)
        clipboard.setMimeData.assert_called_once()
        mime = clipboard.setMimeData.call_args.args[0]
        self.assertTrue(mime.hasImage())
        self.assertEqual(bytes(mime.data("image/png")), png)
        image = mime.imageData()
        self.assertIsInstance(image, QImage)
        self.assertFalse(image.isNull())
        self.assertEqual(image.format(), QImage.Format.Format_RGB32)


if __name__ == "__main__":
    unittest.main()
