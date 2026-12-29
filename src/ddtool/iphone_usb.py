"""Read length-prefixed USB screen frames from the bundled macOS capture process."""
import select
import subprocess
import sys
import tempfile
import threading
import time

from PySide6.QtGui import QImage

from ddtool.resources import app_base_dir


def decode_frame(data):
    image = QImage.fromData(data, "JPEG")
    if image.isNull():
        raise RuntimeError("USB 画面解码失败")
    return image


class IPhoneUSB:
    def __init__(self):
        self.stop = threading.Event()
        self.process = None

    def cancel(self):
        self.stop.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()

    def run(self, status, receive):
        if sys.platform == "win32":
            from ddtool.iphone_usb_win import run_windows
            return run_windows(self, status, receive)
        root = app_base_dir()
        helper = root / "iphone-usb"
        if not getattr(sys, "frozen", False):
            helper = root / "build/iphone-usb"
            subprocess.run(["bash", "scripts/build-iphone.sh", str(helper)], cwd=root, check=True)
        if self.stop.is_set():
            return
        status("正在查找 USB 屏幕，请解锁 iPhone 并信任这台 Mac…")
        with tempfile.TemporaryFile() as log:
            proc = self.process = subprocess.Popen([str(helper)], stdout=subprocess.PIPE, stderr=log)
            try:
                deadline = time.monotonic() + 40
                stream = proc.stdout
                while not self.stop.is_set():
                    if deadline and not select.select([stream], [], [], max(0, deadline-time.monotonic()))[0]:
                        raise RuntimeError("USB 连接超时，请检查信任与相机权限")
                    header = stream.read(4)
                    if len(header) != 4:
                        break
                    size = int.from_bytes(header, "big")
                    if not 0 < size <= 32 * 1024 * 1024:
                        raise RuntimeError("USB 画面长度异常")
                    receive(decode_frame(stream.read(size)))
                    deadline = None
                if not self.stop.is_set():
                    log.seek(0)
                    errors = [line[8:] for line in log.read().decode(errors="replace").splitlines()
                              if line.startswith("DDTool: ")]
                    raise RuntimeError(errors[-1] if errors else "USB 采集已退出，请检查系统相机权限")
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                proc.stdout.close()
