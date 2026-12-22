"""Collect only reachable UCRT64 libraries and verify without MSYS2 on PATH."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pefile

sys.path.insert(0, str(Path("scripts").resolve()))
from airplay_bundle import PLUGINS

prefix = Path(os.environ["UCRT_ROOT"])
build = Path("build/win-airplay").resolve()
src = build / "UxPlay-1.73.7"
stage = build / "runtime"
binary = stage / "bin"
binary.mkdir(parents=True, exist_ok=True)
plugins = stage / "lib/gstreamer-1.0"
plugins.mkdir(parents=True, exist_ok=True)
scanner = "gst-plugin-scanner.exe"
pending = [src / "out/uxplay.exe", build / "dnssd.dll", next(prefix.rglob(scanner)),
           prefix / "bin/gst-inspect-1.0.exe"]
for name in PLUGINS:
    pending.append(next((prefix / "lib/gstreamer-1.0").glob("*gst" + name + ".dll")))
while pending:
    path = pending.pop()
    is_plugin = path.parent == prefix / "lib/gstreamer-1.0" and path.suffix == ".dll"
    dest = (plugins if is_plugin else binary) / path.name
    if dest.exists():
        continue
    shutil.copyfile(path, dest)
    with pefile.PE(str(dest), fast_load=True) as pe:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
            dll = prefix / "bin" / entry.dll.decode()
            if dll.is_file() and dll.name.lower() != "dnssd.dll":
                pending.append(dll)

for name in ("uxplay.exe", "dnssd.dll", scanner):
    if not (binary / name).is_file():
        raise FileNotFoundError(binary / name)

env = dict(os.environ, PATH=str(Path(os.environ["SystemRoot"]) / "System32"),
           GST_PLUGIN_SYSTEM_PATH_1_0=str(plugins), GST_PLUGIN_PATH_1_0="",
           GST_PLUGIN_SCANNER_1_0=str(binary / scanner), GST_REGISTRY_1_0=str(build / "test.bin"))
inspect = binary / "gst-inspect-1.0.exe"
for element in ["avdec_h264", "jpegenc", "rtph264pay", "rtph264depay", "tcpclientsink",
                "h264parse", "decodebin", "videoconvert"]:
    subprocess.run([inspect, element], env=env, check=True, stdout=subprocess.DEVNULL)
inspect.unlink()
shutil.copyfile(src / "LICENSE", stage / "UxPlay-LICENSE")
shutil.copyfile(build / "ux.tgz", stage / "UxPlay-source.tar.gz")
shutil.copytree("scripts/win-airplay", stage / "adapter")
shutil.copytree(prefix / "share/licenses", stage / "licenses")
archive = Path("dist/DDTool-Windows-x64.airplay.zip")
archive.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in stage.rglob("*"):
        if f.is_file():
            z.write(f, f.relative_to(stage))
with archive.open("rb") as stream:
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
manifest = dict(embedded=False, registrationSignal=True, size=archive.stat().st_size, sha256=digest,
                directory="airplay-win-" + digest[:16])
directory = build / "manifest"
directory.mkdir(exist_ok=True)
(directory / "runtime.json").write_text(json.dumps(manifest))
print(manifest)
with open(os.environ["GITHUB_ENV"], "a") as output:
    print(f"DDTOOL_AIRPLAY_DIR={directory}", file=output)
