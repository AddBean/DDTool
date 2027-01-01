"""Local metadata for the desktop result inspector."""
from datetime import datetime
from fractions import Fraction
from io import BytesIO
import base64
import subprocess
import json
import math
import mimetypes

from PIL import ExifTags, TiffTags

from ddtool.platform import subprocess_creation_flags
from ddtool.resources import find_executable


def size_text(size):
    for unit, scale in (("GiB", 1 << 30), ("MiB", 1 << 20), ("KiB", 1024)):
        if size >= scale:
            return f"{size / scale:.2f} {unit}  ({size:,} 字节)"
    return f"{size:,} 字节"


def file_fields(path):
    stat = path.stat()
    fields = {"名称": path.name, "位置": str(path.parent), "文件大小": size_text(stat.st_size),
              "类型": mimetypes.guess_type(path.name)[0] or path.suffix}
    for label, key in (("创建时间", "st_birthtime"), ("修改时间", "st_mtime"), ("访问时间", "st_atime")):
        if hasattr(stat, key):
            fields[label] = datetime.fromtimestamp(getattr(stat, key)).astimezone().isoformat(" ", "seconds")
    return fields


def display(value):
    if isinstance(value, bytes):
        try:
            text = value.rstrip(b"\0").decode()
            if text.isprintable():
                return text
        except UnicodeError:
            pass
        return f"二进制 · {len(value):,} 字节"
    if isinstance(value, (tuple, list)):
        return ", ".join(map(display, value))
    if hasattr(value, "denominator") and not isinstance(value, int):
        return f"{value.numerator}/{value.denominator}"
    return str(value)


PHOTO = {"Make": "相机品牌", "Model": "相机型号", "LensModel": "镜头型号", "Software": "处理软件",
         "DateTimeOriginal": "拍摄时间", "DateTime": "修改时间", "ExposureTime": "曝光时间 (s)",
         "FNumber": "光圈", "ISOSpeedRatings": "感光度 ISO", "FocalLength": "焦距 (mm)",
         "Orientation": "方向", "Artist": "作者", "Copyright": "版权", "Flash": "闪光灯",
         "GPSLatitude": "纬度", "GPSLongitude": "经度", "GPSAltitude": "海拔"}


def image_fields(image, groups):
    w, h = image.size
    divisor = math.gcd(w, h)
    overview = {"图片尺寸": f"{w} × {h} px", "宽高比": f"{w//divisor} : {h//divisor}",
                "总像素": f"{w*h:,}  ({w*h/1e6:.2f} MP)", "图片格式": image.format,
                "颜色模式": image.mode, "通道": " / ".join(image.getbands()),
                "透明通道或透明色": "有" if getattr(image, "has_transparency_data", "A" in image.mode or "transparency" in image.info) else "无",
                "帧数": getattr(image, "n_frames", 1)}
    groups["图像"] = overview
    if image.format == "PNG":
        with open(image.filename, "rb") as stream:
            header = stream.read(29)
        if len(header) == 29:
            overview["位深"] = f"{header[24]} bit / 样本"
            overview["隔行扫描"] = "Adam7" if header[28] else "无"
            overview["压缩方式"] = "Deflate"
    elif image.format == "JPEG":
        from PIL import JpegImagePlugin, IptcImagePlugin
        overview["位深"] = f"{image.bits} bit / 通道"
        overview["压缩方式"] = "渐进式 JPEG" if image.info.get("progressive") else "基线 JPEG"
        overview["色度采样"] = {0: "4:4:4", 1: "4:2:2", 2: "4:2:0"}.get(
            JpegImagePlugin.get_sampling(image), "未指定")
        try:
            iptc = IptcImagePlugin.getiptcinfo(image)
            if iptc:
                groups["IPTC"] = {str(k): display(v) for k, v in iptc.items()}
        except (ValueError, OSError, SyntaxError) as exc:
            overview["IPTC 读取提示"] = str(exc)
    elif image.format in ("GIF", "BMP", "WEBP") and image.tile:
        overview["解码器"] = image.tile[0][0]
    if getattr(image, "is_animated", False):
        overview["动画"] = "是"
        if "loop" in image.info:
            overview["循环设置"] = image.info["loop"] or "无限循环"
    if "dpi" in image.info:
        overview["像素密度"] = " × ".join(f"{v:.2f}" for v in image.info["dpi"]) + " DPI"
    if "duration" in image.info:
        overview["首帧时长"] = f'{image.info["duration"]} ms'
    try:
        exif = image.getexif()
        for group, offset in (("EXIF", None), ("拍摄参数", 34665), ("GPS", 34853),
                              ("互操作性", 40965), ("缩略图", -1)):
            if offset is not None and offset not in exif and offset not in (40965, -1):
                continue
            data = exif if offset is None else exif.get_ifd(offset)
            tags = ExifTags.GPSTAGS if offset == 34853 else ExifTags.TAGS
            if offset == 34853 and all(k in data for k in (1, 2, 3, 4)):
                try:
                    def degrees(parts, ref):
                        d, m, sec = map(float, parts)
                        return (d + m/60 + sec/3600) * (-1 if ref in ("S", "W") else 1)
                    groups["GPS"] = {"经纬度（纬度在前）": f"{degrees(data[2], data[1]):.7f}, {degrees(data[4], data[3]):.7f}"}
                except (ValueError, TypeError, ZeroDivisionError):
                    pass
            for code, value in data.items():
                name = tags.get(code, f"0x{code:04X}")
                label = f"{PHOTO[name]} · {name}" if name in PHOTO else name
                groups.setdefault(group, {})[label] = display(value)
        if hasattr(image, "tag_v2"):
            groups["TIFF"] = {TiffTags.lookup(k).name + f" ({k})": display(v)
                              for k, v in image.tag_v2.items()}
    except Exception as exc:
        overview["EXIF 读取提示"] = str(exc)
    profile = image.info.get("icc_profile")
    if profile:
        try:
            from PIL import ImageCms
            icc = ImageCms.ImageCmsProfile(BytesIO(profile)).profile
            groups["ICC 色彩配置"] = {k: getattr(icc, k) for k in (
                "profile_description", "copyright", "manufacturer", "model", "version",
                "xcolor_space", "connection_space", "rendering_intent", "creation_date")}
        except Exception as exc:
            overview["ICC 读取提示"] = str(exc)
    info = {**image.info, **getattr(image, "text", {})}
    if info:
        groups["附加信息"] = {k: display(v) for k, v in info.items()}


