import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject

from ddtool.mirror_view import MirrorView


FIXTURES = Path(__file__).with_name("qt_fixtures")


def fixture(name):
    return (FIXTURES / name).read_bytes()


class QuickTimeProtocolTests(unittest.TestCase):
    def test_ping_packet_matches_known_bytes(self):
        from ddtool.qt_protocol import ping_packet
        self.assertEqual(ping_packet(), bytes.fromhex("10000000676e69700000000001000000"))

    def test_hpd1_packet_matches_reference_fixture(self):
        from ddtool.qt_protocol import hpd1_packet
        self.assertEqual(hpd1_packet(), fixture("asyn-hpd1"))

    def test_hpa1_packet_matches_reference_fixture(self):
        from ddtool.qt_protocol import hpa1_packet
        clock = struct.unpack_from("<Q", fixture("asyn-hpa1"), 8)[0]
        self.assertEqual(hpa1_packet(clock), fixture("asyn-hpa1"))

    def test_need_packet_uses_device_clock(self):
        from ddtool.qt_protocol import need_packet
        clock = struct.unpack_from("<Q", fixture("asyn-need"), 8)[0]
        self.assertEqual(need_packet(clock), fixture("asyn-need"))

    def test_cvrp_exposes_device_clock_and_h264_parameter_sets(self):
        from ddtool.qt_protocol import parse_cvrp
        packet = parse_cvrp(fixture("cvrp-request")[4:])
        self.assertTrue(packet.device_clock)
        self.assertEqual(packet.sps[0] & 31, 7)
        self.assertEqual(packet.pps[0] & 31, 8)
        self.assertGreater(packet.width, 0)
        self.assertGreater(packet.height, 0)

    def test_avc_parameter_sets_use_full_lengths_and_skip_extra_sps(self):
        from ddtool.qt_protocol import _avc_parameter_sets

        sps = b"\x67" + bytes(255)
        pps = b"\x68\x01"
        blob = b"\x01\x64\x00\x33\xff\xe2\x01\x00" + sps + b"\x00\x01\x67\x01\x00\x02" + pps
        self.assertEqual(_avc_parameter_sets(blob), (sps, pps))
        with self.assertRaises(ValueError):
            _avc_parameter_sets(blob[:-1])

    def test_first_video_frame_decodes(self):
        try:
            import av
        except ImportError:
            self.skipTest("PyAV is an optional mirror component")
        from ddtool.iphone_usb_win import H264Decoder
        from ddtool.qt_protocol import QtSession

        session = QtSession()
        session.handle(fixture("cvrp-request")[4:])
        _, packets = session.handle(fixture("asyn-feed")[4:])
        image, = H264Decoder(av).decode(packets[0])
        self.assertEqual((image.width(), image.height()), (1126, 2436))

    def test_feed_extracts_length_prefixed_nalus(self):
        from ddtool.qt_protocol import parse_feed, annexb_from_avcc
        sample = parse_feed(fixture("asyn-feed")[4:])
        self.assertTrue(sample.avcc)
        annexb = annexb_from_avcc(sample.avcc)
        self.assertTrue(annexb.startswith(b"\x00\x00\x00\x01"))
        self.assertIn(b"\x00\x00\x00\x01", annexb[4:])

    def test_clock_request_subscribes_once_to_display_only(self):
        from ddtool.qt_protocol import QtSession, clock_reply, hpd0_packet, hpd1_packet
        session = QtSession(clock=lambda: 123)
        request = fixture("cwpa-request1")
        correlation = struct.unpack_from("<Q", request, 20)[0]
        replies, frames = session.handle(request[4:])
        self.assertEqual(replies, [hpd1_packet(), clock_reply(correlation, 123)])
        self.assertEqual(frames, [])
        self.assertEqual(session.shutdown(), [hpd0_packet()])

    def test_session_replies_to_handshake_and_emits_video(self):
        from ddtool.qt_protocol import QtSession, ping_packet
        session = QtSession(clock=lambda: 0x1000)
        replies, frames = session.handle(ping_packet()[4:])
        self.assertEqual(replies, [ping_packet()])
        replies, frames = session.handle(fixture("cwpa-request1")[4:])
        kinds = [item[4:8] for item in replies]
        self.assertIn(b"nysa", kinds)
        self.assertIn(b"ylpr", kinds)
        replies, _ = session.handle(fixture("afmt-request")[4:])
        self.assertEqual(replies[0][4:8], b"ylpr")
        replies, _ = session.handle(fixture("cvrp-request")[4:])
        self.assertTrue(any(item[4:8] == b"ylpr" for item in replies))
        self.assertTrue(session.need)
        replies, frames = session.handle(fixture("asyn-feed")[4:])
        self.assertTrue(frames)
        self.assertTrue(frames[0].startswith(b"\x00\x00\x00\x01"))
        self.assertEqual(replies[-1], session.need)

    def test_afmt_reply_matches_fixture_when_correlation_matches(self):
        from ddtool.qt_protocol import afmt_reply
        request = fixture("afmt-request")
        correlation = struct.unpack_from("<Q", request, 20)[0]
        self.assertEqual(afmt_reply(correlation), fixture("afmt-reply"))

    def test_clock_replies_match_handshake_fixtures(self):
        from ddtool.qt_protocol import clock_reply
        cwpa = fixture("cwpa-request1")
        correlation = struct.unpack_from("<Q", cwpa, 20)[0]
        clock = struct.unpack_from("<Q", fixture("cwpa-reply1"), 20)[0]
        self.assertEqual(clock_reply(correlation, clock), fixture("cwpa-reply1"))
        clok = fixture("clok-request")
        correlation = struct.unpack_from("<Q", clok, 20)[0]
        clock = struct.unpack_from("<Q", fixture("clok-reply"), 20)[0]
        self.assertEqual(clock_reply(correlation, clock), fixture("clok-reply"))


