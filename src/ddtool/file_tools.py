"""Single-selection Finder and Explorer tools."""

from __future__ import annotations

import shutil
import tempfile
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

from ddtool import file_info
from ddtool.video_tools import EXTENSIONS, VIDEOS, render
from ddtool.platform import subprocess_creation_flags
from ddtool.phone_forward import _find_adb

GRADLE = {
    "installDebug": "编译并安装 Debug",
    "assembleDebug": "构建 Debug APK",
    "testDebugUnitTest": "运行 Debug 单元测试",
    "lintDebug": "检查 Android Lint",
    "signingReport": "生成签名报告",
}
IMAGES = {
    "left": "逆时针旋转",
    "upside": "旋转 180°",
    "vertical": "垂直翻转",
    "invert": "反色",
    "blur": "高斯模糊",
    "sharp": "锐化",
    "contrast": "自动对比度",
    "bright": "提亮",
    "circle": "圆形头像",
    "avatar": "512 像素头像",
    "pdf": "图片转 PDF",
    "thumb": "生成缩略图",
    "compress": "压缩图片",
    "png": "转 PNG",
    "jpeg": "转 JPEG",
    "webp": "转 WebP",
    "resize": "缩至最长边 1920",
    "clean": "移除图片元数据",
    "rotate": "顺时针旋转 90°",
    "flip": "水平翻转",
    "gray": "转灰度",
    "square": "居中裁方图",
    "dimensions": "查看图片信息",
}
LABELS = {
    **GRADLE,
    **IMAGES,
    **VIDEOS,
    "apk": "安装 APK",
    "sha256": "生成 SHA-256 校验文件",
    "zip": "压缩为 ZIP",
    "verify": "检查 ZIP 完整性",
    "pretty": "格式化 JSON",
    "minify": "压缩 JSON",
    "lines": "统计文本行数和字符数",
    "manifest": "导出目录清单",
}
WRAPPER = "gradlew.bat" if os.name == "nt" else "gradlew"


def available(path: Path) -> list[str]:
    if path.is_dir():
        return (list(GRADLE) if (path / WRAPPER).is_file() else []) + [
            "manifest",
            "zip",
        ]
    if not path.is_file():
        return []
    return file_keys(path)


IMAGE_FIRST = ("compress", "resize", "png", "jpeg", "webp", "pdf", "thumb", "clean", "dimensions")
FILE_GROUPS = {
    "image": ((".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tiff", ".tif", ".gif"),
              tuple(dict.fromkeys((*IMAGE_FIRST, *IMAGES)))),
    "video": (tuple(sorted(EXTENSIONS)), tuple(VIDEOS)),
    "apk": ((".apk",), ("apk", "verify")),
    "archive": ((".zip", ".jar", ".aab"), ("verify",)),
    "json": ((".json",), ("pretty", "minify", "lines")),
    "text": ((".txt", ".md", ".log", ".csv", ".xml", ".py", ".kt", ".java"), ("lines",)),
}
COMMON_FILES = ("sha256", "zip")


def file_keys(path):
    ext = path.suffix.lower()
    keys = next((keys for extensions, keys in FILE_GROUPS.values() if ext in extensions), ())
    return [*keys, *COMMON_FILES]


def command(args, cwd=None, timeout=180):
    result = subprocess.run(
        args,
        cwd=cwd,
        timeout=timeout,
        capture_output=True,
        creationflags=subprocess_creation_flags(),
    )
    output = (result.stdout + b"\n" + result.stderr).decode(errors="replace").strip()
    if result.returncode:
        raise RuntimeError(output[-2000:] or f"退出码 {result.returncode}")
    return output


