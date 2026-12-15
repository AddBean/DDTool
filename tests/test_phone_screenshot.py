from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from ddtool.phone_screenshot import capture_phone_png, copy_png_to_clipboard


class PhoneScreenshotTests(unittest.TestCase):
    def test_capture_normalizes_crlf_png(self) -> None:
        png = b"\x89PNG\r\n\x1a\n" + b"rest"
        adb = Path("/fake/adb")
        with patch("ddtool.phone_screenshot.find_executable", return_value=adb), patch(
            "ddtool.phone_screenshot.subprocess.run"
        ) as run, patch(
            "ddtool.phone_screenshot._require_device", return_value=None
        ):
            run.return_value = MagicMock(returncode=0, stdout=png.replace(b"\n", b"\r\n"), stderr=b"")
            data = capture_phone_png()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_copy_png_to_clipboard_sets_image_and_png_mime(self) -> None:
        from io import BytesIO

        from PIL import Image
        from PySide6.QtGui import QImage

        buffer = BytesIO()
        Image.new("RGB", (1, 1), (10, 20, 30)).save(buffer, format="PNG")
        png = buffer.getvalue()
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
