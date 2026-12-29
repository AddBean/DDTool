"""Load the version-pinned private UxPlay runtime on Apple Silicon and Windows x64."""
import hashlib
import json
import shutil
import os
from pathlib import Path
import sys

from ddtool.mirror_components import install
from ddtool.resources import app_base_dir, find_executable, mirror_cache
from ddtool.updates import Release, current_version, version_tuple

ASSET = "DDTool-macOS-arm64.airplay.zip"


WINDOWS_ASSET = "DDTool-Windows-x64.airplay.zip"


def binaries():
    if sys.platform == "win32":
        return "bin/uxplay.exe", "bin/gst-plugin-scanner.exe"
    return "bin/uxplay", "libexec/gstreamer-1.0/gst-plugin-scanner"


def manifest():
    path = app_base_dir() / "airplay" / "runtime.json"
    if sys.platform in ("darwin", "win32") and path.is_file():
        return json.loads(path.read_text(encoding="utf8"))
    return None


def cache_valid(root, data):
    try:
        if not all((root / name).is_file() for name in binaries()):
            return False
        for name, digest in data.get("files", {}).items():
            with (root / name).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    return False
    except OSError:
        return False
    return True


def describe():
    data = manifest()
    if not data:
        return "需安装支持 -vrtp 的 UxPlay 和 GStreamer。"
    if data["embedded"]:
        return "组件已内置，首次使用时自动解压。"
    if all((mirror_cache() / data["directory"] / name).is_file() for name in binaries()):
        return "投屏组件已就绪。"
    return f"首次使用自动下载投屏组件（{data['size']/1000000:.1f} MB）。"


def resolve(stop, report):
    data = manifest()
    if not data:
        executable = find_executable("uxplay")
        if not executable:
            raise RuntimeError("未找到 UxPlay。内嵌投屏需要支持 -vrtp 的 UxPlay 和 GStreamer。")
        return executable, None

    root = mirror_cache() / data["directory"]
    executable, scanner = binaries()
    if root.is_dir() and not cache_valid(root, data):
        shutil.rmtree(root)
    asset = WINDOWS_ASSET if sys.platform == "win32" else ASSET
    if data["embedded"]:
        source = app_base_dir() / "airplay" / asset
    else:
        version = current_version()
        version_tuple(version)
        source = Release("v" + version, asset, data["size"], data["sha256"]).url
    install(root, (source, data["sha256"]), stop, report,
            executable_paths=(executable, scanner),
            expected_size=data["size"])
    plugins = str(root / "lib/gstreamer-1.0")
    env = os.environ.copy()
    env.update(GST_PLUGIN_PATH_1_0="", GST_PLUGIN_SYSTEM_PATH_1_0=plugins,
               GST_REGISTRY_1_0=str(root / "registry.bin"),
               GST_PLUGIN_SCANNER_1_0=str(root / scanner))
    if sys.platform == "win32":
        # Plugin loading can otherwise pick up libraries from another GStreamer install.
        env["PATH"] = str(root / "bin") + os.pathsep + env.get("PATH", "")
        for key in ("GST_PLUGIN_PATH", "GST_PLUGIN_SYSTEM_PATH", "GST_PLUGIN_SCANNER",
                    "GST_REGISTRY", "GST_REGISTRY_UPDATE", "GST_REGISTRY_FORK"):
            env.pop(key, None)
        if data.get("registrationSignal"):
            env["DDTOOL_AIRPLAY_WAIT_DNS"] = "1"
    return root / executable, env