VIDEO = {"codec_name": "编码", "codec_long_name": "编码全称", "codec_type": "轨道类型",
         "width": "宽度", "height": "高度", "avg_frame_rate": "平均帧率", "r_frame_rate": "标称帧率",
         "sample_rate": "采样率 (Hz)", "channels": "声道数", "channel_layout": "声道布局",
         "duration": "时长 (秒)", "bit_rate": "码率 (bit/s)", "format_name": "封装格式",
         "pix_fmt": "像素格式", "nb_frames": "帧数", "color_space": "色彩空间",
         "display_aspect_ratio": "显示比例", "profile": "编码规格", "time_base": "时间基准",
         "color_transfer": "传递特性", "color_primaries": "色彩原色"}


def flatten(data, prefix=""):
    for key, value in (data.items() if isinstance(data, dict) else enumerate(data)):
        name = prefix + str(key)
        if isinstance(value, (dict, list)):
            yield from flatten(value, name + ".")
        else:
            yield VIDEO.get(name, name), value


def video_fields(path, command, groups):
    exe = find_executable("ffprobe")
    if not exe:
        raise RuntimeError("请安装 FFmpeg（含 ffprobe）后重试")
    raw = command([str(exe), "-v", "error", "-protocol_whitelist", "file", "-of", "json",
                   "-show_format", "-show_streams", "-show_chapters", "-show_programs", str(path)])
    data = json.loads(raw)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    summary = {"容器": fmt.get("format_long_name", path.suffix), "轨道数": len(streams)}
    groups["媒体概览"] = summary
    if fmt.get("duration"):
        ms = round(float(fmt["duration"]) * 1000)
        summary["播放时长"] = f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000:03}"
    if fmt.get("bit_rate"):
        summary["总码率"] = f'{int(fmt["bit_rate"])/1e6:.3f} Mbps'
    for i, stream in enumerate(streams):
        kind = stream.get("codec_type")
        label = {"video": "视频", "audio": "音频", "subtitle": "字幕", "attachment": "附件"}.get(kind, "数据")
        group = f'{label}轨 #{stream.get("index", i)}'
        if kind == "video" and not stream.get("disposition", {}).get("attached_pic"):
            summary[group] = f'{stream.get("width")} × {stream.get("height")} · {stream.get("codec_name", "")}'
            try:
                summary[group] += f' · {float(Fraction(stream["avg_frame_rate"])):.3f} fps'
            except (KeyError, ValueError, ZeroDivisionError):
                pass
        elif kind == "audio":
            summary[group] = " · ".join(str(v) for v in (stream.get("codec_name"), stream.get("channel_layout"),
                                        stream.get("sample_rate") and str(stream["sample_rate"]) + " Hz") if v)
        groups[group] = dict(flatten(stream))
    groups["封装信息"] = dict(flatten(fmt))
    for key, title in (("chapters", "章节"), ("programs", "节目")):
        if data.get(key):
            groups[title] = dict(flatten(data[key]))
    main = next((value for key, value in summary.items() if key.startswith("视频轨")), "")
    return " · ".join(filter(None, (main, summary.get("播放时长"), summary.get("总码率"))))


def video_preview(path):
    exe = find_executable("ffmpeg")
    if not exe:
        return None
    try:
        result = subprocess.run(
            [str(exe), "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-i", str(path),
             "-map", "0:V:0", "-frames:v", "1", "-vf", "scale=180:180:force_original_aspect_ratio=decrease",
             "-f", "image2pipe", "-c:v", "png", "pipe:1"],
            capture_output=True, timeout=3, creationflags=subprocess_creation_flags())
        if not result.returncode and result.stdout:
            return "data:image/png;base64," + base64.b64encode(result.stdout).decode("ascii")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None
