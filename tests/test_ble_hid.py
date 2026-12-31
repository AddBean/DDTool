import asyncio
import sys
import threading
import unittest
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

from PySide6.QtCore import QObject
from PySide6.QtGui import QImage

from ddtool.airplay import AirPlay
from ddtool.ble_hid import HidControl, abs_coord, char_stroke, keyboard_report, mouse_report, relative_report
from ddtool.ble_hid_windows import WinHid
from ddtool.mirror_view import MirrorView


class BleHidTests(unittest.TestCase):
    def test_advertising_tolerates_transient_aborted_state(self):
        provider, statuses = Mock(), Mock()
        type(provider).advertisement_status = PropertyMock(
            side_effect=[statuses.ABORTED, statuses.STARTED])
        with patch("ddtool.ble_hid_windows.asyncio.sleep", new_callable=AsyncMock) as wait:
            asyncio.run(WinHid._wait_for_advertising(provider, statuses))
            wait.assert_awaited_once()

    def test_failed_advertising_does_not_report_ready(self):
        statuses = Mock()
        provider = Mock(advertisement_status=statuses.ABORTED)
        with patch("ddtool.ble_hid_windows.asyncio.sleep", new_callable=AsyncMock):
            with self.assertRaisesRegex(RuntimeError, "广播启动失败"):
                asyncio.run(WinHid._wait_for_advertising(provider, statuses))

    @unittest.skipUnless(sys.platform == "win32", "Windows Bluetooth")
    def test_windows_service_policy_only_skips_device_info(self):
        from winrt.windows.devices.bluetooth import BluetoothError
        backend = WinHid(Mock())
        factory = AsyncMock()
        with patch("winrt.windows.devices.bluetooth.genericattributeprofile.GattServiceProvider",
                   create_async=factory):
            factory.return_value = Mock(error=BluetoothError.DISABLED_BY_POLICY)
            self.assertIsNone(asyncio.run(backend._service("180A")))
            with self.assertRaisesRegex(RuntimeError, "1812.*DISABLED_BY_POLICY"):
                asyncio.run(backend._service("1812"))
            factory.return_value = Mock(error=BluetoothError.RADIO_NOT_AVAILABLE)
            with self.assertRaisesRegex(RuntimeError, "打开电脑蓝牙"):
                asyncio.run(backend._service("180F"))
            provider = Mock()
            factory.return_value = Mock(error=BluetoothError.SUCCESS, service_provider=provider)
            self.assertIs(asyncio.run(backend._service("1812")), provider)
            self.assertEqual(backend.providers, [provider])

    def test_drag_and_wheel_preserve_button_until_release(self):
        control, backend = self.connected_control()
        control.pointer(0, .25, .2)
        control.pointer(2, .5, .6)
        control.wheel(-120)
        control.pointer(1, .8, 1.2)
        control.pointer(2, .9, .8)
        self.assertEqual([call.args for call in backend.send.call_args_list], [
            (2, mouse_report(1, .25, .2)), (3, relative_report(1)),
            (2, mouse_report(1, .5, .6)),
            (3, relative_report(1, wheel=-1)), (3, relative_report(1)),
            (2, mouse_report(0, .8, 1)), (3, relative_report()),
        ])

    def test_absolute_mouse_report(self):
        self.assertEqual(abs_coord(-1), 0)
        self.assertEqual(abs_coord(2), 32767)
        self.assertEqual(mouse_report(1, 0, 1), bytes((1, 0, 0, 0xFF, 0x7F)))
        self.assertEqual(relative_report(1, wheel=-3), bytes((1, 0, 0, 0xFD)))
        self.assertEqual(keyboard_report(2, (0x04,)), bytes((2, 0, 4, 0, 0, 0, 0, 0)))
        self.assertEqual(char_stroke("A"), (0x04, True))
        self.assertEqual(char_stroke("中"), None)

    def test_control_maps_click_and_text_to_backend(self):
        backend = Mock()
        control = HidControl()
        with patch("ddtool.ble_hid._backend", return_value=backend):
            self.assertTrue(control.start())
        control._on_state(True)
        control.confirm()
        control.pointer(0, 0.25, 0.75)
        control.pointer(1, 0.25, 0.75)
        control.type_text("a")
        control.key(0x01000004)
        reports = [call.args for call in backend.send.call_args_list]
        self.assertEqual(reports[0], (2, mouse_report(1, 0.25, 0.75)))
        self.assertEqual(reports[1], (3, relative_report(1)))
        self.assertEqual(reports[2], (2, mouse_report(0, 0.25, 0.75)))
        self.assertEqual(reports[3], (3, relative_report(0)))
        self.assertEqual(reports[4], (1, keyboard_report(0, (0x04,))))
        self.assertEqual(reports[5], (1, keyboard_report()))
        self.assertEqual(reports[6], (1, keyboard_report(0, (0x28,))))
        control.stop()
        backend.stop.assert_called()

    def test_airplay_pointer_uses_hid_when_ready(self):
        owner = QObject()
        owner._settings = Mock()
        owner._settings.value.return_value = 1
        owner.busy = False
        view = MirrorView(owner)
        view.session = AirPlay(False)
        view.image = QImage(20, 40, QImage.Format_RGB888)
        view.hid.ready = True
        view.hid.pointer = Mock()
        view.hid.home = Mock()
        view.hid.type_text = Mock()
        self.assertFalse(view.controllable)
        view.hid._on_state(True)
        self.assertFalse(view.controllable)
        view.confirmHid()
        self.assertTrue(view.controllable)
        view.pointer(0, 0.2, 0.8)
        view.hid.pointer.assert_called_once_with(0, 0.2, 0.8)
        view.key(3)
        view.hid.home.assert_called_once()
        view.typeText("Hi")
        view.hid.type_text.assert_called_once_with("Hi")
        with patch("ddtool.mirror_view.QGuiApplication") as app:
            app.clipboard.return_value.text.return_value = "paste"
            view.pasteClipboard()
            view.hid.type_text.assert_called_with("paste")
        view.hid._on_state(False, "")
        self.assertFalse(view.controllable)
        self.assertIn("断开", view.hidStatus)
        view.session = None
        self.assertFalse(view.controllable)

    def connected_control(self):
        backend = Mock(clients={1: 1, 2: 2, 3: 3, 4: 4})
        control = HidControl()
        with patch("ddtool.ble_hid._backend", return_value=backend):
            control.start()
        control._on_state(True)
        control.confirm()
        return control, backend

    def test_disconnect_resets_drag_and_confirmation(self):
        control, backend = self.connected_control()
        control.pointer(0, .2, .8)
        backend.send.reset_mock()
        control._on_state(False)
        control.type_text("a")
        control._on_state(True)
        control.wheel(1)
        backend.send.assert_not_called()
        control.confirm()
        control.wheel(1)
        backend.send.assert_called_with(3, relative_report())
        control.pointer(0, .1, .5)
        control.stop()
        self.assertEqual(control._buttons, 0)

    def test_home_uses_only_one_method(self):
        control, backend = self.connected_control()
        control.home()
        self.assertEqual([c.args[0] for c in backend.send.call_args_list], [4, 4])
        backend.send.reset_mock()
        del backend.clients[4]
        control.home()
        self.assertEqual({c.args[0] for c in backend.send.call_args_list}, {2, 3})
        backend.send.assert_called_with(3, relative_report())

    def test_reject_partial_text_and_normalize_line_breaks(self):
        control, backend = self.connected_control()
        self.assertIn("未发送", control.type_text("abc中文123"))
        self.assertIn("未发送", control.type_text("x" * 513))
        backend.send.assert_not_called()
        control.type_text("a\r\nb")
        self.assertEqual(backend.send.call_count, 6)

    def test_stale_backend_cannot_reenable_control(self):
        control = HidControl()
        with patch("ddtool.ble_hid._backend", side_effect=[Mock(), Mock()]) as factory:
            control.start()
            stale = factory.call_args.args[0]
            control.start()
            stale(True)
            self.assertFalse(control.connected)
            control.stop()

    @unittest.skipUnless(sys.platform == "darwin", "CoreBluetooth")
    def test_mac_backpressure_order_target_and_disconnect(self):
        from ddtool.ble_hid_macos import MacHid
        control = HidControl()
        mac = MacHid(control._on_state)
        control._backend = mac
        control.ready = True
        mac.manager = Mock()
        mac.reports = {i: i for i in (1, 2, 3, 4)}
        notify = mac.manager.updateValue_forCharacteristic_onSubscribedCentrals_
        a, b = Mock(), Mock()
        a.identifier().UUIDString.return_value = "phone-A"
        b.identifier().UUIDString.return_value = "phone-B"
        mac.subscribe(a, 1, True)
        mac.subscribe(b, 2, True)
        mac.subscribe(b, 3, True)
        self.assertFalse(control.connected)
        for rid in (2, 3):
            mac.subscribe(a, rid, True)
        notify.assert_not_called()
        control.confirm()
        mac.subscribe(b, 1, True)
        mac.subscribe(b, 3, False)
        self.assertTrue(control.active)
        notify.return_value = False
        control.type_text("ab")
        control.pointer(0, .2, .8)
        control.pointer(1, .2, .8)
        notify.reset_mock()
        notify.return_value = True
        mac.retry()
        self.assertEqual([bytes(c.args[0]) for c in notify.call_args_list], [
            keyboard_report(0, (4,)), keyboard_report(), keyboard_report(0, (5,)),
            keyboard_report(), mouse_report(1, .2, .8), relative_report(1),
            mouse_report(0, .2, .8), relative_report()])
        self.assertTrue(all(c.args[2] == [a] for c in notify.call_args_list))
        notify.return_value = False
        control.pointer(0, .1, .9)
        mac.subscribe(a, 3, False)
        mac.subscribe(b, 3, True)
        self.assertFalse(control.connected)
        self.assertFalse(mac.pending)
        mac.subscribe(a, 3, True)
        self.assertFalse(control.active)
        self.assertEqual(mac.cache[3], relative_report())
        mac.stop()

    def test_windows_start_and_cancel_during_setup(self):
        entered = threading.Event()
        async def delayed():
            entered.set()
            await asyncio.Event().wait()
        backend = WinHid(Mock())
        backend._setup = delayed
        backend.start()
        self.assertTrue(entered.wait(2))
        backend.stop()
        backend.thread.join(2)
        self.assertFalse(backend.thread.is_alive())
        backend.on_state.assert_not_called()

    def test_windows_order_and_client_selection(self):
        sent = []
        done = threading.Event()
        backend = WinHid(Mock())
        first, second = Mock(), Mock()
        first.session.device_id.id = "first"
        second.session.device_id.id = "second"

        async def notify(value, client):
            sent.append((value, client))
            if len(sent) == 5:
                done.set()
            return Mock(status=0)

        async def setup():
            for rid in (1, 2, 3):
                backend.reports[rid] = Mock(subscribed_clients=[first, second],
                                             notify_value_for_subscribed_client_async=notify)
            backend._refresh_clients()
            backend.send(1, b"stale")
            backend.update_clients({})
            backend._refresh_clients()
            backend.release_inputs()
            backend.send(1, b"down")
            backend.send(1, b"up")

        backend._setup = setup
        with patch("ddtool.ble_hid_windows._buffer", side_effect=lambda value: value):
            backend.start()
            try:
                self.assertTrue(done.wait(2))
                self.assertEqual(sent[-2:], [(b"down", first), (b"up", first)])
            finally:
                backend.stop()
                backend.thread.join(2)