class WindowsUsbSupportTests(unittest.TestCase):
    def setUp(self):
        self.owner = QObject()
        self.owner._settings = Mock()
        self.owner._settings.value.return_value = 1
        self.owner.busy = False
        self.view = MirrorView(self.owner)
        self.addCleanup(self.view.close)

    def test_usb_supported_on_windows_and_mac(self):
        with patch("ddtool.mirror_view.IS_MACOS", False), patch("ddtool.mirror_view.IS_WINDOWS", True):
            self.assertTrue(self.view.usb)
        with patch("ddtool.mirror_view.IS_MACOS", True), patch("ddtool.mirror_view.IS_WINDOWS", False):
            self.assertTrue(self.view.usb)

    def test_windows_usb_launch_uses_shared_session(self):
        from ddtool.iphone_usb import IPhoneUSB
        with patch("ddtool.mirror_view.IS_MACOS", False), patch("ddtool.mirror_view.IS_WINDOWS", True), \
             patch.object(self.view, "_launch") as launch:
            self.view.iphoneUsb()
            launch.assert_called_once()
            self.assertIsInstance(launch.call_args.args[0], IPhoneUSB)

    def test_libusb_package_is_version_pinned(self):
        from ddtool.iphone_usb_win import LIBUSB_PACKAGE
        url, digest = LIBUSB_PACKAGE
        self.assertIn("libusb-win32-bin-1.4.0.3.zip", url)
        self.assertEqual(len(digest), 64)

    def test_usb_structures_match_packed_libusb_layout(self):
        import ctypes
        from ddtool.iphone_usb_win import (
            UsbBus, UsbConfigDescriptor, UsbDevice, UsbDeviceDescriptor,
            UsbEndpointDescriptor, UsbInterface, UsbInterfaceDescriptor,
        )
        self.assertEqual(ctypes.sizeof(UsbDeviceDescriptor), 18)
        self.assertEqual(UsbEndpointDescriptor.extra.offset, 9)
        self.assertEqual(UsbInterfaceDescriptor.endpoint.offset, 9)
        self.assertEqual(UsbConfigDescriptor.interface.offset, 9)
        self.assertEqual(ctypes.sizeof(UsbDevice._fields_[2][1]), 512)
        self.assertEqual(UsbDevice.bus.offset, 528)
        self.assertEqual(UsbDevice.descriptor.offset, 536)
        self.assertEqual(UsbDevice.config.offset, 554)
        self.assertEqual(UsbBus.devices.offset, 528)
        self.assertEqual(ctypes.sizeof(UsbInterface), 12)

    def test_filter_install_uses_full_usb_instance_id(self):
        from ddtool.iphone_usb_win import filter_command, is_mobile_device
        device = r"USB\VID_05AC&PID_12A8\00008030-001A2B3C"
        self.assertEqual(filter_command(device), 'install "--device=USB\\VID_05AC&PID_12A8\\00008030-001A2B3C"')
        self.assertTrue(is_mobile_device("USBAAPL64", "Apple Mobile Device USB Device"))
        self.assertTrue(is_mobile_device("AppleUSB", "Apple Mobile Device USB Composite Device"))
        self.assertFalse(is_mobile_device("HidUsb", "Apple Keyboard"))

    def test_store_composite_target_requires_online_parent(self):
        from ddtool import iphone_usb_win as usb
        name = "VID_05AC&PID_12A8"
        info = {"Service": "usbccgp", "LowerFilters": ["AppleLowerFilter"]}
        with patch.object(usb, "_device_present") as present, \
             patch.object(usb, "_reg_value", side_effect=lambda node, key: node.get(key, "")):
            present.return_value = True
            self.assertEqual(usb._capture_target(name, "phone", info), r"USB\VID_05AC&PID_12A8\phone")
            for suffix in ("&MI_00", "&MI_01", "&MI_02"):
                self.assertIsNone(usb._capture_target(name + suffix, "child", info))
            present.return_value = False
            self.assertIsNone(usb._capture_target(name, "old", info))

    def test_store_phone_reaches_download_without_legacy_service(self):
        from ddtool import iphone_usb_win as usb
        session = Mock()
        session.stop.is_set.return_value = False
        with patch.object(usb, "list_apple_devices", return_value=["phone"]), \
             patch.object(usb, "ensure_libusb", side_effect=InterruptedError) as download:
            with self.assertRaises(InterruptedError):
                usb.run_windows(session, Mock(), Mock())
            download.assert_called_once()

    def test_offline_timeout_before_download(self):
        from ddtool import iphone_usb_win as usb
        session = Mock()
        session.stop.is_set.return_value = False
        with patch.object(usb, "list_apple_devices", return_value=[]), \
             patch.object(usb.time, "monotonic", side_effect=[0, 21]), \
             patch.object(usb, "ensure_libusb") as download:
            with self.assertRaisesRegex(RuntimeError, "在线"):
                usb.run_windows(session, Mock(), Mock())
            download.assert_not_called()

    def test_multiple_phones_do_not_install_filters(self):
        from ddtool import iphone_usb_win as usb
        with patch.object(usb, "list_apple_devices", return_value=["one", "two"]), \
             patch.object(usb, "_elevate") as elevate:
            with self.assertRaisesRegex(RuntimeError, "只连接一台"):
                usb.ensure_filter(Path("."), Mock())
            elevate.assert_not_called()

    def test_bulk_write_keeps_embedded_nul_bytes(self):
        from ddtool.iphone_usb_win import usb_buffer
        payload = b"rply\x00\x01\x00tmfa"
        buf = usb_buffer(payload)
        self.assertEqual(bytes(buf[:len(payload)]), payload)


