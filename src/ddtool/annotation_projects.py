"""Session-local lookup of Android display names, using the active mirror server."""

import re
import subprocess
import threading

from ddtool.mobile_manager import command


def parse_labels(raw):
    # scrcpy 4.1 wraps the package column onto a second line for long labels.
    text = raw.replace("\r", "")
    text = re.sub(r"\n {33,}(?=[\w.]+$)", " ", text, flags=re.M)
    return {
        package: label.strip()
        for label, package in re.findall(r"^ [*-] (.+?)[ \t]+([\w.]+)$", text, re.M)
        if label.strip()
    }


class AppLabels:
    def __init__(self, serial, remote):
        self.serial = serial
        self.remote = remote
        self._labels = None
        self._lock = threading.Lock()

    def lookup(self, package):
        if not package:
            return ""
        with self._lock:
            if self._labels is None:
                try:
                    raw = command(
                        self.serial,
                        "shell",
                        "CLASSPATH=" + self.remote,
                        "app_process",
                        "/",
                        "com.genymobile.scrcpy.Server",
                        "4.1",
                        "list_apps=true",
                        "cleanup=false",
                    )
                    self._labels = parse_labels(raw)
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    self._labels = {}
            return self._labels.get(package, "")

    def foreground(self):
        try:
            raw = command(self.serial, "shell", "dumpsys window | grep mCurrentFocus")
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return "", ""
        match = re.search(r"mCurrentFocus=Window\{.*? ([\w.]+)/", raw)
        package = match[1] if match else ""
        return package, self.lookup(package)
