"""Exercise the release download, extraction and actual receiver startup."""
from pathlib import Path
import socket
import tempfile
import threading
from unittest.mock import patch

from ddtool import airplay, airplay_runtime as runtime

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "测试"
    manifest = Path("build/win-airplay/manifest/runtime.json")
    (root / "airplay").mkdir(parents=True)
    (root / "airplay/runtime.json").write_bytes(manifest.read_bytes())
    session = airplay.AirPlay()
    connected = threading.Event()

    def receive(client, stop, display):
        # The video pipeline connects to loopback without an iPhone.
        client.settimeout(3)
        try:
            client.recv(1)
        except socket.timeout:
            connected.set()
        session.cancel()

    timeout = threading.Timer(35, session.cancel)
    timeout.start()
    try:
        with patch.object(runtime, "app_base_dir", return_value=root), \
             patch.object(runtime, "mirror_cache", return_value=root / "cache"), \
             patch("urllib.request.urlopen", return_value=(Path("dist") / runtime.WINDOWS_ASSET).open("rb")), \
             patch.object(airplay, "receive", receive), \
             patch.object(airplay.subprocess, "DEVNULL", None):
            session.run(lambda _: None, lambda _: None)
        if not connected.is_set():
            raise RuntimeError("Receiver did not keep its video pipeline open")
    finally:
        timeout.cancel()
