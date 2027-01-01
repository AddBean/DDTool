from __future__ import annotations

import unittest
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


class AppIconTests(unittest.TestCase):
    def test_tray_png_is_dark_tile_without_background_chunk(self):
        path = ROOT / "assets/tray_icon.png"
        data = path.read_bytes()
        self.assertNotIn(b"bKGD", data)
        image = Image.open(path).convert("RGBA")
        self.assertEqual(image.size, (1024, 1024))
        self.assertEqual(image.getpixel((0, 0))[3], 0)
        tile = image.getpixel((512, 180))
        self.assertLess(sum(tile[:3]) / 3, 70)
        self.assertEqual(tile[3], 255)

    def test_windows_ico_keeps_transparent_corners(self):
        with Image.open(ROOT / "assets/app.ico") as ico:
            sizes = set(ico.info.get("sizes", []))
            self.assertTrue({(16, 16), (24, 24), (32, 32), (256, 256)} <= sizes)
            for size in ((16, 16), (32, 32), (256, 256)):
                frame = ico.ico.getimage(size).convert("RGBA")
                self.assertEqual(frame.getpixel((0, 0))[3], 0)
                tile = frame.getpixel((size[0] // 2, max(2, size[1] // 8)))
                self.assertLess(sum(tile[:3]) / 3, 80)
