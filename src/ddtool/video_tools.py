"""FFmpeg presets shared by Explorer, Finder and Android storage."""

from ddtool.resources import find_executable

EXTENSIONS = {
    ".mp4",
    ".mov",
    ".m4v",
    ".mkv",
    ".avi",
    ".webm",
    ".flv",
    ".3gp",
    ".mpeg",
    ".mpg",
    ".ts",
    ".wmv",
}
VIDEOS = {
    "vinfo": "视频信息",
    "mp4": "转 MP4",
    "smaller": "压缩视频",
    "720p": "缩至 720p",
    "silent": "移除声音",
    "audio": "提取 MP3",
    "frame": "导出首帧",
    "gif": "前 5 秒转 GIF",
    "clip": "截取前 30 秒",
    "double": "两倍速",
    "slow": "半速慢放",
    "vrotate": "视频右转 90°",
    "vflip": "视频水平翻转",
    "vgray": "黑白视频",
    "vsquare": "居中裁方视频",
    "vclean": "清除视频元数据",
    "webm": "转 WebM",
    "volume": "音量标准化",
}
FILTERS = {
    "720p": "scale=min(1280\\,iw):min(720\\,ih):force_original_aspect_ratio=decrease:force_divisible_by=2",
    "double": "setpts=0.5*PTS",
    "slow": "setpts=2*PTS",
    "vrotate": "transpose=clock",
    "vflip": "hflip",
    "vgray": "hue=s=0",
    "vsquare": "crop=min(iw\\,ih):min(iw\\,ih)",
}


def render(path, key, output, command):
    exe = find_executable("ffprobe" if key == "vinfo" else "ffmpeg")
    if not exe:
        raise RuntimeError("请先安装 FFmpeg（含 ffprobe）并加入 PATH，重启豆荚工具")
    args = [str(exe), "-v", "error", "-protocol_whitelist", "file"]
    if key == "vinfo":
        return command(
            args
            + [
                "-show_entries",
                "format=duration,size,bit_rate,format_name:stream=codec_name,width,height,avg_frame_rate,channels,sample_rate",
                str(path),
            ]
        )
    args += ["-nostdin", "-n", "-i", str(path)]
    if key == "audio":
        args += ["-map", "0:a:0", "-c:a", "libmp3lame", "-q:a", "2"]
    else:
        args += ["-map", "0:V:0"]
        if key == "frame":
            args += ["-frames:v", "1", "-update", "1"]
        elif key == "gif":
            args += ["-t", "5", "-vf", "fps=12,scale=480:-2:flags=lanczos"]
        else:
            if key != "silent":
                args += [
                    "-map",
                    "0:a:0?",
                    "-c:a",
                    "libopus" if key == "webm" else "aac",
                ]
            if key == "clip":
                args += ["-t", "30"]
            if key in {"double", "slow", "volume"}:
                args += [
                    "-af",
                    {
                        "double": "atempo=2",
                        "slow": "atempo=0.5",
                        "volume": "dynaudnorm=f=100:g=5",
                    }[key],
                ]
            if key == "vclean":
                args += [
                    "-map_metadata",
                    "-1",
                    "-map_metadata:s",
                    "-1",
                    "-map_chapters",
                    "-1",
                ]
            filters = [FILTERS[key]] if key in FILTERS else []
            filters.append("pad=ceil(iw/2)*2:ceil(ih/2)*2")
            args += ["-vf", ",".join(filters), "-pix_fmt", "yuv420p"]
            if key == "webm":
                args += ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0"]
            else:
                args += [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "30" if key == "smaller" else "21",
                    "-movflags",
                    "+faststart",
                ]
    command(args + [str(output)], timeout=3600)