class LibusbInstallTests(unittest.TestCase):
    def test_runtime_extracts_only_needed_driver_files(self):
        from ddtool.iphone_usb_win import prepare_libusb
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        archive = folder / "libusb.zip"
        import zipfile
        with zipfile.ZipFile(archive, "w") as zipped:
            prefix = "libusb-win32-bin-1.4.0.3/bin/"
            for name in ("amd64/install-filter.exe", "amd64/libusb0.dll", "amd64/libusb0.sys",
                         "x86/libusb0.sys", "x86/libusb0_x86.dll",
                         "libusb0.inf", "libusb0.cat", "amd64/install-filter.pdb"):
                zipped.writestr(prefix + name, name.encode())
        target = folder / "libusb"
        prepare_libusb(target, archive)
        self.assertTrue((target / "install-filter.exe").is_file())
        self.assertTrue((target / "amd64" / "libusb0.dll").is_file())
        self.assertTrue((target / "amd64" / "libusb0.sys").is_file())
        self.assertTrue((target / "x86" / "libusb0_x86.dll").is_file())
        self.assertTrue((target / "libusb0.inf").is_file())
        self.assertFalse((target / "install-filter.pdb").exists())


class UsbStreamTests(unittest.TestCase):
    def test_empty_reads_reconnect_once_and_report_timeout(self):
        from ddtool import iphone_usb_win as usb
        session, pipe = Mock(), Mock()
        session.stop.is_set.return_value = session.stop.wait.return_value = False
        pipe.read_packet.return_value = None
        with patch.object(usb, "list_apple_devices", return_value=["phone"]), \
             patch.object(usb, "ensure_libusb", return_value=Path(".")), \
             patch.object(usb, "decoder"), patch.object(usb, "ensure_filter") as install, \
             patch.object(usb, "_wait_for_pipe", return_value=pipe) as connect, \
             patch.object(usb.time, "monotonic", side_effect=[0, 1, 14, 16, 29]):
            with self.assertRaisesRegex(RuntimeError, "未响应"):
                usb.run_windows(session, Mock(), Mock())
            self.assertEqual(connect.call_count, 2)
            self.assertEqual(pipe.close.call_count, 2)
            install.assert_called_once()

    def test_first_frame_clears_timeout(self):
        from ddtool import iphone_usb_win as usb
        pipe, stop, decode, receive = Mock(), Mock(), Mock(), Mock()
        stop.is_set.side_effect = [False, False, False, False, True]
        pipe.read_packet.side_effect = [b"frame", None]
        decode.decode.return_value = ["image"]
        with patch.object(usb, "QtSession") as protocol, patch.object(usb.time, "monotonic", side_effect=[0]):
            protocol.return_value.handle.return_value = ([], [b"h264"])
            self.assertTrue(usb._stream(pipe, stop, Mock(), receive, decode, 0))
        receive.assert_called_once_with("image")
        pipe.close.assert_called_once()

    def test_ping_wait_reconnects_when_phone_drops(self):
        from ddtool import iphone_usb_win as usb
        pipe, stop = Mock(), Mock()
        reads = {"count": 0}

        def read(_timeout=500):
            reads["count"] += 1
            if reads["count"] > 3:
                stop.is_set.return_value = True
            return None

        stop.is_set.return_value = False
        pipe.read_packet.side_effect = read
        pipe.usb.apple_devices.return_value = []
        with patch.object(usb.time, "monotonic", return_value=0):
            self.assertFalse(usb._stream(pipe, stop, Mock(), Mock(), Mock(), 0))
        self.assertLessEqual(reads["count"], 2)
        pipe.close.assert_called_once()

    def test_dropped_phone_reconnects_instead_of_waiting_for_ping(self):
        from ddtool import iphone_usb_win as usb
        session = Mock()
        session.stop.is_set.return_value = session.stop.wait.return_value = False
        dropped, recovered = Mock(), Mock()
        dropped.read_packet.return_value = None
        dropped.usb.apple_devices.return_value = []
        recovered_reads = {"count": 0}

        def recovered_read(_timeout=500):
            recovered_reads["count"] += 1
            if recovered_reads["count"] == 1:
                return b"frame"
            session.stop.is_set.return_value = True
            return None

        recovered.read_packet.side_effect = recovered_read
        dropped_reads = {"count": 0}

        def dropped_read(_timeout=500):
            dropped_reads["count"] += 1
            if dropped_reads["count"] > 4:
                session.stop.is_set.return_value = True
            return None

        dropped.read_packet.side_effect = dropped_read
        decode = Mock()
        decode.decode.return_value = ["image"]
        with patch.object(usb, "list_apple_devices", return_value=["phone"]), \
             patch.object(usb, "ensure_libusb", return_value=Path(".")), \
             patch.object(usb, "decoder", return_value=decode), \
             patch.object(usb, "ensure_filter"), \
             patch.object(usb, "H264Decoder", return_value=decode), \
             patch.object(usb, "_wait_for_pipe", side_effect=[dropped, recovered]) as connect, \
             patch.object(usb, "QtSession") as protocol, \
             patch.object(usb.time, "monotonic", return_value=0):
            protocol.return_value.handle.return_value = ([], [b"h264"])
            usb.run_windows(session, Mock(), Mock())
        self.assertEqual(connect.call_count, 2)
        self.assertLessEqual(dropped_reads["count"], 2)
        dropped.close.assert_called()
        recovered.close.assert_called()

    def test_timeout_asks_replug_when_pairing_service_lost_phone(self):
        from ddtool import iphone_usb_win as usb
        session, pipe = Mock(), Mock()
        session.stop.is_set.return_value = session.stop.wait.return_value = False
        reads = {"count": 0}

        def read(_timeout=500):
            reads["count"] += 1
            if reads["count"] > 8:
                session.stop.is_set.return_value = True
            return None

        pipe.read_packet.side_effect = read
        pipe.usb.apple_devices.return_value = ["phone"]
        seen = {"count": 0}

        def listed():
            seen["count"] += 1
            return ["phone"] if seen["count"] == 1 else []

        with patch.object(usb, "list_apple_devices", side_effect=listed), \
             patch.object(usb, "ensure_libusb", return_value=Path(".")), \
             patch.object(usb, "decoder"), patch.object(usb, "ensure_filter"), \
             patch.object(usb, "_wait_for_pipe", return_value=pipe), \
             patch.object(usb.time, "monotonic", side_effect=[0, 1, 14, 16, 29, 30, 31]):
            with self.assertRaisesRegex(RuntimeError, "Apple Devices"):
                usb.run_windows(session, Mock(), Mock())


