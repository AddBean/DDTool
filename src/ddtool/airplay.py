"""Optional UxPlay receiver. Keep the decoded stream on loopback."""
import os
import re
import secrets
import socket
import subprocess
import threading
import tempfile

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


class ReceiverExit(RuntimeError):
    def __init__(self, code, output):
        dns = re.search(rb"DDTOOL_DNS_ERROR (\d+)", output)
        lower = output.lower()
        self.plugin_error = False
        if dns:
            reason = "Windows 局域网服务注册失败，系统错误 " + dns[1].decode()
        elif b"nameconflict" in lower:
            reason = "局域网已有同名接收器，请关闭重复运行的投屏程序"
        elif b"dnssd" in lower or b"dnsservice" in lower or b"dns-sd" in lower:
            reason = "局域网服务发现失败，请检查网络连接及系统的 mDNS 设置"
        elif b"address already in use" in lower or b"bind failed" in lower:
            reason = "端口已被占用，请关闭其他投屏程序后重试"
        elif code & 0xffffffff in (0xc0000135, 0xc0000139, 0xc000007b):
            reason = "Windows 无法加载投屏动态库，请检查组件是否完整"
        elif any(key in lower for key in (b"plugin", b"no element", b"gstreamer", b"gst-")):
            self.plugin_error = True
            reason = "视频插件加载失败，请重新安装投屏组件"
        else:
            reason = "接收器意外退出"
        super().__init__(f"AirPlay · {reason}（退出码 {code:#x}）")


def read_output(stream, tail, ready):
    # Drain both streams, retaining only a bounded diagnostic window in memory.
    # Never show raw lines: they may contain device identifiers or a pairing code.
    while chunk := stream.readline(4096):
        tail.extend(chunk)
        del tail[:-16384]
        if b"DDTOOL_AIRPLAY_READY" in chunk:
            ready.set()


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
        try:
            self._serve(executable, env, pin, report, display)
        except ReceiverExit as exc:
            if not exc.plugin_error or not env or not env.get("GST_REGISTRY_1_0") or self.stop.is_set():
                raise
            report("正在重新扫描 AirPlay 视频插件…")
            # Bypass a stale registry and avoid spawning a blocked plugin scanner.
            with tempfile.TemporaryDirectory() as cache:
                retry = dict(env, GST_REGISTRY_FORK="no",
                             GST_REGISTRY_1_0=os.path.join(cache, "registry.bin"))
                self._serve(executable, retry, pin, report, display)

    def _serve(self, executable, env, pin, report, display):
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

            wait_dns = env and env.get("DDTOOL_AIRPLAY_WAIT_DNS") == "1"
            with subprocess.Popen(cmd, env=env, creationflags=subprocess_creation_flags(),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
                tail = bytearray()
                ready = threading.Event()
                reader = threading.Thread(target=read_output, args=(proc.stdout, tail, ready), daemon=True)
                reader.start()
                try:
                    if wait_dns:
                        report("正在注册 Windows 局域网投屏服务…")
                        for _ in range(100):
                            if self.stop.is_set():
                                return
                            if ready.wait(.2) or proc.poll() is not None:
                                break
                        else:
                            raise RuntimeError("AirPlay 启动超时，未收到 Windows 服务注册确认，请检查网络和投屏组件")
                    if proc.poll() is None:
                        report(hint)
                    while not self.stop.is_set():
                        code = proc.poll()
                        if code is not None:
                            reader.join(timeout=1)
                            raise ReceiverExit(code, bytes(tail))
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
                    reader.join(timeout=1)
