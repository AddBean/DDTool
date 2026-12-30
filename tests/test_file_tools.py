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
                with Image.open(result.split("：", 1)[1]) as out:
                    out.load()
                    self.assertEqual(
                        out.size,
                        {
                            "resize": (1920, 77),
                            "square": (80, 80),
                            "rotate": (80, 2000),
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