class UsbSelectionTests(unittest.TestCase):
    def setUp(self):
        from ddtool import iphone_usb_win as usb
        self.module = usb
        self.usb = usb.LibUsb0.__new__(usb.LibUsb0)
        self.dll = self.usb.dll = Mock()
        self.phone, self.mux = Mock(), Mock()
        for device in (self.phone, self.mux):
            device.contents.descriptor.idVendor = 0x05AC
            device.contents.descriptor.idProduct = 0x12A8
            device.contents.descriptor.bNumConfigurations = 0
            device.contents.config = None
            device.contents.descriptor.iSerialNumber = 1
            device.contents.descriptor.iProduct = 2
        self.strings = {
            self.phone: [b" abc12345 ", b"iPhone"],
            self.mux: [b"ABC12345", b"Apple USB Multiplexor"],
        }

        def read(handle, index, buf, size):
            data = self.strings[handle][index - 1]
            if data is None:
                return -1
            buf.value = data
            return len(data)

        self.dll.usb_get_string_simple.side_effect = read
        self.dll.usb_open.side_effect = lambda device: device
        self.dll.usb_set_configuration.return_value = 0
        self.dll.usb_claim_interface.return_value = 0
        self.usb.apple_devices = Mock(return_value=[self.mux, self.phone])
        self.usb.qt_config = Mock(return_value=None)
        self._report_active_configuration(4)
        self.qt = (5, Mock(bInterfaceNumber=3, bAlternateSetting=0, bNumEndpoints=2, endpoint=[
            Mock(bmAttributes=2, bEndpointAddress=0x81, wMaxPacketSize=512),
            Mock(bmAttributes=2, bEndpointAddress=2, wMaxPacketSize=512),
        ]))

    def test_stale_first_fragment_reconnects_once(self):
        stop = Mock()
        stop.is_set.return_value = False
        pipe = Mock()
        pipe.read_packet.side_effect = self.module.InvalidPacketLength("bad length")
        self.assertFalse(self.module._stream(pipe, stop, Mock(), Mock(), Mock(), 0))
        pipe.close.assert_called_once_with(restore_mode=True)
        with self.assertRaises(self.module.InvalidPacketLength):
            self.module._stream(pipe, stop, Mock(), Mock(), Mock(), 1)

    def test_usb_reuses_read_buffer_without_returning_previous_tail(self):
        pipe = self.module.UsbPipe(self.usb, self.phone, 2, 0x86, 5)
        chunks = iter([b"abcdef", b"xy"])

        def read(handle, ep, buf, size, timeout):
            chunk = next(chunks)
            buf[:len(chunk)] = chunk
            return len(chunk)

        self.dll.usb_bulk_read.side_effect = read
        self.assertEqual(pipe._read(512, 500), b"abcdef")
        self.assertEqual(pipe._read(65536, 500), b"xy")
        first, second = self.dll.usb_bulk_read.call_args_list
        self.assertIs(first.args[2], second.args[2])

    def test_stop_before_ping_releases_before_disabling_without_bulk_write(self):
        pipe = self.module.UsbPipe(self.usb, self.phone, 2, 0x86, 5)
        stop = Mock()
        stop.is_set.return_value = True
        self.dll.usb_control_msg.return_value = 0
        self.assertTrue(self.module._stream(pipe, stop, Mock(), Mock(), Mock(), 0))
        pipe.close(restore_mode=True)
        self.dll.usb_bulk_write.assert_not_called()
        self.assertEqual([call[0] for call in self.dll.method_calls], [
            "usb_release_interface", "usb_control_msg", "usb_close",
        ])
        self.dll.usb_control_msg.assert_called_once_with(
            self.phone, 0x40, 0x52, 0, 0, None, 0, 1000)

    def test_single_device_opens_without_probe(self):
        self._report_active_configuration(5)
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        pipe = self.module._open_qt_pipe(self.usb)
        self.assertIs(pipe.handle, self.phone)
        self.dll.usb_get_string_simple.assert_not_called()
        pipe.close()
        self.dll.usb_close.assert_called_once_with(self.phone)

    def test_enable_parent_in_either_order(self):
        for devices in ([self.phone, self.mux], [self.mux, self.phone]):
            with self.subTest(first=devices[0]):
                self.dll.reset_mock()
                self.usb.apple_devices.return_value = devices
                with self.assertLogs(self.module.logger, level="INFO") as logs:
                    self.assertIsNone(self.module._open_qt_pipe(self.usb))
                self.assertIn("去重=1", str(logs.output))
                self.assertIn("***2345", str(logs.output))
                self.assertNotIn("ABC12345", str(logs.output).upper())
                self.dll.usb_control_msg.assert_called_with(self.phone, 0x40, 0x52, 0, 2, None, 0, 1000)
                self.assertEqual(self.dll.usb_close.call_count, 3)

    def test_descriptor_log_includes_alt_and_endpoints(self):
        setting = self.qt[1]
        setting.bInterfaceClass = 255
        setting.bInterfaceSubClass = 42
        setting.bInterfaceProtocol = 0
        iface = Mock(num_altsetting=1, altsetting=[setting])
        self.phone.contents.config = [Mock(bConfigurationValue=5, bNumInterfaces=1, interface=[iface])]
        self.phone.contents.descriptor.bNumConfigurations = 1
        with self.assertLogs(self.module.logger, level="INFO") as logs:
            self.module._log_descriptors(self.phone)
        for field in ("config=5", "iface=3 alt=0 class=FF/2A", "addr=0x81", "addr=0x02"):
            self.assertIn(field, str(logs.output))

    def test_slow_reenumeration_after_accepted_switch(self):
        stop, status = Mock(), Mock()
        stop.is_set.return_value = stop.wait.return_value = False
        self.usb.apple_devices.side_effect = [[self.phone], [], [], [self.mux]]
        self.usb.qt_config.side_effect = [None, self.qt]

        def control(handle, req_type, request, value, index, buf, length, timeout):
            if request == 0x52:
                return 0
            buf[0] = 5 if self.usb.mode_requests else 4
            return 1

        self.dll.usb_control_msg.side_effect = control
        with patch.object(self.module, "LibUsb0", return_value=self.usb), \
                patch.object(self.module.time, "monotonic", side_effect=[0, 1, 21, 65]):
            pipe = self.module._wait_for_pipe(Path("."), stop, status=status)
        self.assertEqual(self.usb.mode_requests, 1)
        status.assert_called_once()
        self.assertIsNotNone(pipe)
        pipe.close()

    def test_can_cancel_during_extended_wait(self):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False, True]
        self.usb.apple_devices.side_effect = [[self.phone], []]
        self.dll.usb_control_msg.side_effect = [1, 0]
        with patch.object(self.module, "LibUsb0", return_value=self.usb), \
                patch.object(self.module.time, "monotonic", side_effect=[0, 1, 21]):
            self.assertIsNone(self.module._wait_for_pipe(Path("."), stop))
        self.assertEqual(stop.wait.call_count, 2)

    def test_mode_timeout_preserves_result_and_driver_error(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.dll.usb_strerror.return_value = b"invalid argument"
        stop = Mock()
        stop.is_set.return_value = False
        for result, reason in [(0, "未发现 QuickTime 接口.*0x52 返回 0"), (-22, "rc=-22 invalid argument")]:
            self.dll.usb_control_msg.side_effect = [1, result]
            with self.subTest(result=result), patch.object(self.module, "LibUsb0", return_value=self.usb), \
                    patch.object(self.module.time, "monotonic", side_effect=[0, 21]), \
                    self.assertLogs(self.module.logger, level="INFO") as logs:
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.module._wait_for_pipe(Path("."), stop)
                self.assertIn("PID=12A8", str(logs.output))
                self.assertIn("index=0x02", str(logs.output))
                self.dll.usb_close.assert_called_with(self.phone)

    def test_refresh_prefers_active_qt_interface(self):
        self.usb.apple_devices.side_effect = [[self.mux, self.phone], [self.phone, self.mux]]
        self._report_active_configuration(5)
        self.usb.qt_config.side_effect = [None, None, None, self.qt]
        stop = Mock()
        stop.is_set.return_value = stop.wait.return_value = False
        with patch.object(self.module, "LibUsb0", return_value=self.usb):
            pipe = self.module._wait_for_pipe(Path("."), stop)
        self.dll.usb_claim_interface.assert_called_once_with(self.mux, 3)
        self.assertEqual((pipe.in_ep, pipe.out_ep), (0x81, 2))
        pipe.close()
        self.assertEqual(self.dll.usb_close.call_count, 6)

    def test_distinct_or_unknown_serial_never_merges(self):
        self.strings[self.mux][1] = b"iPhone"
        for serial in (b"ABC99999", None, b"", b"  ", b"ABC?2345"):
            with self.subTest(serial=serial):
                self.dll.reset_mock()
                self.strings[self.mux][0] = serial
                with self.assertRaisesRegex(RuntimeError, "只连接一台"):
                    self.module._open_qt_pipe(self.usb)
                self.assertEqual(self.dll.usb_close.call_count, 2)
                self.dll.usb_control_msg.assert_not_called()

    def test_failed_probe_keeps_unknown_device_separate(self):
        self.dll.usb_open.side_effect = [None, self.phone]
        with self.assertRaisesRegex(RuntimeError, "只连接一台"):
            self.module._open_qt_pipe(self.usb)
        self.dll.usb_close.assert_called_once_with(self.phone)
        self.dll.usb_control_msg.assert_not_called()

    def _report_active_configuration(self, value):
        def control(handle, req_type, request, wvalue, index, buf, length, timeout):
            if (req_type, request, length) == (0x80, 0x08, 1) and buf is not None:
                buf[0] = value
                return 1
            return 0

        self.dll.usb_control_msg.side_effect = control

    def test_fragmented_ping_survives_read_error_and_preserves_next_packet(self):
        from ddtool.qt_protocol import QtSession, ping_packet
        ping = ping_packet()
        chunks = iter([ping[:2], -116, ping[2:] + ping])

        def read(handle, ep, buf, size, timeout):
            self.assertEqual((ep, size), (0x86, 512))
            self.assertTrue(0 < timeout <= 500)
            chunk = next(chunks)
            if isinstance(chunk, int):
                return chunk
            buf[:len(chunk)] = chunk
            return len(chunk)

        self.dll.usb_bulk_read.side_effect = read
        self.dll.usb_strerror.return_value = "读取超时".encode()
        pipe = self.module.UsbPipe(self.usb, self.phone, 2, 0x86, 5)
        with self.assertLogs(self.module.logger, level="INFO") as logs:
            self.assertIsNone(pipe.read_packet(500))
            payload = pipe.read_packet(500)
            self.assertEqual(QtSession().handle(payload), ([ping], []))
            self.assertEqual(pipe.read_packet(500), payload)
        self.assertIn("rc=-116 读取超时", str(logs.output))
        self.assertIn(ping.hex(), str(logs.output))
        self.assertIn("bytes=2", str(logs.output))

    def test_active_five_reads_live_interface_without_reenabling(self):
        self.usb.apple_devices.return_value = [self.phone]
        config = bytes.fromhex("09 02 20 00 01 05 00 80 32 09 04 02 01 02 ff 2a ff 00 "
                               "07 05 86 02 00 02 00 07 05 05 02 00 02 00")
        device = bytes([18, 1]) + bytes(15) + bytes([4])

        def control(handle, req_type, request, value, index, buf, length, timeout):
            self.assertEqual(req_type, 0x80)
            raw = b"\x05" if request == 8 else {0x100: device, 0x204: config}[value]
            buf[:] = raw[:length]
            return length

        self.dll.usb_control_msg.side_effect = control
        self.dll.usb_set_altinterface.return_value = 0
        pipe = self.module._open_qt_pipe(self.usb)
        self.assertEqual((pipe.iface, pipe.in_ep, pipe.out_ep, pipe.packet_size), (2, 0x86, 5, 512))
        self.dll.usb_set_altinterface.assert_called_once_with(self.phone, 1)
        self.dll.usb_set_configuration.assert_not_called()
        pipe.close()

    def test_active_five_missing_interface_never_sends_enable(self):
        self.usb.apple_devices.return_value = [self.phone]
        self._report_active_configuration(5)
        for _ in range(5):
            self.assertIsNone(self.module._open_qt_pipe(self.usb))
        self.assertEqual(self.usb.descriptor_probes, 3)
        self.assertTrue(all(c.args[1] == 0x80 for c in self.dll.usb_control_msg.call_args_list))
        self.dll.usb_claim_interface.assert_not_called()
        self.assertEqual(self.dll.usb_close.call_count, 5)

    def test_live_descriptor_rejects_invalid_or_one_way_interfaces(self):
        raw = bytes.fromhex("09 02 20 00 01 05 00 80 32 09 04 02 00 02 ff 2a ff 00 "
                            "07 05 86 02 00 02 00 07 05 05 02 00 02 00")
        for offset, value in [(5, 4), (9, 0), (15, 0), (27, 0x85), (28, 3)]:
            data = bytearray(raw)
            data[offset] = value
            self.assertIsNone(self.module._parse_active_qt(data, 5))
        self.assertIsNone(self.module._parse_active_qt(raw[:-1], 5))

    def test_inactive_qt_reenables_once_and_bounds_configuration_calls(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        self._report_active_configuration(4)
        self.dll.usb_set_configuration.return_value = -22
        for _ in range(8):
            self.assertIsNone(self.module._open_qt_pipe(self.usb))
        requests = [c.args[1:5] for c in self.dll.usb_control_msg.call_args_list]
        self.assertEqual(requests.count((0x40, 0x52, 0, 2)), 1)
        self.assertEqual(requests.count((0, 9, 5, 0)), 2)
        self.assertEqual(self.dll.usb_set_configuration.call_count, 4)
        self.assertEqual(self.dll.usb_close.call_count, 8)
        self.dll.usb_claim_interface.assert_not_called()
        self._report_active_configuration(5)
        pipe = self.module._open_qt_pipe(self.usb)
        self.dll.usb_claim_interface.assert_called_once()
        pipe.close()

    def test_reconnect_discards_stale_configuration_and_failed_probe(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        values = iter([5, -5, 4, 4, 4])

        def control(handle, req_type, request, value, index, buf, size, timeout):
            active = next(values)
            if active < 0:
                return active
            buf[0] = active
            return 1

        self.dll.usb_control_msg.side_effect = control
        stop = Mock()
        stop.wait.return_value = stop.is_set.return_value = False
        self.assertTrue(self.module._stable_device(self.usb, stop, self.module.time.monotonic() + 20))
        self.assertEqual(self.dll.usb_close.call_count, 5)
        self.dll.usb_claim_interface.assert_not_called()
        self.dll.usb_set_configuration.assert_not_called()

    def test_cached_incomplete_alt_zero_does_not_hide_valid_alternate(self):
        missing = Mock(bAlternateSetting=0, bNumEndpoints=0, endpoint=None,
                       bInterfaceClass=255, bInterfaceSubClass=42)
        valid = self.qt[1]
        valid.bAlternateSetting = 1
        valid.bInterfaceClass = 255
        valid.bInterfaceSubClass = 42
        iface = Mock(num_altsetting=2, altsetting=[missing, valid])
        self.phone.contents.config = [Mock(bConfigurationValue=5, bNumInterfaces=1, interface=[iface])]
        self.phone.contents.descriptor.bNumConfigurations = 1
        lookup = self.module.LibUsb0.qt_config
        self.assertEqual(lookup(self.usb, self.phone), (5, valid))
        valid.endpoint[0].bEndpointAddress = 0x80
        self.assertIsNone(lookup(self.usb, self.phone))

    def test_switch_success_without_active_change_never_claims(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        self.assertIsNone(self.module._open_qt_pipe(self.usb))
        self.dll.usb_claim_interface.assert_not_called()
        self.dll.usb_close.assert_called_once_with(self.phone)

    def test_transient_open_and_configuration_failures_do_not_enable_mode(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.dll.usb_open.side_effect = [None, self.phone]
        self.dll.usb_control_msg.side_effect = [-5]
        for _ in range(2):
            self.assertIsNone(self.module._open_qt_pipe(self.usb))
        self.assertEqual(self.usb.mode_requests, 0)
        self.dll.usb_close.assert_called_once_with(self.phone)

    def test_alt_failure_releases_interface_before_close(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        self._report_active_configuration(5)
        self.qt[1].bAlternateSetting = 1
        self.dll.usb_set_altinterface.return_value = -22
        with self.assertRaisesRegex(RuntimeError, "备用接口"):
            self.module._open_qt_pipe(self.usb)
        self.dll.usb_release_interface.assert_called_once_with(self.phone, 3)
        self.dll.usb_close.assert_called_once_with(self.phone)

    def test_capture_loss_after_first_frame_reconnects_and_closes_once(self):
        pipe = self.module.UsbPipe(self.usb, self.phone, 3, 0x81, 2)
        pipe.config_value = 5
        pipe.read_packet = Mock(side_effect=[b"gnip", None, None, None, None])
        stop = Mock()
        stop.is_set.return_value = False
        decoder = Mock()
        decoder.decode.return_value = ["image"]
        with patch.object(self.module, "QtSession") as session:
            session.return_value.handle.return_value = ([], [b"video"])
            self.assertFalse(self.module._stream(pipe, stop, Mock(), Mock(), decoder, 0))
        pipe.close()
        self.dll.usb_release_interface.assert_called_once_with(self.phone, 3)
        self.dll.usb_close.assert_called_once_with(self.phone)

    def test_short_fragment_loop_yields_to_cancellation(self):
        pipe = self.module.UsbPipe(self.usb, self.phone, 3, 0x81, 2)
        pipe._read = Mock(return_value=b"\x10")
        with patch.object(self.module.time, "monotonic", side_effect=[0, 0.1, 0.2, 0.6]):
            self.assertIsNone(pipe.read_packet(500))
        self.assertEqual(pipe.buffer, b"\x10\x10")

    def test_cancel_during_descriptor_probe_stops_control_transfers(self):
        stop = Mock()
        stop.is_set.side_effect = [False] + [True] * 16
        self.assertIsNone(self.module._read_active_qt(self.usb, self.phone, 5, stop))
        self.dll.usb_control_msg.assert_called_once()

    def test_already_active_qt_config_claims_without_switching(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        self._report_active_configuration(5)
        pipe = self.module._open_qt_pipe(self.usb)
        self.dll.usb_set_configuration.assert_not_called()
        self.dll.usb_claim_interface.assert_called_once_with(self.phone, 3)
        self.assertEqual((pipe.in_ep, pipe.out_ep), (0x81, 2))
        pipe.close()

    def test_uninitialized_pipe_table_sets_configuration_then_claims(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        self._report_active_configuration(5)
        self.dll.usb_claim_interface.side_effect = [-22, 0]
        pipe = self.module._open_qt_pipe(self.usb)
        self.dll.usb_set_configuration.assert_called_once_with(self.phone, 5)
        self.assertEqual(self.dll.usb_claim_interface.call_count, 2)
        pipe.close()

    def test_rejected_configuration_switch_still_claims_active_interface(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        self._report_active_configuration(5)
        self.dll.usb_set_configuration.return_value = -22
        pipe = self.module._open_qt_pipe(self.usb)
        self.dll.usb_claim_interface.assert_called_with(self.phone, 3)
        self.assertEqual((pipe.in_ep, pipe.out_ep), (0x81, 2))
        pipe.close()

    def test_failed_switch_does_not_claim_inactive_qt_interface(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        self._report_active_configuration(1)
        self.dll.usb_set_configuration.return_value = -22
        self.assertIsNone(self.module._open_qt_pipe(self.usb))
        self.dll.usb_claim_interface.assert_not_called()
        self.dll.usb_close.assert_called_with(self.phone)

    def test_control_set_configuration_recovers_rejected_switch(self):
        self.usb.apple_devices.return_value = [self.phone]
        self.usb.qt_config.return_value = self.qt
        active = {"value": 1}

        def control(handle, req_type, request, wvalue, index, buf, length, timeout):
            if (req_type, request, length) == (0x80, 0x08, 1) and buf is not None:
                buf[0] = active["value"]
                return 1
            if (req_type, request, wvalue) == (0x00, 0x09, 5):
                active["value"] = 5
                return 0
            return 0

        def set_configuration(handle, value):
            return 0 if active["value"] == 5 else -22

        self.dll.usb_control_msg.side_effect = control
        self.dll.usb_set_configuration.side_effect = set_configuration
        pipe = self.module._open_qt_pipe(self.usb)
        self.dll.usb_claim_interface.assert_called_with(self.phone, 3)
        self.assertEqual((pipe.in_ep, pipe.out_ep), (0x81, 2))
        pipe.close()