def device(serial=""):
    adb = _find_adb()
    if not adb:
        for root in (
            os.getenv("ANDROID_HOME"),
            os.getenv("ANDROID_SDK_ROOT"),
            Path.home() / "Library/Android/sdk",
            Path.home() / "AppData/Local/Android/Sdk",
        ):
            if root:
                candidate = (
                    Path(root)
                    / "platform-tools"
                    / ("adb.exe" if os.name == "nt" else "adb")
                )
                if candidate.is_file():
                    adb = candidate
                    break
    if not adb:
        raise RuntimeError("未找到 ADB，请安装 Android SDK Platform-Tools")
    rows = [
        line.split() for line in command([str(adb), "devices"], timeout=12).splitlines()
    ]
    online = [row[0] for row in rows if len(row) == 2 and row[1] == "device"]
    if serial and serial not in online:
        raise RuntimeError("所选设备已离线或未授权")
    if not serial and len(online) != 1:
        raise RuntimeError(
            "请只连接一台在线设备" if online else "请连接手机并允许 USB 调试"
        )
    return [str(adb), "-s", serial or online[0]]


def install_apk(path, serial=""):
    args = device(serial) + ["install", "-r", "-t"]
    try:
        result = command(args + [str(path)])
    except RuntimeError as exc:
        message = str(exc).lower()
        if "stream" not in message or "install_failed" in message:
            raise
        result = command(args + ["--no-streaming", str(path)])
    if "Success" not in result.splitlines():
        raise RuntimeError(result or "安装失败")
    return f"已安装 {path.name} 到 {args[2]}"


def image_tool(path, key, details=None):
    from PIL import Image, ImageOps, ImageFilter, ImageEnhance, ImageDraw

    with Image.open(path) as source:
        if key == "dimensions":
            size = path.stat().st_size
            if details is not None:
                file_info.image_fields(source, details)
            return f"{source.format} · {source.width} × {source.height} · {source.mode} · {file_info.size_text(size)}"
        if getattr(source, "is_animated", False):
            raise ValueError("不支持动图转换，避免丢帧")
        image = ImageOps.exif_transpose(source).convert("RGBA")
    if key == "thumb":
        image.thumbnail((320, 320), Image.Resampling.LANCZOS)
    elif key in {"circle", "avatar"}:
        side = 512 if key == "avatar" else min(image.size)
        image = ImageOps.fit(image, (side, side), Image.Resampling.LANCZOS)
        if key == "circle":
            mask = Image.new("L", image.size)
            ImageDraw.Draw(mask).ellipse((0, 0, side - 1, side - 1), fill=255)
            image = Image.composite(image, Image.new("RGBA", image.size), mask)
    elif key in {"contrast", "invert"}:
        old_alpha = image.getchannel("A")
        image = (ImageOps.autocontrast if key == "contrast" else ImageOps.invert)(
            image.convert("RGB")
        )
        image.putalpha(old_alpha)
    elif key in {"blur", "sharp"}:
        image = image.filter(
            ImageFilter.GaussianBlur(5) if key == "blur" else ImageFilter.SHARPEN
        )
    elif key == "bright":
        image = ImageEnhance.Brightness(image).enhance(1.2)
    elif key == "left":
        image = image.transpose(Image.Transpose.ROTATE_90)
    elif key == "upside":
        image = image.transpose(Image.Transpose.ROTATE_180)
    elif key == "vertical":
        image = ImageOps.flip(image)
    elif key == "resize":
        image.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
    elif key == "rotate":
        image = image.transpose(Image.Transpose.ROTATE_270)
    elif key == "flip":
        image = ImageOps.mirror(image)
    elif key == "gray":
        image = image.convert("LA").convert("RGBA")
    elif key == "square":
        image = ImageOps.fit(image, (min(image.size),) * 2)
    image.info.clear()
    fmt = {"pdf": "PDF", "compress": "WEBP", "webp": "WEBP", "jpeg": "JPEG"}.get(
        key, "PNG"
    )
    if fmt in {"JPEG", "PDF"}:
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.getchannel("A"))
        image = background
    return save(
        path,
        key,
        fmt.lower(),
        lambda f: image.save(
            f, fmt, quality=78 if key == "compress" else 92, optimize=True
        ),
    )


