import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from ddtool import cli, cli_install


class CliTests(unittest.TestCase):
    def test_live_tools(self):
        client = Mock()
        client.tools.return_value = {
            "device": {
                "inputSchema": {
                    "properties": {
                        "topic": {},
                        "params": {},
                        "action": {"enum": ["help", "list"]},
                    }
                }
            },
            "user_demo": {"inputSchema": {"properties": {}}},
        }
        cli.run(client, ["device", "list"])
        client.call.assert_called_with("device", {"action": "list", "params": {}})
        cli.run(client, ["device", "list"], True)
        client.call.assert_called_with("device", {"action": "help", "topic": "list"})
        cli.run(client, ["user_demo", '{"x":1}'])
        client.call.assert_called_with("user_demo", {"x": 1})
        del client.tools.return_value["user_demo"]
        with self.assertRaises(ValueError):
            cli.run(client, ["user_demo"])

    def test_install(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            Path, "home", return_value=Path(tmp)
        ), patch("sys.platform", "darwin"):
            skill = Path(tmp) / ".agents/skills/ddtool/SKILL.md"
            wrapper = Path(tmp) / ".local/bin/ddtool"
            cli_install.install()
            first = skill.read_bytes()
            cli_install.install()
            self.assertEqual(skill.read_bytes(), first)
            self.assertIn("--cli", wrapper.read_text())
            cli_install.install(False)
            self.assertFalse(skill.exists())
            self.assertFalse(wrapper.exists())
            skill.write_text("my skill")
            cli_install.install()
            self.assertEqual(skill.read_text(), "my skill")
