import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from xml.etree import ElementTree

from ddtool import windows_menu as menu


class ModernMenuTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.exe = Path(tmp.name) / "豆荚 $ & ' tool" / "DDTool.exe"
        self.exe.parent.mkdir()
        self.exe.with_name("DDToolMenu.dll").touch()
        self.exe.with_name("DDToolMenu.publisher").write_text("CN=AddBean", encoding="utf-8")
        self.registry = MagicMock()
        self.values = {}
        self.registry.QueryValueEx.side_effect = self.read
        self.registry.SetValueEx.side_effect = lambda key, name, _, kind, value: self.values.update({name: value})
        self.registry.DeleteKey.side_effect = lambda *_: self.values.clear()
        self.enterContext(patch.dict(sys.modules, winreg=self.registry))
        self.enterContext(patch.dict(os.environ, SystemRoot="Windows"))
        self.enterContext(patch.object(menu, "supported", return_value=True))
        self.enterContext(patch.object(menu.subprocess, "CREATE_NO_WINDOW", 0, create=True))
        self.run_ps = self.enterContext(patch.object(menu.subprocess, "run"))
        self.run_ps.return_value.returncode = 0

    def read(self, key, name):
        if name not in self.values:
            raise FileNotFoundError
        return self.values[name], 1

    def install_fixture(self):
        self.exe.with_name(menu.PACKAGE).touch()
        cert = Path(__file__).resolve().parents[1] / "scripts/win-shell" / menu.CERTIFICATE
        self.exe.with_name(menu.CERTIFICATE).write_bytes(cert.read_bytes())
        self.registry.OpenKey.side_effect = FileNotFoundError
        return cert.read_bytes()

    def test_only_pinned_certificate_reaches_machine_trust_store(self):
        data = self.install_fixture()
        self.assertTrue(menu.needs_trust(self.exe))
        with self.assertRaisesRegex(ValueError, "信任"):
            menu.synchronize(self.exe, "入口", only_matching=False)
        self.run_ps.assert_not_called()
        def grant(*args, **kwargs):
            self.registry.OpenKey.side_effect = None
            return self.run_ps.return_value

        self.run_ps.side_effect = grant
        menu.trust_certificate(self.exe)
        outer = self.run_ps.call_args.args[0][-1]
        self.assertIn("-Verb RunAs", outer)
        inner = base64.b64decode(outer.split("-EncodedCommand ")[1].split("'")[0]).decode("utf-16-le")
        self.assertIn(base64.b64encode(data).decode("ascii"), inner)
        self.assertIn("'TrustedPeople', 'LocalMachine'", inner)
        self.assertNotIn(str(self.exe.parent), inner)
        menu.trust_certificate(self.exe)
        self.run_ps.assert_called_once()

    def test_tampered_certificate_and_cancelled_uac(self):
        self.install_fixture()
        self.run_ps.return_value.returncode = 1
        with self.assertRaisesRegex(ValueError, "取消"):
            menu.trust_certificate(self.exe)
        self.exe.with_name(menu.CERTIFICATE).write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "校验失败"):
            menu.trust_certificate(self.exe)
        self.run_ps.assert_called_once()

    def test_registration_repair_and_uninstall(self):
        self.exe.with_name(menu.PACKAGE).touch()
        menu.synchronize(self.exe, "工具", only_matching=False)
        self.assertEqual(self.values["Label"], "工具")
        self.assertNotIn(str(self.exe.parent), self.run_ps.call_args.args[0][-1])
        self.assertEqual(self.run_ps.call_args.kwargs["env"]["DDTOOL_ROOT"], str(self.exe.parent))
        menu.synchronize(self.exe, "操作", only_matching=False)
        self.assertEqual(self.run_ps.call_args.kwargs["env"]["DDTOOL_REMOVE"], "0")
        self.assertEqual(self.values["Label"], "操作")
        self.exe.with_name(menu.PACKAGE).write_bytes(b"updated-menu")
        menu.synchronize(self.exe, "操作", only_matching=False)
        self.assertEqual(self.run_ps.call_args.kwargs["env"]["DDTOOL_REMOVE"], "1")
        menu.synchronize(Path("other/DDTool.exe"), "", only_matching=True)
        self.assertEqual(self.run_ps.call_count, 3)
        menu.synchronize(self.exe, "", only_matching=True)
        self.assertEqual(self.run_ps.call_args.kwargs["env"]["DDTOOL_REMOVE"], "1")
        self.assertFalse(self.values)

    def test_unsigned_build_requires_existing_developer_mode(self):
        manifest = self.exe.parent / "MenuDev" / "AppxManifest.xml"
        manifest.parent.mkdir()
        manifest.touch()
        menu.synchronize(self.exe, "入口", only_matching=False)
        self.run_ps.assert_not_called()
        self.values["AllowDevelopmentWithoutDevLicense"] = 1
        self.assertEqual(menu.package_path(self.exe), manifest)
        self.exe.with_name(menu.PACKAGE).touch()
        self.assertEqual(menu.package_path(self.exe), self.exe.with_name(menu.PACKAGE))

    def test_failed_registration_does_not_claim_ownership(self):
        self.exe.with_name(menu.PACKAGE).touch()
        self.run_ps.return_value.returncode = 1
        self.run_ps.return_value.stdout = b"AppX error"
        with self.assertRaisesRegex(ValueError, "AppX error"):
            menu.synchronize(self.exe, "入口", only_matching=False)
        self.assertFalse(self.values)

    def test_manifest_routes_to_surrogate(self):
        xml = ElementTree.parse(Path(__file__).resolve().parents[1] / "scripts/win-shell/AppxManifest.xml")
        servers = xml.findall(".//{*}SurrogateServer/{*}Class")
        self.assertEqual({server.get("Path") for server in servers}, {"DDToolMenu.dll"})
        self.assertEqual({server.get("Id") for server in servers},
                         {"69BCE721-5597-44D2-AABD-17A25CB934FB", "8F3C2A11-6D47-4B9E-A215-9E70C4D81B56"})
        items = xml.findall(".//{*}FileExplorerContextMenus/{*}ItemType")
        self.assertEqual({item.get("Type") for item in items}, {"*", "Directory", r"Directory\Background"})
        verbs = {item.get("Type"): [verb.get("Clsid") for verb in item.findall("{*}Verb")] for item in items}
        self.assertEqual(set(verbs["*"]), {server.get("Id") for server in servers})
        self.assertEqual(set(verbs["Directory"]), {server.get("Id") for server in servers})
        self.assertEqual(verbs[r"Directory\Background"], ["8F3C2A11-6D47-4B9E-A215-9E70C4D81B56"])

    def test_com_exports_match_sdk_declarations(self):
        root = Path(__file__).resolve().parents[1] / "scripts/win-shell"
        source = (root / "menu.cpp").read_text(encoding="utf-8")
        self.assertRegex(source, r"STDAPI\s+DllGetClassObject\s*\(")
        self.assertRegex(source, r"STDAPI\s+DllCanUnloadNow\s*\(")
        self.assertNotIn("__declspec(dllexport)", source)
        exports = (root / "menu.def").read_text(encoding="utf-8")
        self.assertRegex(exports, r"DllGetClassObject\b")
        self.assertRegex(exports, r"DllCanUnloadNow\b")
        build = (root / "build.ps1").read_text(encoding="utf-8")
        self.assertIn("menu.def", build)
