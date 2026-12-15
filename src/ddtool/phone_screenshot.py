from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import QByteArray, QMimeData
from PySide6.QtGui import QGuiApplication, QImage

from ddtool.notices import Reporter
from ddtool.platform import subprocess_creation_flags
from ddtool.resources import find_executable


def capture_phone_png() -> bytes:
    adb = find_executable("adb")
    if not adb:
        raise RuntimeError("没有找到 adb，请安装 Android Platform Tools。")
    device_error = _require_device(adb)
    if device_error:
        raise RuntimeError(device_error)
    try:
        result = subprocess.run(
            [str(adb), "exec-out", "screencap", "-p"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess_creation_flags(),
            timeout=20,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("没有找到 adb。") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("截屏超时，请确认手机已连接并授权。") from exc
    except OSError as exc:
        raise RuntimeError(f"截屏失败：\n{exc}") from exc
    if result.returncode != 0:
        error = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(error or "截屏失败。")
    data = _normalize_png(result.stdout)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("截屏数据无效，请重试。")
    return data


def copy_png_to_clipboard(png: bytes) -> None:
    """Copy screenshot to the system clipboard. Must run on the Qt GUI thread."""
    image = QImage.fromData(png, "PNG")
    if image.isNull():
        raise RuntimeError("无法解码截屏图片。")
    # Windows paste targets (Word / QQ / 微信等) prefer a DIB-compatible RGB32 bitmap.
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    clipboard = QGuiApplication.clipboard()
    if clipboard is None:
        raise RuntimeError("无法访问系统剪贴板。")
    mime = QMimeData()
    mime.setImageData(image)
    mime.setData("image/png", QByteArray(png))
    clipboard.setMimeData(mime)


def take_screenshot(reporter: Reporter | None = None) -> None:
    reporter = reporter or Reporter()
    try:
        png = capture_phone_png()
        copy_png_to_clipboard(png)
    except RuntimeError as exc:
        reporter.error(str(exc))
        return
    reporter.info("已截屏并复制到剪贴板，可直接粘贴。")


def _normalize_png(data: bytes) -> bytes:
    # adb on Windows may turn PNG's CRLF signature into CR CR LF
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data
    return data.replace(b"\r\n", b"\n")


def _require_device(adb: Path) -> str | None:
    try:
        result = subprocess.run(
            [str(adb), "devices"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess_creation_flags(),
            timeout=8,
            check=False,
        )
    except FileNotFoundError:
        return "没有找到 adb。"
    except subprocess.TimeoutExpired:
        return "ADB 检测设备超时，请重新插拔手机后再试。"
    except OSError as exc:
        return f"ADB 检测设备失败：\n{exc}"
    if result.returncode != 0:
        error = result.stderr.decode("utf-8", errors="replace").strip()
        return f"ADB 检测设备失败：\n{error}" if error else "ADB 检测设备失败。"
    output = result.stdout.decode("utf-8", errors="replace")
    devices = [
        line
        for line in output.splitlines()
        if line.strip() and not line.lower().startswith("list of devices")
    ]
    ready = [line for line in devices if line.split()[-1:] == ["device"]]
    if ready:
        return None
    if devices:
        return "手机已连接但未授权，请在手机上允许 USB 调试授权后再试。"
    return "没有检测到手机，请连接手机并打开 USB 调试后再试。"
