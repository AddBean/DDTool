"""Windows iPhone USB capture using the QuickTime USB protocol."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile

from PySide6.QtGui import QImage

from ddtool.https_client import download_context
from ddtool.mirror_components import decoder
from ddtool.qt_protocol import ASYN, PING, SYNC, QtSession
from ddtool.resources import mirror_cache


LIBUSB_VERSION = "1.4.0.3"
LIBUSB_PACKAGE = (
    "https://github.com/mcuee/libusb-win32/releases/download/snapshot_1.4.0.3/libusb-win32-bin-1.4.0.3.zip",
    "49687ea33dd0655512ba294d86b748dc3674d34495075ecd1fe5c1f34a11ca1b",
)
APPLE_VID = 0x05AC
QT_SUBCLASS = 0x2A
USB_CLASS_VENDOR = 0xFF
PATH_MAX = 512
SEE_MASK_NOCLOSEPROCESS = 0x00000040
logger = logging.getLogger(__name__)


def runtime_dir():
    return mirror_cache() / f"libusb-win32-{LIBUSB_VERSION}"


def libusb_ready(target):
    target = Path(target)
    return all((target / name).is_file() for name in (
        "install-filter.exe", "libusb0.inf", "libusb0.cat",
        "amd64/libusb0.dll", "amd64/libusb0.sys", "x86/libusb0_x86.dll",
    ))


def usb_buffer(data):
    return (ctypes.c_char * len(data)).from_buffer_copy(data)


def filter_command(device):
    return f'install "--device={device}"'


def is_mobile_device(service, description):
    service = (service or "").upper()
    text = f"{service} {description or ''}".upper()
    if "USBAAPL" in service or service == "APPLEUSB":
        return True
    return any(token in text for token in ("IPHONE", "IPAD", "APPLE MOBILE DEVICE"))


def prepare_libusb(target, archive):
    target = Path(target)
    if libusb_ready(target):
        return target
    target.mkdir(parents=True, exist_ok=True)
    needed = {
        "bin/amd64/install-filter.exe": target / "install-filter.exe",
        "bin/amd64/libusb0.dll": target / "amd64" / "libusb0.dll",
        "bin/amd64/libusb0.sys": target / "amd64" / "libusb0.sys",
        "bin/x86/libusb0.sys": target / "x86" / "libusb0.sys",
        "bin/x86/libusb0_x86.dll": target / "x86" / "libusb0_x86.dll",
        "bin/libusb0.inf": target / "libusb0.inf",
        "bin/libusb0.cat": target / "libusb0.cat",
    }
    with zipfile.ZipFile(archive) as zipped:
        names = zipped.namelist()
        inf = next((name for name in names if name.endswith("bin/libusb0.inf")), "")
        prefix = inf[:-len("bin/libusb0.inf")] if inf else ""
        for source, dest in needed.items():
            member = prefix + source if prefix + source in names else source
            if member not in names:
                raise RuntimeError("USB 采集组件不完整")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zipped.read(member))
    return target


def ensure_libusb(stop, report):
    target = runtime_dir()
    if libusb_ready(target):
        return target
    report("正在下载 USB 采集组件 · 11.3 MB")
    target.parent.mkdir(parents=True, exist_ok=True)
    url, digest = LIBUSB_PACKAGE
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        archive = Path(directory) / "libusb.zip"
        checksum = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=30, context=download_context()) as response, archive.open("wb") as out:
            while data := response.read(262144):
                if stop.is_set():
                    raise InterruptedError
                checksum.update(data)
                out.write(data)
                report(f"正在下载 USB 采集组件 · {out.tell()/1048576:.1f} MB")
        if checksum.hexdigest() != digest:
            raise ValueError("USB 采集组件校验失败，请重试")
        stage = Path(directory) / "files"
        prepare_libusb(stage, archive)
        if target.exists():
            shutil.rmtree(target)
        stage.rename(target)
    return target


def _device_present(instance_id):
    # CM_LOCATE_DEVNODE_NORMAL (0) excludes disconnected registry entries.
    locate = ctypes.windll.cfgmgr32.CM_Locate_DevNodeW
    locate.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.ULONG]
    locate.restype = wintypes.ULONG
    node = wintypes.DWORD()
    return locate(ctypes.byref(node), ctypes.create_unicode_buffer(instance_id), 0) == 0


def _capture_target(name, instance, node):
    # Only the physical device, never MTP, Ethernet or other child interfaces.
    if "&MI_" in name.upper():
        return None
    instance_id = f"USB\\{name}\\{instance}"
    if not _device_present(instance_id):
        return None
    filters = _reg_value(node, "LowerFilters") or []
    if isinstance(filters, str):
        filters = [filters]
    if any(item.lower() == "applelowerfilter" for item in filters) or is_mobile_device(
            _reg_value(node, "Service"), _reg_value(node, "DeviceDesc")):
        return instance_id
    return None


def _reg_value(key, name):
    import winreg
    try:
        value, _ = winreg.QueryValueEx(key, name)
        return value
    except OSError:
        return ""


def list_apple_devices():
    if sys.platform != "win32":
        return []
    import winreg
    found = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\USB")
    except OSError:
        return []
    index = 0
    while True:
        try:
            name = winreg.EnumKey(root, index)
        except OSError:
            break
        index += 1
        if not name.upper().startswith("VID_05AC"):
            continue
        try:
            device = winreg.OpenKey(root, name)
        except OSError:
            continue
        sub = 0
        while True:
            try:
                instance = winreg.EnumKey(device, sub)
            except OSError:
                break
            sub += 1
            try:
                node = winreg.OpenKey(device, instance)
            except OSError:
                continue
            target = _capture_target(name, instance, node)
            if target:
                found.append(target)
    return found


def filter_installed(device):
    if sys.platform != "win32":
        return False
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum" + "\\" + device)
    except OSError:
        return False
    value = _reg_value(key, "UpperFilters")
    filters = [value] if isinstance(value, str) else list(value or [])
    return any(str(item).lower() == "libusb0" for item in filters)


def _elevate(executable, arguments, cwd):
    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = str(executable)
    info.lpParameters = arguments
    info.lpDirectory = str(cwd)
    info.nShow = 1
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        raise RuntimeError("需要管理员权限安装 USB 采集驱动")
    if info.hProcess:
        ctypes.windll.kernel32.WaitForSingleObject(info.hProcess, 120000)
        code = wintypes.DWORD()
        ctypes.windll.kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(info.hProcess)
        if code.value:
            raise RuntimeError("USB 采集驱动安装失败，请重新插拔数据线后重试")


def ensure_filter(runtime, report):
    devices = list_apple_devices()
    if not devices:
        raise RuntimeError("未发现 iPhone。请用数据线连接、解锁并选择信任此电脑。")
    if len(devices) > 1:
        raise RuntimeError("请只连接一台 iPhone 或 iPad。")
    pending = [device for device in devices if not filter_installed(device)]
    if not pending:
        return
    installer = runtime / "install-filter.exe"
    for device in pending:
        report("正在安装 USB 采集驱动，请在系统提示中允许。")
        _elevate(installer, filter_command(device), runtime)


class UsbDeviceDescriptor(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8),
        ("bcdUSB", ctypes.c_uint16), ("bDeviceClass", ctypes.c_uint8),
        ("bDeviceSubClass", ctypes.c_uint8), ("bDeviceProtocol", ctypes.c_uint8),
        ("bMaxPacketSize0", ctypes.c_uint8), ("idVendor", ctypes.c_uint16),
        ("idProduct", ctypes.c_uint16), ("bcdDevice", ctypes.c_uint16),
        ("iManufacturer", ctypes.c_uint8), ("iProduct", ctypes.c_uint8),
        ("iSerialNumber", ctypes.c_uint8), ("bNumConfigurations", ctypes.c_uint8),
    ]


class UsbEndpointDescriptor(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8),
        ("bEndpointAddress", ctypes.c_uint8), ("bmAttributes", ctypes.c_uint8),
        ("wMaxPacketSize", ctypes.c_uint16), ("bInterval", ctypes.c_uint8),
        ("bRefresh", ctypes.c_uint8), ("bSynchAddress", ctypes.c_uint8),
        ("extra", ctypes.c_void_p), ("extralen", ctypes.c_int),
    ]


class UsbInterfaceDescriptor(ctypes.Structure):
    _pack_ = 1


class UsbInterface(ctypes.Structure):
    _pack_ = 1


class UsbConfigDescriptor(ctypes.Structure):
    _pack_ = 1


class UsbDevice(ctypes.Structure):
    _pack_ = 1


class UsbBus(ctypes.Structure):
    _pack_ = 1


UsbInterfaceDescriptor._fields_ = [
    ("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8),
    ("bInterfaceNumber", ctypes.c_uint8), ("bAlternateSetting", ctypes.c_uint8),
    ("bNumEndpoints", ctypes.c_uint8), ("bInterfaceClass", ctypes.c_uint8),
    ("bInterfaceSubClass", ctypes.c_uint8), ("bInterfaceProtocol", ctypes.c_uint8),
    ("iInterface", ctypes.c_uint8),
    ("endpoint", ctypes.POINTER(UsbEndpointDescriptor)),
    ("extra", ctypes.c_void_p), ("extralen", ctypes.c_int),
]
UsbInterface._fields_ = [
    ("altsetting", ctypes.POINTER(UsbInterfaceDescriptor)),
    ("num_altsetting", ctypes.c_int),
]
UsbConfigDescriptor._fields_ = [
    ("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8),
    ("wTotalLength", ctypes.c_uint16), ("bNumInterfaces", ctypes.c_uint8),
    ("bConfigurationValue", ctypes.c_uint8), ("iConfiguration", ctypes.c_uint8),
    ("bmAttributes", ctypes.c_uint8), ("MaxPower", ctypes.c_uint8),
    ("interface", ctypes.POINTER(UsbInterface)),
    ("extra", ctypes.c_void_p), ("extralen", ctypes.c_int),
]
UsbDevice._fields_ = [
    ("next", ctypes.POINTER(UsbDevice)), ("prev", ctypes.POINTER(UsbDevice)),
    ("filename", ctypes.c_char * PATH_MAX),
    ("bus", ctypes.POINTER(UsbBus)),
    ("descriptor", UsbDeviceDescriptor),
    ("config", ctypes.POINTER(UsbConfigDescriptor)),
    ("dev", ctypes.c_void_p),
    ("devnum", ctypes.c_uint8),
    ("num_children", ctypes.c_ubyte),
    ("children", ctypes.POINTER(ctypes.POINTER(UsbDevice))),
]
UsbBus._fields_ = [
    ("next", ctypes.POINTER(UsbBus)), ("prev", ctypes.POINTER(UsbBus)),
    ("dirname", ctypes.c_char * PATH_MAX),
    ("devices", ctypes.POINTER(UsbDevice)),
    ("location", ctypes.c_uint32),
    ("root_dev", ctypes.POINTER(UsbDevice)),
]


def _log_descriptors(device):
    desc = device.contents.descriptor
    configs = device.contents.config
    logger.info("VID=%04X PID=%04X bNumConfigurations=%d descriptors=%s",
                desc.idVendor, desc.idProduct, desc.bNumConfigurations, bool(configs))
    if not configs:
        return
    for i in range(desc.bNumConfigurations):
        cfg = configs[i]
        logger.info("config=%d interfaces=%d", cfg.bConfigurationValue, cfg.bNumInterfaces)
        for j in range(cfg.bNumInterfaces if cfg.interface else 0):
            iface = cfg.interface[j]
            for k in range(iface.num_altsetting if iface.altsetting else 0):
                alt = iface.altsetting[k]
                endpoints = []
                for n in range(alt.bNumEndpoints if alt.endpoint else 0):
                    ep = alt.endpoint[n]
                    endpoints.append(f"addr={ep.bEndpointAddress:#04x} attr={ep.bmAttributes:#04x} "
                                     f"maxPacket={ep.wMaxPacketSize} interval={ep.bInterval}")
                logger.info("iface=%d alt=%d class=%02X/%02X/%02X endpoints=%d %s",
                            alt.bInterfaceNumber, alt.bAlternateSetting, alt.bInterfaceClass,
                            alt.bInterfaceSubClass, alt.bInterfaceProtocol, alt.bNumEndpoints, endpoints)


def _usb_error_text(error):
    if not isinstance(error, bytes):
        return ""
    try:
        return error.decode("utf-8")
    except UnicodeDecodeError:
        return error.decode("mbcs" if sys.platform == "win32" else "gb18030", errors="replace")


class LibUsb0:
    mode_requests = 0
    switch_failures = 0

    pending = ""
    last_error = ""

    def trace(self, operation, result):
        if result is None or (isinstance(result, int) and result < 0):
            error = self.dll.usb_strerror() if hasattr(self.dll, "usb_strerror") else None
            detail = _usb_error_text(error)
            self.last_error = f"{operation} rc={result} {detail}".strip()
            logger.warning("%s", self.last_error)
        else:
            logger.info("%s rc=%s", operation, result)
        return result

    def set_config(self, handle, value):
        return self.trace(f"usb_set_configuration({value})", self.dll.usb_set_configuration(handle, value))

    def claim(self, handle, number):
        return self.trace(f"usb_claim_interface({number})", self.dll.usb_claim_interface(handle, number))

    def screen_mode(self, handle, index):
        operation = (f"usb_control_msg type=0x40 request=0x52 value=0x00 index={index:#04x} "
                     "data=NULL length=0 timeout=1000ms")
        logger.info("发送 %s", operation)
        result = self.dll.usb_control_msg(handle, 0x40, 0x52, 0, index, None, 0, 1000)
        return self.trace(operation, result)

    def __init__(self, dll_path):
        loader = ctypes.WinDLL if sys.platform == "win32" else ctypes.CDLL
        self.dll = loader(str(dll_path))
        self.dll.usb_init.restype = None
        self.dll.usb_find_busses.restype = ctypes.c_int
        self.dll.usb_find_devices.restype = ctypes.c_int
        self.dll.usb_get_busses.restype = ctypes.POINTER(UsbBus)
        self.dll.usb_open.argtypes = [ctypes.POINTER(UsbDevice)]
        self.dll.usb_open.restype = ctypes.c_void_p
        self.dll.usb_close.argtypes = [ctypes.c_void_p]
        self.dll.usb_close.restype = ctypes.c_int
        self.dll.usb_get_string_simple.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_char), ctypes.c_int,
        ]
        self.dll.usb_get_string_simple.restype = ctypes.c_int
        self.dll.usb_set_configuration.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.dll.usb_set_configuration.restype = ctypes.c_int
        self.dll.usb_claim_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.dll.usb_claim_interface.restype = ctypes.c_int
        self.dll.usb_set_altinterface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.dll.usb_set_altinterface.restype = ctypes.c_int
        self.dll.usb_release_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.dll.usb_release_interface.restype = ctypes.c_int
        self.dll.usb_control_msg.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                             ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        self.dll.usb_control_msg.restype = ctypes.c_int
        self.dll.usb_bulk_read.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        self.dll.usb_bulk_read.restype = ctypes.c_int
        self.dll.usb_bulk_write.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        self.dll.usb_bulk_write.restype = ctypes.c_int
        self.dll.usb_clear_halt.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.dll.usb_clear_halt.restype = ctypes.c_int
        if hasattr(self.dll, "usb_strerror"):
            self.dll.usb_strerror.restype = ctypes.c_char_p
        self.dll.usb_init()

    def refresh(self):
        self.dll.usb_find_busses()
        self.dll.usb_find_devices()

    def apple_devices(self):
        self.refresh()
        found = []
        bus = self.dll.usb_get_busses()
        while bus:
            device = bus.contents.devices
            while device:
                desc = device.contents.descriptor
                if desc.idVendor == APPLE_VID:
                    found.append(device)
                device = device.contents.next
            bus = bus.contents.next
        return found

    def identity(self, device):
        def read_string(index):
            if not index:
                return ""
            buf = ctypes.create_string_buffer(256)
            size = self.dll.usb_get_string_simple(handle, index, buf, len(buf))
            if not 0 < size < len(buf):
                return ""
            return buf.raw[:size].decode("ascii", errors="replace").strip()

        handle = self.dll.usb_open(device)
        if not handle:
            return "", ""
        try:
            desc = device.contents.descriptor
            serial = read_string(desc.iSerialNumber)
            # Lossy conversions cannot safely identify a physical phone.
            if not serial.isprintable() or not serial.isascii() or "?" in serial:
                serial = ""
            return serial.upper(), read_string(desc.iProduct)
        finally:
            self.dll.usb_close(handle)

    def qt_config(self, device):
        configs = device.contents.config
        count = device.contents.descriptor.bNumConfigurations
        if not configs:
            return None
        for index in range(count):
            config = configs[index]
            for iface_index in range(config.bNumInterfaces if config.interface else 0):
                iface = config.interface[iface_index]
                for alt in range(iface.num_altsetting if iface.altsetting else 0):
                    setting = iface.altsetting[alt]
                    if (setting.bInterfaceClass == USB_CLASS_VENDOR
                            and setting.bInterfaceSubClass == QT_SUBCLASS
                            and setting.bAlternateSetting == 0):
                        return config.bConfigurationValue, setting
        return None


class UsbPipe:
    def __init__(self, usb, handle, iface, in_ep, out_ep, packet_size=512):
        self.usb = usb
        self.handle = handle
        self.iface = iface
        self.in_ep = in_ep
        self.out_ep = out_ep
        self.buffer = b""
        self.packet_size = packet_size
        self.first_packet = True
        self.last_read = None

    def write(self, data):
        buf = usb_buffer(data)
        written = self.usb.dll.usb_bulk_write(self.handle, self.out_ep, buf, len(data), 2000)
        if written != len(data) or data[4:8] == PING.to_bytes(4, "little"):
            self.usb.trace(f"usb_bulk_write ep={self.out_ep:#04x} size={len(data)}", written)
        if written != len(data):
            raise RuntimeError("USB 写入失败")

    def read_packet(self, timeout=1000):
        while len(self.buffer) < 4:
            # Ask for one endpoint packet during startup, before switching to
            # larger video transfers. Preserve partial headers across timeouts.
            chunk = self._read(self.packet_size if self.first_packet else 65536, timeout)
            if not chunk:
                return None
            self.buffer += chunk
        length = int.from_bytes(self.buffer[:4], "little")
        if not 8 <= length <= 16 * 1024 * 1024:
            raise RuntimeError("USB 画面长度异常")
        while len(self.buffer) < length:
            chunk = self._read(self.packet_size if self.first_packet else 65536, timeout)
            if not chunk:
                return None
            self.buffer += chunk
        packet = self.buffer[:length]
        self.buffer = self.buffer[length:]
        if self.first_packet:
            logger.info("首包 length=%d header=%s", length, packet[:16].hex())
            self.first_packet = False
        return packet[4:]

    def _read(self, size, timeout):
        buf = ctypes.create_string_buffer(size)
        got = self.usb.dll.usb_bulk_read(self.handle, self.in_ep, buf, size, timeout)
        self.last_read = got
        self.usb.trace(f"usb_bulk_read ep={self.in_ep:#04x} size={size} timeout={timeout}ms "
                       f"bytes={max(got, 0)} buffered={len(self.buffer)}", got)
        if got <= 0:
            return b""
        chunk = buf.raw[:got]
        if self.first_packet and len(self.buffer) < 16:
            logger.info("首包片段 offset=%d hex=%s", len(self.buffer), chunk[:16 - len(self.buffer)].hex())
        return chunk

    def close(self):
        try:
            self.usb.trace("usb_release_interface", self.usb.dll.usb_release_interface(self.handle, self.iface))
        finally:
            self.usb.trace("usb_close", self.usb.dll.usb_close(self.handle))


def _select_qt_device(usb, devices):
    if len(devices) == 1:
        device = devices[0]
        qt = usb.qt_config(device)
        logger.info("USB 枚举=1 去重=1 序列号=未读取 接口=%s", qt[1].bInterfaceNumber if qt else "待启用")
        return device, qt

    candidates = []
    serials = set()
    unknown = 0
    for device in devices:
        serial, product = usb.identity(device)
        if serial:
            serials.add(serial)
        else:
            unknown += 1
        name = product.casefold()
        role = 0 if "multiplexor" in name else 2 if name.startswith(("iphone", "ipad")) else 1
        qt = usb.qt_config(device)
        candidates.append(((qt is not None, role), device, qt, product))

    # Each unidentified entry remains separate, even with matching VID/PID.
    count = len(serials) + unknown
    masked = ["***" + s[-4:] if len(s) > 4 else "***" for s in sorted(serials)]
    logger.info("USB 枚举=%d 去重=%d 序列号=%s 未识别=%d", len(devices), count, masked, unknown)
    if count != 1:
        raise RuntimeError("请只连接一台 iPhone 或 iPad。")
    _, device, qt, product = max(candidates, key=lambda item: item[0])
    logger.info("USB 选择产品=%r 接口=%s", product, qt[1].bInterfaceNumber if qt else "待启用")
    return device, qt


def _active_configuration(usb, handle):
    buf = ctypes.create_string_buffer(1)
    result = usb.dll.usb_control_msg(handle, 0x80, 0x08, 0, 0, buf, 1, 1000)
    usb.trace("GET_CONFIGURATION", result)
    if result == 1:
        logger.info("active=%d", buf.raw[0])
        return buf.raw[0]
    return None


def _ensure_qt_configuration(usb, handle, config_value, active):
    if active == config_value:
        return True
    result = usb.set_config(handle, config_value)
    if result >= 0:
        return True
    # SET_CONFIGURATION can return -22 while the phone is already in the QT
    # configuration. Claiming before that switch lands opens the wrong interface
    # and the device never starts the QuickTime ping.
    if _active_configuration(usb, handle) == config_value:
        return True
    usb.trace(f"SET_CONFIGURATION({config_value})",
              usb.dll.usb_control_msg(handle, 0x00, 0x09, config_value, 0, None, 0, 1000))
    if usb.set_config(handle, config_value) >= 0:
        return True
    return _active_configuration(usb, handle) == config_value


def _claim_qt_interface(usb, handle, config_value, setting):
    if usb.claim(handle, setting.bInterfaceNumber) >= 0:
        return
    result = usb.set_config(handle, config_value)
    if result < 0 and _active_configuration(usb, handle) != config_value:
        raise RuntimeError(f"无法切换 iPhone USB 屏幕配置（{result}），请重新插拔数据线后重试")
    if usb.claim(handle, setting.bInterfaceNumber) < 0:
        raise RuntimeError(f"无法占用 USB 屏幕接口，{usb.last_error}")
    alternate = setting.bAlternateSetting
    if isinstance(alternate, int) and alternate and usb.dll.usb_set_altinterface(handle, alternate) < 0:
        raise RuntimeError("无法占用 USB 屏幕接口，请重新插拔数据线后重试")


def _enable_mode(usb, handle):
    # A successful vendor request can reset the device asynchronously.
    # Close this handle and poll fresh descriptors before any further switch.
    if usb.mode_requests >= 2:
        return
    usb.mode_requests += 1
    result = usb.screen_mode(handle, 2)
    usb.pending += f"，0x52 返回 {result}"


def _open_qt_pipe(usb):
    devices = usb.apple_devices()
    if not devices:
        return None
    for candidate in devices:
        _log_descriptors(candidate)
    device, qt = _select_qt_device(usb, devices)
    handle = usb.dll.usb_open(device)
    if not handle:
        usb.trace("usb_open", None)
        raise RuntimeError("无法打开 iPhone，请确认已安装 Apple USB 驱动并允许访问。")
    if qt is None:
        try:
            active = _active_configuration(usb, handle)
            usb.pending = f"未发现 QuickTime 接口 FF/2A，当前配置={active}"
            _enable_mode(usb, handle)
        finally:
            usb.dll.usb_close(handle)
        return None
    config_value, setting = qt

    logger.info("选择 config=%d iface=%d", config_value, setting.bInterfaceNumber)
    try:
        active = _active_configuration(usb, handle)
        if active is None and usb.mode_requests:
            usb.pending = "模式切换后暂时无法读取活动配置"
            usb.dll.usb_close(handle)
            return None
        if active != config_value and usb.switch_failures >= 2:
            usb.dll.usb_close(handle)
            return None
        if not _ensure_qt_configuration(usb, handle, config_value, active):
            usb.switch_failures += 1
            usb.pending = f"无法切换至 QuickTime 配置 {config_value}，当前配置={active}"
            if usb.switch_failures == 1:
                _enable_mode(usb, handle)
            usb.dll.usb_close(handle)
            return None
        _claim_qt_interface(usb, handle, config_value, setting)
        if _active_configuration(usb, handle) not in (None, config_value):
            raise RuntimeError("无法切换 iPhone USB 屏幕配置，请重新插拔数据线后重试")
    except Exception:
        usb.dll.usb_close(handle)
        raise
    in_ep = out_ep = None
    for index in range(setting.bNumEndpoints if setting.endpoint else 0):
        endpoint = setting.endpoint[index]
        if endpoint.bmAttributes & 0x03 != 0x02:
            continue
        if endpoint.bEndpointAddress & 0x80:
            in_ep = endpoint.bEndpointAddress
            packet_size = endpoint.wMaxPacketSize
        else:
            out_ep = endpoint.bEndpointAddress
    if in_ep is None or out_ep is None:
        usb.dll.usb_close(handle)
        raise RuntimeError("未找到 USB 屏幕端点")
    for ep in (in_ep, out_ep):
        usb.trace(f"usb_clear_halt({ep:#04x})", usb.dll.usb_clear_halt(handle, ep))
    return UsbPipe(usb, handle, setting.bInterfaceNumber, in_ep, out_ep, packet_size or 512)


class H264Decoder:
    def __init__(self, av):
        self.av = av
        self.codec = av.CodecContext.create("h264", "r")
        self.codec.thread_count = 1

    def decode(self, annexb):
        frames = []
        for frame in self.codec.decode(self.av.Packet(annexb)):
            rgb = frame.reformat(format="rgb24")
            plane = rgb.planes[0]
            frames.append(QImage(memoryview(plane), rgb.width, rgb.height, plane.line_size,
                                 QImage.Format_RGB888).copy())
        return frames


def _enable_usb_log():
    if any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
        return
    try:
        directory = mirror_cache()
        directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(directory / "iphone-usb.log", maxBytes=2_000_000,
                                      backupCount=2, encoding="utf-8")
    except OSError:
        logger.exception("无法创建 USB 日志")
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def run_windows(session, status, receive):
    _enable_usb_log()
    logger.info("开始 Windows iPhone USB 投屏")
    try:
        return _run_windows(session, status, receive)
    except Exception:
        logger.exception("Windows iPhone USB 投屏失败")
        raise


def _run_windows(session, status, receive):
    status("请用数据线连接 iPhone，解锁并选择信任此电脑…")
    wait_until = time.monotonic() + 20
    while not session.stop.is_set():
        devices = list_apple_devices()
        if devices:
            break
        if time.monotonic() > wait_until:
            raise RuntimeError("未检测到在线的 iPhone。请重新连接并解锁，在 Apple Devices 或 iTunes 中确认能看到手机。")
        time.sleep(0.5)
    if session.stop.is_set():
        return
    if len(devices) > 1:
        raise RuntimeError("请只连接一台 iPhone 或 iPad。")
    runtime = ensure_libusb(session.stop, status)
    av = decoder(session.stop, status)
    ensure_filter(runtime, status)
    decoder_h264 = H264Decoder(av)
    for attempt in range(2):
        if session.stop.is_set():
            return
        if attempt:
            status("未收到画面，正在重新连接 USB 屏幕…")
            if session.stop.wait(1):
                return
        else:
            status("正在打开 USB 屏幕，请解锁 iPhone 并保持亮屏…")
        logger.info("打开通道 attempt=%d", attempt + 1)
        pipe = _wait_for_pipe(runtime, session.stop, reconnect=bool(attempt))
        if pipe is None:
            return
        if _stream(pipe, session.stop, status, receive, decoder_h264, attempt):
            return


LOST_PHONE = "点投屏后手机掉线，Apple Devices 现在看不到这台手机。请重新插拔数据线、解锁并确认信任这台电脑。"


def _phone_listed(pipe):
    finder = getattr(getattr(pipe, "usb", None), "apple_devices", None)
    if not callable(finder):
        return True
    try:
        devices = finder()
    except Exception:
        return False
    if isinstance(devices, (list, tuple)):
        return bool(devices)
    return True


def _capture_lost(pipe):
    if not _phone_listed(pipe):
        return True
    if not isinstance(pipe, UsbPipe):
        return False
    try:
        return _active_configuration(pipe.usb, pipe.handle) is None
    except Exception:
        return True


def _stable_device(usb, stop, deadline):
    previous = None
    matches = 0
    while not stop.is_set() and time.monotonic() < deadline:
        devices = usb.apple_devices()
        sample = None
        if devices:
            device, qt = _select_qt_device(usb, devices)
            handle = usb.dll.usb_open(device)
            if handle:
                try:
                    active = _active_configuration(usb, handle)
                    if active is not None:
                        desc = device.contents.descriptor
                        sample = (desc.idProduct, desc.bNumConfigurations, active, qt[0] if qt else None)
                finally:
                    usb.dll.usb_close(handle)
        matches = matches + 1 if sample and sample == previous else 1
        previous = sample
        logger.info("关闭模式后重新枚举 sample=%s consecutive=%d", sample, matches)
        # A stale QT configuration may still answer briefly after disable.
        if sample and matches >= (5 if sample[2] == sample[3] else 3):
            return True
        if stop.wait(0.6):
            return False
    if not stop.is_set():
        raise RuntimeError("关闭投屏后 USB 设备未恢复稳定，请重新插拔数据线")
    return False


def _wait_for_pipe(runtime, stop, reconnect=False):
    usb = LibUsb0(runtime / "amd64" / "libusb0.dll")
    deadline = time.monotonic() + 20
    if reconnect and not _stable_device(usb, stop, deadline):
        return None
    while not stop.is_set():
        requests = usb.mode_requests
        logger.info("重新枚举 USB 设备")
        pipe = _open_qt_pipe(usb)
        if pipe is not None:
            return pipe
        if time.monotonic() >= deadline:
            reason = usb.pending or "未找到可用设备"
            if not usb.apple_devices():
                reason = "USB 采集驱动未识别到手机，请确认 Apple Devices 能看到手机。" + reason
            if usb.last_error:
                reason += "。最近错误 " + usb.last_error
            raise RuntimeError("无法启用 USB 屏幕，" + reason)
        if stop.wait(2 if usb.mode_requests != requests else 0.6):
            return None


def _stream(pipe, stop, status, receive, decoder_h264, attempt):
    protocol = QtSession()
    deadline = time.monotonic() + 12
    handshake = False
    try:
        logger.info("USB 接口已打开，等待 PING")
        status("USB 接口已打开，等待 iPhone 响应…")
        while not stop.is_set():
            payload = pipe.read_packet(500)
            if stop.is_set():
                break
            if payload is not None:
                if not handshake:
                    magic = int.from_bytes(payload[:4], "little")
                    kind = {PING: "PING", SYNC: "SYNC", ASYN: "ASYN"}.get(magic)
                    logger.info("握手解析 type=%s magic=%08X", kind, magic)
                    if kind:
                        handshake = True
                        status("iPhone 已响应，等待首帧画面…")
                replies, frames = protocol.handle(payload)
                for reply in replies:
                    pipe.write(reply)
                for annexb in frames:
                    for image in decoder_h264.decode(annexb):
                        receive(image)
                        deadline = None
            elif not handshake and _capture_lost(pipe):
                logger.warning("等待首包时检测到设备或配置不可用")
                # Enabling the screen config resets the phone. The old handle
                # then sits silent until the ping timeout unless we reopen.
                if not attempt:
                    return False
                if not list_apple_devices():
                    raise RuntimeError(LOST_PHONE)
                raise RuntimeError("USB 连接已断开，请重新插拔数据线、解锁并确认信任这台电脑")
            if payload is None and isinstance(pipe, UsbPipe) and pipe.last_read is not None and pipe.last_read < 0:
                # Some driver errors return immediately. Avoid spinning on a stale pipe.
                if stop.wait(0.05):
                    break
            if deadline is not None and time.monotonic() >= deadline:
                logger.warning("首帧超时 handshake=%s last_read=%s", handshake, getattr(pipe, "last_read", None))
                if not attempt:
                    return False
                if not list_apple_devices():
                    raise RuntimeError(LOST_PHONE)
                reason = "iPhone 已响应但未收到画面" if handshake else "USB 接口已打开但 iPhone 未响应"
                raise RuntimeError(reason + "，请重新插拔数据线、解锁并信任电脑，或改用 AirPlay")
        for packet in protocol.shutdown():
            try:
                pipe.write(packet)
            except Exception:
                pass
        return True
    finally:
        try:
            pipe.usb.screen_mode(pipe.handle, 0)
        except Exception:
            logger.exception("关闭投屏模式失败")
        pipe.close()