def save(path, key, suffix, write):
    stem = path.name if path.is_dir() or key in {"zip", "sha256"} else path.stem
    for index in range(10000):
        out = path.with_name(
            f"{stem}-{key}{'-' + str(index) if index else ''}.{suffix}"
        )
        try:
            stream = out.open("xb")
        except FileExistsError:
            continue
        try:
            with stream:
                write(stream)
            if key == "compress" and out.stat().st_size >= path.stat().st_size:
                out.unlink()
                return "原图已经更小，未创建副本"
        except Exception:
            out.unlink(missing_ok=True)
            raise
        return f"已保存：{out}"
    raise FileExistsError("同名副本过多")


def run(path: Path, key: str, serial="", *, details=None) -> str:
    if key not in available(path):
        raise ValueError("所选项目不可用，请重新右键选择")
    if key == "vinfo" and details is not None:
        return file_info.video_fields(path, command, details)
    if key in VIDEOS:
        suffix = {"webm": "webm", "audio": "mp3", "frame": "png", "gif": "gif"}.get(
            key, "mp4"
        )
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            output = Path(tmp) / ("result." + suffix)
            info = render(path, key, output, command)
            if key == "vinfo":
                return info
            if key == "smaller" and output.stat().st_size >= path.stat().st_size:
                return "原视频已经更小，未创建副本"
            with output.open("rb") as stream:
                return save(path, key, suffix, lambda f: shutil.copyfileobj(stream, f))
    if key in IMAGES:
        return image_tool(path, key, details)
    if key == "apk":
        return install_apk(path, serial)
    if key in GRADLE:
        # Windows resolves the executable before applying cwd. Let cmd resolve
        # the fixed wrapper name inside the project, keeping its path out of /c.
        if os.name == "nt":
            cmd = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
            args = [str(cmd), "/d", "/c", r".\gradlew.bat"]
        else:
            args = ["/bin/sh", "./gradlew"]
        output = command(args + [key, "--console=plain"], cwd=path, timeout=1800)
        return output[-3000:] if key == "signingReport" else LABELS[key] + "完成"
    if key == "verify":
        with zipfile.ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError("损坏条目：" + bad)
            if details is not None:
                entries = archive.infolist()
                details["压缩包"] = {"CRC 校验": "通过", "文件数": sum(not e.is_dir() for e in entries),
                                   "目录数": sum(e.is_dir() for e in entries),
                                   "解压后大小": file_info.size_text(sum(e.file_size for e in entries)),
                                   "注释": file_info.display(archive.comment) if archive.comment else "无"}
            return f"CRC 检查通过，共 {len(archive.infolist())} 项"
    if key == "sha256":
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if details is not None:
            details["校验"] = {"SHA-256": digest}
        return save(
            path, key, "sha256", lambda f: f.write(f"{digest}  {path.name}\n".encode())
        )
    if key == "lines":
        with path.open(encoding="utf-8-sig") as f:
            lines = chars = blank = longest = 0
            for line in f:
                lines += 1
                chars += len(line)
                blank += not line.strip()
                longest = max(longest, len(line.rstrip("\n")))
            endings = f.newlines
        if details is not None:
            details["文本统计"] = {"行数": lines, "字符数（含换行）": chars, "空行": blank,
                                   "最长行字符数": longest, "编码": "UTF-8",
                                   "换行符": repr(endings) if endings else "无"}
        return f"{lines} 行 · {chars} 字符"
    if key in {"pretty", "minify"}:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        result = json.dumps(
            data,
            ensure_ascii=False,
            indent=2 if key == "pretty" else None,
            separators=(",", ":") if key == "minify" else None,
        )
        return save(path, key, "json", lambda f: f.write(result.encode()))
    if path.is_symlink() or path == path.parent:
        raise ValueError("请选择普通文件或非根目录")

    def entries():
        yield path
        if path.is_dir():

            def fail(error):
                raise error

            for root, dirs, files in os.walk(path, onerror=fail):
                dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
                for name in dirs + files:
                    item = Path(root) / name
                    if not item.is_symlink() and (item.is_file() or item.is_dir()):
                        yield item

    if key == "manifest":
        listing = "\n".join(str(item.relative_to(path)) for item in entries())
        return save(path, key, "txt", lambda f: f.write(listing.encode()))

    def pack(f):
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as archive:
            for item in entries():
                archive.write(item, item.relative_to(path.parent))

    return save(path, key, "zip", pack)
