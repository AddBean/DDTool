"""Load the version-pinned private UxPlay runtime on Apple Silicon."""
import json
import os
from pathlib import Path
import sys

from ddtool.mirror_components import install
from ddtool.resources import app_base_dir, find_executable, mirror_cache
from ddtool.updates import Release, current_version, version_tuple

ASSET = "DDTool-macOS-arm64.airplay.zip"


def manifest():
    path = app_base_dir() / "airplay" / "runtime.json"
    if sys.platform == "darwin" and path.is_file():
        return json.loads(path.read_text(encoding="utf8"))
    return None


def describe():
    data = manifest()
    if not data:
        return "需安装支持 -vrtp 的 UxPlay 和 GStreamer。"
    if data["embedded"]:
        return "组件已内置，首次使用时自动解压。"
    if (mirror_cache() / data["directory"] / "bin/uxplay").is_file():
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
    if data["embedded"]:
        source = app_base_dir() / "airplay" / ASSET
    else:
        version = current_version()
        version_tuple(version)
        source = Release("v" + version, ASSET, data["size"], data["sha256"]).url
    install(root, (source, data["sha256"]), stop, report,
            executable_paths=("bin/uxplay", "libexec/gstreamer-1.0/gst-plugin-scanner"),
            expected_size=data["size"])
    plugins = str(root / "lib/gstreamer-1.0")
    env = os.environ.copy()
    env.update(GST_PLUGIN_PATH_1_0="", GST_PLUGIN_SYSTEM_PATH_1_0=plugins,
               GST_REGISTRY_1_0=str(root / "registry.bin"),
               GST_PLUGIN_SCANNER_1_0=str(root / "libexec/gstreamer-1.0/gst-plugin-scanner"))
    return root / "bin/uxplay", env
