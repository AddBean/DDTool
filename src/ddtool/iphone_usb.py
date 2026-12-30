"""Read length-prefixed USB screen frames from the bundled macOS capture process."""
import re
import select
import subprocess
import sys
import tempfile
import threading
import time

from PySide6.QtGui import QImage

from ddtool.resources import app_base_dir

_MAC_MOBILE = re.compile(r"iphone|ipad|apple mobile device", re.I)
_IOREG_NAME = re.compile(r"^\s*\+-o\s+(.+?)\s+<class ")
_IOREG_PROP = re.compile(r'^\s*"([^"]+)"\s+=\s+(.*)$')


def decode_frame(data):
    image = QImage.fromData(data, "JPEG")
    if image.isNull():
        raise RuntimeError("USB 画面解码失败")
    return image


def _mask_serial(serial):
    serial = (serial or "").strip()
    if len(serial) > 4:
        return "***" + serial[-4:]
    return serial or "USB"


def _iphone_row(key, model, serial):
    model = model or "iPhone"
    return dict(key=key, model=model, label=f"{model} · {_mask_serial(serial)}")


def parse_mac_usb(text):
    rows = []
    current = None

    def finish():
        if not current:
            return
        name = current.get("USB Product Name") or current.get("kUSBProductString") or current.get("name") or ""
        if not _MAC_MOBILE.search(name):
            return
        serial = current.get("USB Serial Number") or current.get("kUSBSerialNumberString") or current.get("name")
        model = "iPad" if "ipad" in name.casefold() else "iPhone"
        rows.append(_iphone_row(serial, model, serial))

    for line in text.splitlines():
        named = _IOREG_NAME.match(line)
        if named:
            finish()
            current = {"name": named.group(1).split("@", 1)[0]}
            continue
        if current is None:
            continue
        prop = _IOREG_PROP.match(line)
        if not prop:
            continue
        value = prop.group(2).strip().strip('"')
        current[prop.group(1)] = value
    finish()
    unique = []
    seen = set()
    for row in rows:
        if row["key"] in seen:
            continue
        seen.add(row["key"])
        unique.append(row)
    return unique


def windows_iphone_rows(devices):
    rows = []
    for instance_id in devices:
        serial = str(instance_id).rsplit("\\", 1)[-1]
        rows.append(_iphone_row(instance_id, "iPhone", serial))
    return rows


def iphone_status(rows):
    if not rows:
        return "未检测到 iPhone。请用数据线连接、解锁并信任这台电脑。", False
    if len(rows) > 1:
        return "请只连接一台 iPhone 或 iPad。", False
    return f"{rows[0]['model']} · 已连接", True


def list_iphones():
    if sys.platform == "win32":
        from ddtool.iphone_usb_win import list_apple_devices
        return windows_iphone_rows(list_apple_devices())
    if sys.platform != "darwin":
        return []
    try:
        result = subprocess.run(["ioreg", "-p", "IOUSB", "-l", "-w0"], capture_output=True, timeout=4, check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_mac_usb(result.stdout.decode(errors="replace"))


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
