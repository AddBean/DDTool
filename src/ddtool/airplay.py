"""Optional UxPlay receiver. Keep the decoded stream on loopback."""
import os
import secrets
import socket
import subprocess
import threading

from PySide6.QtGui import QImage

from ddtool.platform import subprocess_creation_flags
from ddtool.airplay_runtime import resolve


RECEIVER_NAME = "豆荚助手"


def receive(client, stop, display):
    buffer = bytearray()
    client.settimeout(.4)
    while not stop.is_set():
        try:
            chunk = client.recv(65536)
        except socket.timeout:
            continue
        if not chunk:
            return
        buffer.extend(chunk)
        while (end := buffer.find(b"\xff\xd9")) >= 0:
            image = QImage.fromData(bytes(buffer[:end + 2]), "JPEG")
            del buffer[:end + 2]
            if not image.isNull():
                display(image)
        if len(buffer) > 16 * 1024 * 1024:
            raise ValueError("AirPlay 画面过大，请降低分辨率")


class AirPlay:
    def __init__(self, require_pin=False):
        self.require_pin = require_pin
        self.stop = threading.Event()

    def cancel(self):
        self.stop.set()

    def run(self, report, display):
        report("正在准备 AirPlay 组件…")
        executable, env = resolve(self.stop, report)
        if self.stop.is_set():
            return
        pin = str(1000 + secrets.randbelow(9000)) if self.require_pin else None
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            server.settimeout(.4)
            pipeline = ("config-interval=1 ! rtph264depay ! h264parse ! decodebin ! videoconvert "
                        "! jpegenc quality=85 ! tcpclientsink sync=false host=127.0.0.1 "
                        f"port={server.getsockname()[1]}")
            cmd = [str(executable), "-n", RECEIVER_NAME, "-nh", "-as", "0", "-vrtp", pipeline]
            if os.name == "posix":
                # Keep standalone UxPlay preferences from overriding the in-app settings.
                cmd.extend(["-rc", os.devnull])
            if pin:
                cmd.extend(["-pin", pin])
            hint = f"在 iPhone 屏幕镜像中选择「{RECEIVER_NAME}」"
            hint += f" · 配对码 {pin}" if pin else " · 免配对码"
            started = False

            def show(image):
                nonlocal started
                started = True
                display(image)

            with subprocess.Popen(cmd, env=env, creationflags=subprocess_creation_flags(),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
                try:
                    report(hint)
                    while not self.stop.is_set():
                        if proc.poll() is not None:
                            raise RuntimeError("AirPlay 接收器退出，请检查 UxPlay、Bonjour 和 GStreamer 插件")
                        try:
                            client, _ = server.accept()
                        except socket.timeout:
                            continue
                        with client:
                            try:
                                receive(client, self.stop, show)
                            except ConnectionResetError:
                                pass
                        # UxPlay can rebuild its video pipeline before the first frame.
                        if started:
                            return
                        if not self.stop.is_set():
                            report("等待重新连接 · " + hint)
                finally:
                    proc.kill()
