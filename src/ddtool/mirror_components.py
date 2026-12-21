"""Install version-pinned native components outside the app bundle."""
import hashlib
import importlib
import json
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import urllib.request
import zipfile

from ddtool.https_client import download_context
from ddtool.resources import find_executable, mirror_cache

PLATFORM_TOOLS = (
    "https://dl.google.com/android/repository/platform-tools_r36.0.2-darwin.zip",
    "106a5d31fad8c1c0c5a180d06f5779767d129d7d5edbe629005c11a85eec5b4b",
)


def install(target, package, stop, report, *, executable_paths=(), expected_size=None):
    if target.is_dir():
        return
    url, digest = package
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        file = Path(directory) / "download.zip"
        checksum = hashlib.sha256()
        local = isinstance(url, Path)
        source = url.open("rb") if local else urllib.request.urlopen(url, timeout=20, context=download_context())
        with source as response, file.open("wb") as out:
            while data := response.read(262144):
                if stop.is_set():
                    raise InterruptedError
                checksum.update(data)
                out.write(data)
                if expected_size is not None and out.tell() > expected_size:
                    raise ValueError("组件大小超过预期")
                if not local:
                    report(f"正在下载 {target.name} · {out.tell()/1048576:.1f} MB")
        if checksum.hexdigest() != digest:
            raise ValueError("下载校验失败，请重试")
        stage = Path(directory) / "files"
        with zipfile.ZipFile(file) as archive:
            archive.extractall(stage)
        if package == PLATFORM_TOOLS:
            stage /= "platform-tools"
            (stage / "adb").chmod(0o755)
        for name in executable_paths:
            (stage / name).chmod(0o755)
        if stop.is_set():
            raise InterruptedError
        stage.rename(target)


def ensure_adb(stop, report):
    adb = find_executable("adb")
    if not adb and sys.platform == "darwin":
        install(mirror_cache() / "platform-tools", PLATFORM_TOOLS, stop, report)
        adb = find_executable("adb")
    if not adb:
        raise RuntimeError("未找到 ADB，请安装 Android Platform Tools")
    return adb


def decoder_package():
    if sys.platform not in ("win32", "darwin"):
        raise RuntimeError("内嵌解码仅支持 Windows 与 macOS")
    tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    arch = platform.machine()
    suffix = "win_amd64" if sys.platform == "win32" else (
        "macosx_14_0_arm64" if arch == "arm64" else "macosx_11_0_x86_64")
    key = f"{tag}-{suffix}"
    packages = json.loads(Path(__file__).with_name("av_wheels.json").read_text())
    if key not in packages or (suffix.endswith("arm64") and int(platform.mac_ver()[0].split('.')[0]) < 14):
        raise RuntimeError("当前系统不支持内嵌解码，请使用备用窗口")
    target = mirror_cache() / ("av-16.1.0-" + key)
    return target, packages[key]


def decoder(stop, report):
    target, package = decoder_package()
    install(target, package, stop, report)
    if str(target) not in sys.path:
        sys.path.insert(0, str(target))
        try:
            return importlib.import_module("av")
        finally:
            sys.path.remove(str(target))
    return importlib.import_module("av")


def uninstall():
    if "av" in sys.modules:
        raise RuntimeError("解码器已加载，请重启豆荚工具后再移除")
    if mirror_cache().exists():
        shutil.rmtree(mirror_cache())
