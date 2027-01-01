import hashlib
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from ddtool import file_tools as tools
from ddtool.shell_shortcuts import Activation
from ddtool.windows_shortcuts import launch_command


class ToolsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.root / "中文 项目 & '"
        self.folder.mkdir()

    def test_photo_details(self):
        path = self.folder / "照片.jpg"
        exif = Image.Exif()
        exif[271] = "Sample"
        exif[34665] = {36867: "2026:12:01 00:00:00"}
        exif[34853] = {1: "N", 2: (30, 0, 0), 3: "W", 4: (110, 0, 0)}
        Image.new("RGB", (200, 150)).save(path, exif=exif)
        details = {}
        summary = tools.run(path, "dimensions", details=details)
        self.assertEqual(details["图像"]["宽高比"], "4 : 3")
        self.assertIn("Sample", details["EXIF"].values())
        self.assertIn("2026:12:01 00:00:00", details["拍摄参数"].values())
        self.assertIn("30.0000000, -110.0000000", details["GPS"].values())
        self.assertNotIn("110.0000000", summary)

    def test_images(self):
        path = self.folder / "照片.PNG"
        Image.effect_noise((2000, 80), 70).convert("RGBA").save(path)
        original = path.read_bytes()
        for key in tools.IMAGES:
            with self.subTest(key=key):
                result = tools.run(path, key)
                if key == "dimensions":
                    self.assertIn("2000 × 80", result)
                    continue
                if key == "pdf":
                    self.assertTrue(
                        Path(result.split("：", 1)[1]).read_bytes().startswith(b"%PDF")
                    )
                    continue
                with Image.open(result.split("：", 1)[1]) as out:
                    out.load()
                    self.assertEqual(
                        out.size,
                        {
                            "resize": (1920, 77),
                            "square": (80, 80),
                            "rotate": (80, 2000),
                            "left": (80, 2000),
                            "thumb": (320, 13),
                            "circle": (80, 80),
                            "avatar": (512, 512),
                        }.get(key, (2000, 80)),
                    )
                    self.assertEqual(
                        out.format,
                        {"compress": "WEBP", "webp": "WEBP", "jpeg": "JPEG"}.get(
                            key, "PNG"
                        ),
                    )
        self.assertEqual(path.read_bytes(), original)
        self.assertIn("-1.png", tools.run(path, "png"))

    def test_video_profiles(self):
        from ddtool.resources import find_executable

        exe = find_executable("ffmpeg")
        probe = find_executable("ffprobe")
        if not exe or not probe:
            self.skipTest("FFmpeg unavailable")
        path = self.folder / "录像.mp4"
        tools.command(
            [
                str(exe),
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x90:rate=10",
                "-f",
                "lavfi",
                "-i",
                "anullsrc",
                "-t",
                "1",
                "-c:v",
                "libx264",
                str(path),
            ]
        )
        details = {}
        summary = tools.run(path, "vinfo", details=details)
        self.assertIn("160 × 90", summary)
        self.assertEqual(details["视频轨 #0"]["编码"], "h264")
        self.assertIn("采样率 (Hz)", details["音频轨 #1"])
        self.assertIn("封装格式", details["封装信息"])
        for key in tools.VIDEOS:
            with self.subTest(key=key):
                result = tools.run(path, key)
                if key == "vinfo":
                    self.assertIn("width=160", result)
                elif result.startswith("已保存"):
                    data = json.loads(
                        tools.command(
                            [
                                str(probe),
                                "-v",
                                "error",
                                "-of",
                                "json",
                                "-show_streams",
                                result.split("：", 1)[1],
                            ]
                        )
                    )
                    streams = data["streams"]
                    self.assertEqual(
                        streams[0]["codec_type"], "audio" if key == "audio" else "video"
                    )
                    if key == "silent":
                        self.assertEqual(len(streams), 1)
                    if key == "vrotate":
                        self.assertEqual(streams[0]["width"], 90)
                else:
                    self.assertEqual(key, "smaller")

    def test_files(self):
        path = self.folder / "文本.json"
        path.write_bytes(b'{"a": 1}')
        for key in ("pretty", "minify"):
            self.assertEqual(
                json.loads(Path(tools.run(path, key).split("：")[1]).read_bytes()),
                {"a": 1},
            )
        self.assertIn("1 行", tools.run(path, "lines"))
        self.assertIn(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            Path(tools.run(path, "sha256").split("：")[1]).read_text(encoding="utf8"),
        )
        self.assertIn(
            path.name,
            Path(tools.run(self.folder, "manifest").split("：")[1]).read_text(
                encoding="utf8"
            ),
        )
        archive = Path(tools.run(self.folder, "zip").split("：")[1])
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(
                z.read(path.relative_to(self.root).as_posix()), path.read_bytes()
            )
        self.assertIn("CRC", tools.run(archive, "verify"))

    def test_apk(self):
        apk = self.folder / "测试 文件.APK"
        apk.touch()
        for scope in ("finder", "file"):
            req = Activation(scope, str(apk))
            self.assertEqual(Activation.decode(req.encode()).selection(), apk)
        self.assertTrue(launch_command(apk, "file").endswith(' "%1"'))
        with patch.object(tools, "_find_adb", return_value="adb"), patch.object(
            tools, "command"
        ) as cmd:
            for rows in ("a unauthorized", "a offline", "a device\nb device"):
                cmd.return_value = rows
                with self.assertRaises(RuntimeError):
                    tools.run(apk, "apk")
            cmd.side_effect = [
                "emulator-5554\tdevice",
                RuntimeError("stream failed"),
                "Success",
            ]
            self.assertIn("emulator-5554", tools.run(apk, "apk"))
            self.assertEqual(
                cmd.call_args.args[0],
                [
                    "adb",
                    "-s",
                    "emulator-5554",
                    "install",
                    "-r",
                    "-t",
                    "--no-streaming",
                    str(apk),
                ],
            )
            cmd.side_effect = [
                "a device",
                RuntimeError("INSTALL_FAILED_UPDATE_INCOMPATIBLE"),
            ]
            with self.assertRaisesRegex(RuntimeError, "INCOMPATIBLE"):
                tools.run(apk, "apk")

    def test_project(self):
        script = "@echo %1 > task.txt" if os.name == "nt" else 'echo "$1" > task.txt'
        (self.folder / tools.WRAPPER).write_text(script)
        for key in tools.GRADLE:
            tools.run(self.folder, key)
            self.assertEqual((self.folder / "task.txt").read_text().strip(), key)
