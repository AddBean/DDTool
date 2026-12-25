from __future__ import annotations

import base64
import binascii
import subprocess
from pathlib import Path

from PySide6.QtCore import QByteArray, QMimeData
from PySide6.QtGui import QGuiApplication, QImage

from ddtool.notices import Reporter
from ddtool.platform import IS_WINDOWS, subprocess_creation_flags
from ddtool.resources import find_executable


_PNG = b"\x89PNG\r\n\x1a\n"
_END = b"\x00\x00\x00\x00IEND\xaeB\x60\x82"


def _normalize_png(data: bytes) -> bytes:
    # Some ROMs mix diagnostic text into exec-out. Never rewrite line endings
    # inside a binary PNG unless the signature itself shows CRLF expansion.
    offset = data.find(b"\x89PNG")
    if offset < 0:
        return b""
    data = data[offset:]
    if data.startswith(_PNG.replace(b"\n", b"\r\n")):
        data = data.replace(b"\r\n", b"\n")
    if not data.startswith(_PNG):
        return b""
    end = data.find(_END)
    if end < 0:
        return b""
    return data[:end + len(_END)]


def capture_phone_png(serial: str | None = None) -> bytes:
    adb = find_executable("adb")
    if not adb:
        raise RuntimeError("没有找到 adb，请安装 Android Platform Tools。")
    if serial is None:
        serial = _single_device(adb)
    if not serial:
        raise RuntimeError("请先选择截屏设备。")
    # shell -T separates stdout/stderr without a pseudo-terminal. Pin both
    # direct attempts to the same device even if another phone connects.
    commands = [["exec-out", "screencap", "-p"], ["shell", "-T", "screencap", "-p"]]
    if IS_WINDOWS:
        # Some USB/ADB setups damage binary output. Encode on the phone without
        # writing a screenshot to storage or putting any user input in the shell.
        commands.append(["shell", "-T", "screencap -p | base64"])
    for command in commands:
        try:
            result = subprocess.run(
                [str(adb), "-s", serial, *command],
                capture_output=True, creationflags=subprocess_creation_flags(), timeout=20,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("截屏超时，请确认手机已连接并授权。") from exc
        except OSError as exc:
            raise RuntimeError(f"截屏失败：{exc}") from exc
        data = result.stdout
        encoded = command[-1].endswith("| base64")
        if encoded:
            try:
                data = base64.b64decode(b"".join(data.split()), validate=True)
            except binascii.Error:
                data = b""
        png = _normalize_png(data)
        if not result.returncode and png and not QImage.fromData(png, "PNG").isNull():
            return png
        # Only inspect short text, never put screenshot bytes in the activity log.
        prefix = b"" if encoded else result.stdout[:512].split(b"\x89PNG", 1)[0]
        diagnostic = (result.stderr[:512] + prefix).lower()
        if b"unauthorized" in diagnostic:
            raise RuntimeError("手机未授权，请在手机上允许 USB 调试。")
        if b"device offline" in diagnostic or (b"device" in diagnostic and b"not found" in diagnostic):
            raise RuntimeError("ADB 设备已离线或断开，请重新连接。")
        if b"permission denied" in diagnostic or b"permission denial" in diagnostic:
            raise RuntimeError("手机拒绝截屏，请检查设备的截屏权限或管理策略。")
    if result.returncode:
        detail = result.stderr.decode(errors="replace").strip()[:180]
        raise RuntimeError(f"ADB 截屏失败（退出码 {result.returncode}）{detail}")
    if not result.stdout:
        raise RuntimeError("手机未返回截屏画面，请点亮并解锁屏幕后重试。")
    if encoded or b"\x89PNG" in result.stdout:
        raise RuntimeError("截屏图片不完整或损坏，请检查 USB 或无线调试连接。")
    raise RuntimeError("手机未返回 PNG 图片，请检查当前页面是否允许截屏。")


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


def _single_device(adb: Path) -> str:
    try:
        result = subprocess.run(
            [str(adb), "devices"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess_creation_flags(),
            timeout=8,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("没有找到 adb。") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("ADB 检测设备超时，请重新插拔手机后再试。") from exc
    except OSError as exc:
        raise RuntimeError(f"ADB 检测设备失败：{exc}") from exc
    if result.returncode != 0:
        error = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(error or "ADB 检测设备失败。")
    output = result.stdout.decode("utf-8", errors="replace")
    rows = [line.split() for line in output.splitlines() if len(line.split()) >= 2]
    ready = [row[0] for row in rows if row[1] == "device"]
    if len(ready) > 1:
        raise RuntimeError("检测到多台设备，请在移动开发中选择目标设备后截图。")
    if ready:
        return ready[0]
    if any(row[1] == "unauthorized" for row in rows):
        raise RuntimeError("手机已连接但未授权，请在手机上允许 USB 调试授权后再试。")
    if any(row[1] == "offline" for row in rows):
        raise RuntimeError("手机已离线，请重新连接。")
    raise RuntimeError("没有检测到手机，请连接手机并打开 USB 调试后再试。")
