import hashlib
import io
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from ddtool import airplay, mirror_components
from ddtool.mirror_session import Session, decode, keypress, paste, touch, recv_exact


class MirrorTests(unittest.TestCase):
    def test_touch_uses_video_coordinates_and_clamps_outside(self):
        data = touch(1, 1.1, -.1, 570, 1280)
        self.assertEqual(struct.unpack(">BBqIIHHHII", data),
                         (2, 1, -2, 569, 0, 570, 1280, 0, 0, 0))

    def test_control_packets(self):
        self.assertEqual(keypress(3), struct.pack(">BBIIIBBIII", 0, 0, 3, 0, 0, 0, 1, 3, 0, 0))
        self.assertEqual(paste("中"), struct.pack(">BQBI", 9, 0, 1, 3) + "中".encode())
        with self.assertRaises(ValueError):
            paste("a" * 262144)

    def test_truncated_and_oversized_frames(self):
        with self.assertRaises(ConnectionError):
            decode(io.BytesIO(b"h264"), Mock(), Mock())
        with self.assertRaises(ValueError):
            decode(io.BytesIO(b"h264" + struct.pack(">QI", 0, 0xffffffff)), Mock(), Mock())

    def test_rotation_resets_decoder(self):
        av = Mock()
        av.CodecContext.create.return_value.decode.return_value = []
        session = struct.pack(">III", 1 << 31, 570, 1280)
        config = struct.pack(">QI", 1 << 62, 1) + b"A"
        packet = struct.pack(">QI", 1 << 61, 1) + b"B"
        with self.assertRaises(ConnectionError):
            decode(io.BytesIO(b"h264" + session + config + packet + session + packet), av, Mock())
        self.assertEqual(av.CodecContext.create.call_count, 2)
        self.assertEqual([x.args[0] for x in av.Packet.call_args_list], [b"AB", b"B"])

    def test_clipboard_packet_split(self):
        sock = Mock()
        sock.recv.side_effect = [b"a", b"bc", b""]
        self.assertEqual(recv_exact(sock, 3), b"abc")
        with self.assertRaises(ConnectionError):
            recv_exact(sock, 1)

    def test_cancel_interrupts_socket(self):
        session = Session()
        session.video = Mock()
        session.cancel()
        self.assertTrue(session.stop.is_set())
        session.video.shutdown.assert_called_once()

    def test_component_integrity_and_cache(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("av/test", b"test")
        raw = data.getvalue()
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as tmp, patch("urllib.request.urlopen", side_effect=lambda *a, **kw: io.BytesIO(raw)) as fetch:
            dest = Path(tmp) / "test"
            with self.assertRaises(ValueError):
                mirror_components.install(dest, ("url", "wrong"), stop, Mock())
            self.assertFalse(dest.exists())
            for _ in range(2):
                mirror_components.install(dest, ("url", hashlib.sha256(raw).hexdigest()), stop, Mock())
            self.assertEqual((dest / "av/test").read_bytes(), b"test")
            self.assertEqual(fetch.call_count, 2)

    def test_airplay_name_pin_and_early_video_reconnect(self):
        for protected in (False, True):
            with self.subTest(protected=protected), \
                    patch.object(airplay, "resolve", return_value=("uxplay", None)), \
                    patch.object(airplay.subprocess, "Popen") as start, \
                    patch.object(airplay.socket, "socket") as socket, \
                    patch.object(airplay, "receive") as receive:
                server = socket.return_value.__enter__.return_value
                server.getsockname.return_value = ("127.0.0.1", 1234)
                server.accept.side_effect = [(server, None), (server, None)]
                start.return_value.__enter__.return_value.stdout = io.BytesIO()
                start.return_value.__enter__.return_value.poll.return_value = None

                def read_stream(client, stop, show):
                    if receive.call_count == 1:
                        raise ConnectionResetError()
                    show("frame")

                receive.side_effect = read_stream
                messages, frames = [], []
                receiver = airplay.AirPlay(True) if protected else airplay.AirPlay()
                receiver.run(messages.append, frames.append)
                cmd = start.call_args.args[0]
                self.assertEqual(cmd[cmd.index("-n") + 1], "豆荚助手")
                self.assertIn("-nh", cmd)
                self.assertIn("豆荚助手", messages[-1])
                self.assertEqual(frames, ["frame"])
                if protected:
                    pin = cmd[cmd.index("-pin") + 1]
                    self.assertRegex(pin, r"^\d{4}$")
                    self.assertIn(pin, messages[-1])
                else:
                    self.assertNotIn("-pin", cmd)
                    self.assertNotIn("-pw", cmd)
                    self.assertIn("免配对码", messages[-1])

    def test_windows_registration_failure_keeps_code_not_secrets(self):
        env = {"DDTOOL_AIRPLAY_WAIT_DNS": "1", "GST_REGISTRY_1_0": "existing.bin"}
        with patch.object(airplay, "resolve", return_value=("uxplay.exe", env)), \
                patch.object(airplay.subprocess, "Popen") as start:
            proc = start.return_value.__enter__.return_value
            proc.stdout = io.BytesIO(b"pin = 9876\nDDTOOL_DNS_ERROR 87\n")
            proc.poll.return_value = 1
            messages = []
            with self.assertRaisesRegex(airplay.ReceiverExit, "系统错误 87") as caught:
                airplay.AirPlay().run(messages.append, Mock())
            self.assertNotIn("9876", str(caught.exception))
            self.assertNotIn("豆荚助手", "".join(messages))
            start.assert_called_once()

    def test_airplay_fallback_uses_fresh_registry_once(self):
        env = {"GST_REGISTRY_1_0": "old.bin"}
        receiver = airplay.AirPlay()
        failure = airplay.ReceiverExit(1, b"Required gstreamer plugin missing")
        with patch.object(airplay, "resolve", return_value=("uxplay.exe", env)), \
                patch.object(receiver, "_serve", side_effect=[failure, failure]) as serve:
            with self.assertRaises(airplay.ReceiverExit):
                receiver.run(Mock(), Mock())
            self.assertEqual(serve.call_count, 2)
            retry = serve.call_args.args[1]
            self.assertEqual(retry["GST_REGISTRY_FORK"], "no")
            self.assertNotEqual(retry["GST_REGISTRY_1_0"], env["GST_REGISTRY_1_0"])

    def test_airplay_diagnostics_are_bounded(self):
        tail, ready = bytearray(), threading.Event()
        airplay.read_output(io.BytesIO(b"x" * 30000 + b"\nDDTOOL_AIRPLAY_READY\n"), tail, ready)
        self.assertTrue(ready.is_set())
        self.assertLessEqual(len(tail), 16384)
        self.assertIn("动态库", str(airplay.ReceiverExit(0xc0000135, b"")))

    def test_airplay_stream_split_and_combined_jpegs(self):
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        image = QImage(32, 16, QImage.Format_RGB888)
        image.fill(0)
        self.assertTrue(image.save(buf, "JPEG"))
        data = bytes(buf.data())
        client = Mock()
        client.recv.side_effect = [data[:-1], data[-1:] + data, b""]
        frames = []
        airplay.receive(client, threading.Event(), frames.append)
        self.assertEqual([frame.size() for frame in frames], [image.size()] * 2)
