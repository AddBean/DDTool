import ctypes
import sys
import unittest
from ctypes import wintypes
from types import SimpleNamespace

from ddtool.event_monitor import Changes, probes, adb_state, network_state
from ddtool.event_sources import WindowsEvents
from ddtool.triggers import LABELS, normalize


class EventTests(unittest.TestCase):
    def test_configuration(self):
        self.assertEqual(normalize(["unlock", "unknown", "unlock", "lock"]), ("lock", "unlock"))
        self.assertEqual(normalize("lock"), ())
        self.assertEqual(list(probes({"lock", "unlock", "exit"})), [])
        self.assertEqual(list(probes({"wifi_on", "lan_on", "adb_off"})), [network_state, adb_state])

    def test_connections_and_switch(self):
        changes = Changes()
        wifi = {("wifi", "192.168.1.0")}
        lan = {("wired", "192.168.2.0")}
        self.assertEqual(changes.update(dict(wifi=wifi, lan=set())), [])
        self.assertEqual(changes.update(dict(wifi=wifi, lan=set())), [])
        self.assertEqual(changes.update({}), [])
        self.assertEqual(changes.update(dict(wifi=set(), lan=set())), ["wifi_off", "offline"])
        self.assertEqual(changes.update(dict(wifi=set(), lan=lan)), ["lan_on", "online", "switch"])
        self.assertEqual(changes.update(dict(wifi=set(), lan={("wired", "10.0.0.0")})), ["switch"])

    def test_state_transitions(self):
        changes = Changes()
        start = dict(ac=False, saving=True, idle=True, lid_closed=True, usb={"1"}, adb=set())
        end = dict(ac=True, saving=False, idle=False, lid_closed=False, usb={"2"}, adb={"abc"})
        self.assertEqual(changes.update(start), [])
        self.assertEqual(changes.update(end), ["ac", "normal", "active", "lid_open", "usb_off", "usb_on", "adb_on"])
        self.assertEqual(changes.update(start), ["battery", "saving", "idle", "lid_closed", "usb_off", "usb_on", "adb_off"])

    def test_windows_native_messages(self):
        events = []
        source = SimpleNamespace(message_type=wintypes.MSG, hwnd=wintypes.HWND(9), emit=events.append,
                                 settings=WindowsEvents.settings, states={})

        def send(message, code, data=0):
            msg = wintypes.MSG(9, message, code, data)
            WindowsEvents.nativeEventFilter(source, b"windows_generic_MSG", ctypes.addressof(msg))

        for code in (7, 8):
            send(0x2b1, code)
        for code in (4, 18):
            send(0x218, code)
        for guid in WindowsEvents.settings:
            for value in (1, 0, 0, 1):
                data = ctypes.create_string_buffer(guid + bytes([4, 0, 0, 0, value, 0, 0, 0]))
                send(0x218, 0x8013, ctypes.addressof(data))
        self.assertEqual(events, ["lock", "unlock", "sleep", "wake", "dark", "light", "lid_closed", "lid_open"])
        self.assertTrue(set(events) <= LABELS.keys())

    @unittest.skipUnless(sys.platform == "darwin", "macOS notifications")
    def test_workspace_observer_cleanup(self):
        import AppKit
        from ddtool.event_sources import MacEvents
        events = []
        center = AppKit.NSWorkspace.sharedWorkspace().notificationCenter()
        source = MacEvents(events.append)
        try:
            center.postNotificationName_object_(AppKit.NSWorkspaceDidWakeNotification, None)
        finally:
            source.close()
        center.postNotificationName_object_(AppKit.NSWorkspaceDidWakeNotification, None)
        self.assertEqual(events, ["wake"])
