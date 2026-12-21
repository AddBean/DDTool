"""Only sample state for events selected by the user."""
import ctypes
import logging
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkInterface

from ddtool.event_sources import MacEvents, WindowsEvents
from ddtool.platform import IS_MACOS, IS_WINDOWS, subprocess_creation_flags
from ddtool.triggers import GROUPS


def network_state():
    kinds = QNetworkInterface.InterfaceType
    flags = QNetworkInterface.InterfaceFlag
    result = {"wifi": set(), "lan": set(), "vpn": set()}
    for interface in QNetworkInterface.allInterfaces():
        if not interface.flags() & flags.IsRunning or not interface.flags() & flags.IsUp:
            continue
        name = interface.name()
        label = interface.humanReadableName().lower()
        if name.startswith(("awdl", "llw", "bridge")) or any(
                word in label for word in ("virtual", "vethernet", "vmware", "local area connection*", "本地连接*")):
            continue
        if name.startswith("utun") or interface.type() == kinds.Ppp or any(
                word in label for word in ("vpn", "wireguard", "wintun", "tunnel")):
            kind = "vpn"
        elif interface.type() == kinds.Wifi:
            kind = "wifi"
        elif interface.type() == kinds.Ethernet:
            kind = "lan"
        else:
            continue
        for entry in interface.addressEntries():
            ip = entry.ip()
            if ip.isGlobal():
                # Ignore IPv6 privacy address rotation inside the same subnet.
                result[kind].add((name, ip.parseSubnet(f"{ip.toString()}/{entry.prefixLength()}")[0].toString()))
    return result


def output(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=4,
                                   creationflags=subprocess_creation_flags()).decode(errors="replace")


def idle_seconds():
    if IS_MACOS:
        quartz = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        elapsed = quartz.CGEventSourceSecondsSinceLastEventType
        elapsed.restype = ctypes.c_double
        return elapsed(0, 0xffffffff)
    info = (ctypes.c_uint32 * 2)(8, 0)
    if ctypes.windll.user32.GetLastInputInfo(info):
        return ((ctypes.windll.kernel32.GetTickCount() - info[1]) & 0xffffffff) / 1000
    raise OSError("GetLastInputInfo")


def power_state():
    if IS_MACOS:
        from Foundation import NSProcessInfo
        text = output("/usr/bin/pmset", "-g", "batt")
        state = {"ac": "AC Power" in text}
        process = NSProcessInfo.processInfo()
        if hasattr(process, "isLowPowerModeEnabled"):
            state["saving"] = process.isLowPowerModeEnabled()
        return state
    status = (ctypes.c_ubyte * 12)()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(status):
        return {}
    state = {"saving": bool(status[3])}
    if status[0] in (0, 1):
        state["ac"] = bool(status[0])
    return state


def adb_state():
    from ddtool.phone_forward import _find_adb
    adb = _find_adb()
    if not adb:
        return {}
    lines = output(str(adb), "devices").splitlines()
    return {"adb": {line.split()[0] for line in lines if line.endswith("\tdevice")}}


def usb_state():
    tree = output("/usr/sbin/ioreg", "-p", "IOUSB", "-w0")
    return {"usb": set(re.findall(r"@\w+\s+<class [^,]+, id (0x\w+)", tree))}


def lid_state():
    text = output("/usr/sbin/ioreg", "-r", "-k", "AppleClamshellState", "-d", "1")
    match = re.search(r'"AppleClamshellState" = (Yes|No)', text)
    return {"lid_closed": match[1] == "Yes"} if match else {}


def probes(events):
    if events.intersection(GROUPS["网络"]):
        yield network_state
    if events & {"ac", "battery", "saving", "normal"}:
        yield power_state
    if events & {"idle", "active"}:
        yield idle_state
    if events & {"adb_on", "adb_off"}:
        yield adb_state
    if IS_MACOS and events & {"usb_on", "usb_off"}:
        yield usb_state
    if IS_MACOS and events & {"lid_closed", "lid_open"}:
        yield lid_state


def idle_state():
    return {"idle": idle_seconds() >= 300}


class Changes:
    def __init__(self):
        self.previous = {}
        self.last_network = set()
        self.disconnected = 0

    def update(self, sample):
        events = []
        for key, value in sample.items():
            old = self.previous.get(key, value)
            self.previous[key] = value
            if value == old:
                continue
            if key in ("wifi", "lan", "vpn"):
                # A DHCP/subnet change is a switch, not a cable removal.
                old = {name for name, subnet in old}
                value = {name for name, subnet in value}
            if isinstance(value, set):
                if old - value:
                    events.append(key + "_off")
                if value - old:
                    events.append(key + "_on")
            else:
                opposite = {"ac": "battery", "idle": "active", "saving": "normal", "lid_closed": "lid_open"}
                events.append(key if value else opposite[key])
        if "wifi" in sample:
            network = sample["wifi"] | sample["lan"]
            old = self.previous.get("network", network)
            self.previous["network"] = network
            if network != old:
                if not network:
                    events.append("offline")
                    self.disconnected = time.monotonic()
                elif not old:
                    events.append("online")
                if network and self.last_network and network != self.last_network and (
                        old or time.monotonic() - self.disconnected < 30):
                    events.append("switch")
            if network:
                self.last_network = network
        return events


class EventMonitor(QObject):
    triggered = Signal(str)
    sampled = Signal(int, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.events = set()
        self.native = None
        self.generation = 0
        self.pending = False
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="event-monitor")
        self.timer = QTimer(self, interval=3000, timeout=self.poll)
        self.sampled.connect(self.receive, Qt.QueuedConnection)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self.screen_added)
        app.screenRemoved.connect(self.screen_removed)

    def screen_added(self, screen):
        self.notify("display_on")

    def screen_removed(self, screen):
        self.notify("display_off")

    def notify(self, key):
        if key in self.events:
            self.triggered.emit(key)

    def configure(self, events):
        if events == self.events:
            return
        self.events = events
        self.generation += 1
        self.changes = Changes()
        native = {"lock", "unlock", "sleep", "wake", "dark", "light"}
        if IS_WINDOWS:
            native.update(("usb_on", "usb_off", "lid_closed", "lid_open"))
        if events & native and not self.native and (IS_WINDOWS or IS_MACOS):
            self.native = (MacEvents if IS_MACOS else WindowsEvents)(self.notify)
        elif not events & native and self.native:
            self.native.close()
            self.native = None
        self.sources = tuple(probes(events))
        if self.sources:
            self.timer.start()
            self.poll()
        else:
            self.timer.stop()

    def poll(self):
        if self.pending:
            return
        self.pending = True
        self.pool.submit(self.sample, self.generation, self.sources)

    def sample(self, generation, sources):
        state = {}
        for probe in sources:
            try:
                state.update(probe())
            except Exception:
                logging.getLogger(__name__).debug("Event probe failed: %s", probe, exc_info=True)
        self.sampled.emit(generation, state)

    def receive(self, generation, sample):
        self.pending = False
        if generation == self.generation:
            for event in self.changes.update(sample):
                self.notify(event)

    def close(self):
        self.configure(set())
        self.pool.shutdown(wait=False, cancel_futures=True)
