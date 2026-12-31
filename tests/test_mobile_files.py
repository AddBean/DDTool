import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QUrl, Qt, QPoint
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from PIL import Image

from ddtool import mobile_files
from ddtool.mirror_session import Session
from ddtool.mirror_view import MirrorView


class MobileFilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = QObject()
        self.owner._settings = Mock()
        self.owner._settings.value.return_value = 1
        self.owner.busy = False
        self.owner._submit = lambda _, work, **kw: work()
        self.view = MirrorView(self.owner)
        self.view.session = Session()
        self.view.session.serial = "one"
        self.view.image = QImage(20, 40, QImage.Format_RGB888)
        self.manager = self.view.manager
        self.addCleanup(self.manager.close)

    def test_preview_types(self):
        path = self.root / "内容.txt"
        for enc in ["utf-16", "utf-8-sig", "gb18030"]:
            path.write_bytes("中文测试".encode(enc))
            self.assertEqual(mobile_files.preview(path), "中文测试")
        path.write_bytes(b"\0\x12")
        self.assertIn("00 12", mobile_files.preview(path))
        path = self.root / "文件.docx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", "<doc><p>测试文档</p></doc>")
        self.assertIn("测试文档", mobile_files.preview(path))
        self.assertIn("word/document.xml", mobile_files.archive(path))

    def test_spreadsheet_shared_strings(self):
        path = self.root / "测试.xlsx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xl/sharedStrings.xml", "<sst><si><t>手机</t></si></sst>")
            z.writestr(
                "xl/worksheets/sheet1.xml",
                '<sheet><row><c t="s"><v>0</v></c><c><v>42</v></c></row></sheet>',
            )
        self.assertIn("手机\t42", mobile_files.preview(path))

    @unittest.skipIf(os.name == "nt", "local POSIX shell")
    def test_transfer_and_manage(self):
        def adb(serial, action, *args):
            self.assertEqual(serial, "one")
            if action == "shell":
                script = args[0].replace("/sdcard", str(self.root))
                if script.startswith("ls -lan"):
                    return ""
                if script.startswith("ls -1p"):
                    return "\n".join(
                        p.name + ("/" if p.is_dir() else "")
                        for p in self.root.iterdir()
                    )
                result = subprocess.run(
                    ["/bin/sh", "-c", script], capture_output=True, text=True
                )
                if result.returncode:
                    raise RuntimeError(result.stderr)
                return result.stdout
            else:
                shutil.copyfile(*(x.replace("/sdcard", str(self.root)) for x in args))

        with patch("ddtool.mobile_manager.command", adb):
            m = self.manager
            image = self.root / "图片 '$; .png"
            Image.new("RGB", (42, 30)).save(image)
            m.load("files")
            m.processFiles([image.name], "rotate")
            output = image.with_name(image.stem + "-rotate.png")
            with Image.open(output) as result:
                self.assertEqual(result.size, (30, 42))
            m.processFiles([image.name], "rotate")
            self.assertIn("同名", m.note)
            m.processFiles([image.name, output.name], "gray")
            self.assertEqual(len(list(self.root.glob("*-gray.png"))), 2)
            m.manage("mkdir", [], "目标")
            m.manage("copy", [image.name, output.name], "")
            m.enter("目标")
            m.manage("paste", [], "")
            self.assertTrue((self.root / "目标" / image.name).exists())
            m.enter("..")
            m.manage("rename", [output.name], "新图.png")
            m.manage("trash", ["新图.png"], "")
            self.assertTrue((self.root / ".DDToolTrash/新图.png").exists())
            m.manage("new", [], "../invalid")
            self.assertIn("有效名称", m.note)
            m.reset()
            self.assertEqual(m.stagedCount, 0)

    def test_detected_previews(self):
        import gzip
        import plistlib
        import sqlite3
        import tarfile
        from email.message import EmailMessage
        from contextlib import closing

        contact = self.root / "朋友.vcf"
        contact.write_text(
            "BEGIN:VCARD\nFN:小明\nTEL;TYPE=CELL:123\nEND:VCARD", encoding="utf-8"
        )
        self.assertIn("电话：123", mobile_files.preview(contact))
        event = self.root / "会议.ics"
        event.write_text(
            "BEGIN:VEVENT\nSUMMARY:周会\nDTSTART;TZID=Asia/Shanghai:20270101T100000",
            encoding="utf-8",
        )
        self.assertIn("Asia/Shanghai", mobile_files.preview(event))
        path = self.root / "缓存"
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE notes(title TEXT)")
        self.assertIn("notes(title TEXT)", mobile_files.preview(path))
        path.write_bytes(plistlib.dumps({"name": "你好"}, fmt=plistlib.FMT_BINARY))
        self.assertIn("你好", mobile_files.preview(path))
        path.write_bytes(gzip.compress("日志".encode()))
        self.assertEqual(mobile_files.preview(path), "日志")
        message = EmailMessage()
        message["Subject"] = "测试邮件"
        message.set_content("正文")
        email = self.root / "邮件.eml"
        email.write_bytes(message.as_bytes())
        self.assertIn("测试邮件", mobile_files.preview(email))
        self.assertIn("正文", mobile_files.preview(email))
        archive = self.root / "files.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            bundle.add(email, arcname="mail.eml")
        self.assertIn("mail.eml", mobile_files.preview(archive))
        self.assertFalse((self.root / "mail.eml").exists())
        self.assertEqual(mobile_files.open_mode("图.SVG"), "image")
        self.assertEqual(mobile_files.open_mode("书.azw3"), "external")
        path.write_bytes(b"%PDF-1.4")
        self.assertEqual(mobile_files.sniff(path), ".pdf")
        path.write_text("BMW", encoding="utf-8")
        self.assertEqual(mobile_files.sniff(path), "preview")
        path.write_bytes("中文".encode("utf-32"))
        self.assertEqual(mobile_files.preview(path), "中文")

    def test_temp_preview_never_replaces_original(self):
        source = self.root / "download"
        Image.new("RGB", (23, 37)).save(source, format="TIFF")

        def adb(serial, op, *args):
            if op == "pull":
                shutil.copyfile(source, args[-1])
                return ""
            return "download"

        events = []
        self.manager.previewReady.connect(lambda *args: events.append(args))
        with patch("ddtool.mobile_manager.command", adb):
            self.manager.load("files")
            self.manager.prepare("download", False)
            with Image.open(QUrl(events[-1][2]).toLocalFile()) as image:
                self.assertEqual(image.size, (23, 37))
                self.assertEqual(image.format, "PNG")
            self.assertNotIn("download", self.manager._cached)
            self.manager.prepare("download", True)
            local = Path(self.manager._cached["download"][1])
            self.assertEqual(local.read_bytes(), source.read_bytes())
            source.write_bytes(b"%PDF-1.4")
            with patch(
                "ddtool.mobile_manager.QDesktopServices.openUrl", return_value=True
            ) as launch:
                self.manager.prepare("download", False)
                self.assertTrue(launch.call_args.args[0].toLocalFile().endswith(".pdf"))

    def test_right_click(self):
        from ddtool.tray_app import _dispose_window

        engine = QQmlApplicationEngine()
        context = engine.rootContext()
        context.setContextProperty("mobile", self.manager)
        context.setContextProperty("workbench", {"busy": False})
        context.setContextProperty("mirrorView", self.view)
        qml = Path(__file__).resolve().parents[1] / "src/ddtool/qml/Test.qml"
        warnings = []
        engine.warnings.connect(
            lambda errors: warnings.extend(e.toString() for e in errors)
        )
        with patch(
            "ddtool.mobile_manager.command", return_value="A.png\nB.mp4\nC.TIFF"
        ):
            engine.loadData(
                b'import QtQuick\nWindow { visible:true; width:840; height:640; DevicePanel { section:"files"; anchors.fill:parent } }',
                QUrl.fromLocalFile(str(qml)),
            )
        self.assertTrue(engine.rootObjects(), warnings)
        window = engine.rootObjects()[0]
        self.addCleanup(_dispose_window, engine, window)
        QTest.qWait(100)

        def find(item, name):
            if item.objectName() == name:
                return item
            for child in item.childItems():
                found = find(child, name)
                if found is not None:
                    return found

        for name, key in [("A.png", "circle"), ("B.mp4", "frame")]:
            item = find(window.contentItem(), "deviceFile:" + name)
            self.assertIsNotNone(item, warnings)
            point = item.mapToScene(QPoint(30, 30)).toPoint()
            QTest.mouseClick(window, Qt.RightButton, Qt.NoModifier, point)
            QTest.qWait(80)
            button = find(window.contentItem(), "phoneTool-" + key)
            self.assertIsNotNone(button, warnings)
            self.assertGreater(button.width(), 0)
            QTest.keyClick(window, Qt.Key_Escape)
            QTest.qWait(50)

        item = find(window.contentItem(), "deviceFile:C.TIFF")
        events = []
        self.manager.previewReady.connect(lambda *args: events.append(args))

        def pull(serial, op, remote, local):
            self.assertEqual(op, "pull")
            Image.new("RGB", (40, 60)).save(local)

        with patch("ddtool.mobile_manager.command", pull):
            QTest.mouseDClick(
                window,
                Qt.LeftButton,
                Qt.NoModifier,
                item.mapToScene(QPoint(30, 30)).toPoint(),
            )
            QTest.qWait(100)
        self.assertTrue(events, warnings)
        self.assertTrue(events[0][2].endswith(".png"), events)
