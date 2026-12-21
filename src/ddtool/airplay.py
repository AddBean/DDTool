"""Optional UxPlay receiver. Keep the decoded stream on loopback."""
import secrets
import socket
import subprocess
import threading

from PySide6.QtGui import QImage

from ddtool.platform import subprocess_creation_flags
from ddtool.resources import find_executable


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
    def __init__(self):
        self.stop = threading.Event()

    def cancel(self):
        self.stop.set()

    def run(self, report, display):
        executable = find_executable("uxplay")
        if not executable:
            raise RuntimeError("未找到 UxPlay。内嵌投屏需要安装支持 -vrtp 的 UxPlay 和 GStreamer。")
        pin = str(1000 + secrets.randbelow(9000))
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            server.settimeout(.4)
            pipeline = ("config-interval=1 ! rtph264depay ! h264parse ! decodebin ! videoconvert "
                        "! jpegenc quality=85 ! tcpclientsink sync=false host=127.0.0.1 "
                        f"port={server.getsockname()[1]}")
            cmd = [str(executable), "-n", "DDTool", "-nh", "-pin", pin, "-as", "0",
                   "-vrtp", pipeline]
            with subprocess.Popen(cmd, creationflags=subprocess_creation_flags(),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
                try:
                    report(f"在 iPhone 屏幕镜像中选择 DDTool · 配对码 {pin}")
                    while not self.stop.is_set():
                        if proc.poll() is not None:
                            raise RuntimeError("AirPlay 接收器退出，请检查 UxPlay、Bonjour 和 GStreamer 插件")
                        try:
                            client, _ = server.accept()
                        except socket.timeout:
                            continue
                        with client:
                            receive(client, self.stop, display)
                        return
                finally:
                    proc.kill()
