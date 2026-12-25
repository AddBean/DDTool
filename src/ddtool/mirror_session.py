"""One scrcpy 4.1 forward tunnel. All blocking I/O belongs to the worker."""
from contextlib import ExitStack
import queue
import secrets
import select
import socket
import struct
import subprocess
import threading
import time

from PySide6.QtGui import QImage

from ddtool.mirror_components import decoder, ensure_adb
from ddtool.platform import subprocess_creation_flags
from ddtool.annotation_projects import AppLabels
from ddtool.resources import app_base_dir, bundled_scrcpy_dir


def touch(action, x, y, width, height):
    px = min(width - 1, max(0, int(x * width)))
    py = min(height - 1, max(0, int(y * height)))
    return struct.pack(">BBqIIHHHII", 2, action, -2, px, py, width, height,
                       0 if action == 1 else 65535, 0, 0)


def keypress(code):
    return b"".join(struct.pack(">BBIII", 0, action, code, 0, 0) for action in (0, 1))


def paste(text):
    data = text.encode("utf8")
    if len(data) > 256 * 1024 - 14:
        raise ValueError("剪贴板文字过长")
    return struct.pack(">BQBI", 9, 0, 1, len(data)) + data


def decode(stream, av, display):
    def read(size):
        data = stream.read(size)
        if len(data) != size:
            raise ConnectionError("手机已断开，请重新连接")
        return data

    if read(4) != b"h264":
        raise ValueError("手机未能启动 H.264 编码")
    codec = None
    config = b""
    while True:
        flags, size = struct.unpack(">QI", read(12))
        if flags >> 63:  # Session metadata, including screen rotation
            codec = av.CodecContext.create("h264", "r")
            codec.thread_count = 1
            config = b""
            continue
        if codec is None or not 0 < size <= 32 * 1024 * 1024:
            raise ValueError("镜像数据格式异常")
        data = read(size)
        if flags & (1 << 62):
            config = data
            continue
        for frame in codec.decode(av.Packet(config + data)):
            rgb = frame.reformat(format="rgb24")
            plane = rgb.planes[0]
            display(QImage(memoryview(plane), rgb.width, rgb.height, plane.line_size,
                           QImage.Format_RGB888).copy())
        config = b""


# Longest edge and frame rate caps. The encoder may produce fewer frames.
PROFILES = ((960, 24), (1280, 30), (1920, 30))


class Session:
    def __init__(self, clipboard=None, profile=1):
        self.max_size, self.max_fps = PROFILES[profile]
        self.serial = ""
        self.app_labels = None
        self.clipboard = clipboard
        self.stop = threading.Event()
        self.commands = queue.SimpleQueue()
        self.video = None

    def cancel(self):
        self.stop.set()
        if self.video:
            try:
                self.video.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def run(self, report, display):
        adb = ensure_adb(self.stop, report)
        flags = subprocess_creation_flags()

        def call(*args):
            if self.stop.is_set():
                raise InterruptedError
            result = subprocess.run([str(adb), *args], capture_output=True, timeout=10,
                                    creationflags=flags)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace").strip())
            return result.stdout.decode(errors="replace").strip()

        rows = [row.split() for row in call("devices").splitlines()[1:] if row.strip()]
        if self.serial:
            rows = [row for row in rows if row[0] == self.serial]
        if len(rows) != 1 or rows[0][1:] != ["device"]:
            raise RuntimeError("请只连接一台 Android 设备，开启 USB 调试并在手机上允许授权")
        self.serial = serial = rows[0][0]
        av = decoder(self.stop, report)
        server = bundled_scrcpy_dir() / "scrcpy-server"
        if not server.exists():
            server = app_base_dir() / "vendor/scrcpy-win64-v4.1/scrcpy-server"
        scid = f"{secrets.randbits(31):08x}"
        remote = f"/data/local/tmp/ddtool-{scid}.jar"
        report("正在连接 " + serial)
        with ExitStack() as cleanup:
            def remove(*args):
                try:
                    subprocess.run([str(adb), "-s", serial, *args], capture_output=True,
                                   timeout=3, creationflags=flags)
                except (OSError, subprocess.SubprocessError):
                    pass

            call("-s", serial, "push", str(server), remote)
            cleanup.callback(remove, "shell", "rm", "-f", remote)
            self.app_labels = AppLabels(serial, remote)
            port = int(call("-s", serial, "forward", "tcp:0", "localabstract:scrcpy_" + scid))
            cleanup.callback(remove, "forward", "--remove", f"tcp:{port}")
            proc = subprocess.Popen([str(adb), "-s", serial, "shell", "CLASSPATH=" + remote,
                "app_process", "/", "com.genymobile.scrcpy.Server", "4.1", "scid=" + scid,
                "audio=false", "tunnel_forward=true", "send_device_meta=false",
                "clipboard_autosync=false", f"max_size={self.max_size}", f"max_fps={self.max_fps}", "cleanup=false"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
            cleanup.callback(proc.wait, 3)
            cleanup.callback(proc.kill)
            addr = ("127.0.0.1", port)
            deadline = time.monotonic() + 10
            while True:
                if self.stop.wait(.08):
                    raise InterruptedError
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("移动开发服务启动失败，请尝试备用窗口")
                video = socket.create_connection(addr, timeout=2)
                try:
                    if video.recv(1) == b"\0":
                        break
                except OSError:
                    pass
                video.close()
            self.video = cleanup.enter_context(video)
            control = cleanup.enter_context(socket.create_connection(addr, timeout=2))
            video.settimeout(None)
            sending = threading.Event()
            sending.set()
            sender = threading.Thread(target=self._send, args=(control, sending), daemon=True)
            sender.start()
            cleanup.callback(sender.join, 2.5)
            cleanup.callback(sending.clear)
            if not self.stop.is_set():
                decode(cleanup.enter_context(video.makefile("rb")), av, display)

    def _send(self, control, sending):
        while not self.stop.is_set() and sending.is_set():
            try:
                if select.select([control], [], [], 0)[0]:
                    kind = control.recv(1)
                    if kind != b"\0":
                        raise ConnectionError("控制通道已断开")
                    size, = struct.unpack(">I", recv_exact(control, 4))
                    if size > 262144:
                        raise ConnectionError("剪贴板数据过大")
                    data = recv_exact(control, size)
                    if self.clipboard:
                        self.clipboard(data.decode("utf8", errors="replace"))
                control.sendall(self.commands.get(timeout=.04))
            except queue.Empty:
                continue
            except OSError:
                self.cancel()
                return


def recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise ConnectionError("控制通道已断开")
        data.extend(part)
    return data
