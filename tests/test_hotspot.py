import json
import os
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from ddtool.hotspot import Hotspot, _SCRIPT, interpret


class HotspotTests(unittest.TestCase):
    def test_actual_state_wins_over_request(self):
        self.assertIn("未切换", interpret({"state": "Off"}, "On")["error"])
        self.assertIn("未切换", interpret({"state": "On"}, "Off")["error"])
        self.assertFalse(interpret({"state": "On"}, "On")["error"])

    def test_status_and_failure_details(self):
        result = interpret({"error": "WiFiDeviceOff", "state": "Off"}, "On")
        self.assertIn("Wi-Fi", result["error"])
        self.assertEqual(result["state"], "Off")
        self.assertIn("连接网络", interpret({"error": "NoProfile"}, "")["error"])
        self.assertIn("驱动", interpret({"error": "Unknown", "detail": "驱动异常"}, "On")["error"])
        self.assertEqual(interpret({}, "")["state"], "Unknown")

    def test_only_selected_fields_exposed(self):
        data = dict(ssid="豆荚", clients=2, limit=8, state="On", password="secret")
        result = interpret(data, "")
        self.assertEqual(result["ssid"], "豆荚")
        self.assertEqual(result["clients"], 2)
        self.assertNotIn("password", result)

    def test_only_explicit_actions_can_change_state(self):
        panel = Mock(running=False)
        with patch("ddtool.hotspot.IS_WINDOWS", True), patch.dict("os.environ", SystemRoot="C:/Windows"):
            Hotspot.request(panel, "Other")
            panel.process.start.assert_not_called()
            Hotspot.request(panel, "")
            script = panel.process.start.call_args.args[1][-1]
            self.assertIn("$target = ''", script)
            Hotspot.request(panel, "On")
            panel.process.start.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "Windows PowerShell and WinRT required")
    def test_real_windows_read_only_query(self):
        exe = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        process = subprocess.run([exe, "-NoLogo", "-NonInteractive", "-NoProfile", "-Command",
                                  _SCRIPT.replace("__TARGET__", "")],
                                 capture_output=True, timeout=30, check=True)
        result = json.loads(process.stdout.decode("utf-8-sig"))
        # Hosted runners may lack a Wi-Fi adapter. A structured diagnostic is valid.
        self.assertIn(result["state"], ("On", "Off", "Unknown", "InTransition"))
        if result["state"] == "Unknown":
            self.assertTrue(result["error"])
        self.assertNotIn("password", result)
