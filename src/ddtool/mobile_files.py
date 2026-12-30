"""File type detection and bounded previews for Android downloads."""

from pathlib import Path
import json
import re
import zipfile
import xml.etree.ElementTree as ET

GROUPS = {
    "图片": "jpg jpeg png webp bmp gif tif tiff heic heif avif svg ico",
    "视频": "mp4 mov m4v mkv avi webm flv 3gp mpeg mpg ts wmv",
    "音频": "mp3 wav m4a aac flac ogg opus amr wma aiff mid mka",
    "文档": "pdf doc docx xls xlsx ppt pptx odt ods odp rtf epub",
    "压缩包": "zip jar tar gz tgz 7z rar bz2 xz",
    "安装包": "apk apks xapk aab",
    "文本": "txt log csv tsv xml html htm md json jsonl yaml yml ini cfg conf properties srt vtt sql py js css java kt sh toml lua c cpp h",
}
KINDS = {
    "." + ext: kind for kind, extensions in GROUPS.items() for ext in extensions.split()
}
EXTERNAL = {ext for ext, kind in KINDS.items() if kind in {"视频", "音频", "文档"}} | {
    ".heic",
    ".avif",
    ".heif",
}
ARCHIVES = {".zip", ".apk", ".jar", ".aab", ".apks", ".xapk"}
LIMIT = 512 * 1024


def category(name):
    return KINDS.get(Path(name).suffix.lower(), "其他")


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data:
        return None
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            pass
    return data.decode("utf-8", errors="replace")


def hex_view(data):
    return "\n".join(
        f"{i:08X}  {data[i:i+16].hex(' '):47}  "
        + "".join(chr(b) if 32 <= b < 127 else "." for b in data[i : i + 16])
        for i in range(0, min(len(data), 8192), 16)
    )


def archive(path):
    with zipfile.ZipFile(path) as z:
        items = z.infolist()
        lines = [f"{len(items)} 项 · 解压后共 {sum(i.file_size for i in items):,} 字节"]
        lines.extend(f"{i.file_size:>12,}  {i.filename[:400]}" for i in items[:1500])
        if len(items) > 1500:
            lines.append("…仅显示前 1500 项")
        return "\n".join(lines)


def office(path):
    with zipfile.ZipFile(path) as z:
        parts = [
            n
            for n in z.namelist()
            if re.fullmatch(
                r"word/document.xml|ppt/slides/slide\d+\.xml|xl/sharedStrings.xml|xl/worksheets/sheet\d+\.xml|content.xml",
                n,
            )
        ]
        lines = []
        strings = []
        budget = 6 * 1024 * 1024
        for part in sorted(
            parts,
            key=lambda n: int(re.search(r"\d+", n)[0]) if re.search(r"\d+", n) else 0,
        ):
            budget -= z.getinfo(part).file_size
            if budget < 0:
                lines.append("文档较大，请使用电脑应用打开")
                break
            data = z.read(part)
            if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
                raise ValueError("文档包含不支持的 XML 声明")
            root = ET.fromstring(data)
            if part == "xl/sharedStrings.xml":
                strings = ["".join(si.itertext()) for si in root.findall("{*}si")]
                continue
            lines.append(part)
            if part.startswith("xl/worksheets/"):
                remaining = LIMIT - sum(map(len, lines))
                for row in root.iterfind(".//{*}row"):
                    values = []
                    for cell in row.findall("{*}c"):
                        value = cell.findtext("{*}v", "")
                        if (
                            cell.get("t") == "s"
                            and value.isdecimal()
                            and int(value) < len(strings)
                        ):
                            value = strings[int(value)]
                        elif cell.get("t") == "inlineStr":
                            value = "".join(cell.itertext())
                        remaining -= len(value) + 1
                        if remaining < 0:
                            return "\n".join(lines)[:LIMIT] + "\n…内容已截断"
                        values.append(value)
                    lines.append("\t".join(values))
                continue
            for node in root.iter():
                if node.tag.split("}")[-1] in {"p", "si", "row", "h"}:
                    lines.append(" ".join(node.itertext()))
        return "\n".join(lines)[:LIMIT] or "无可预览文本"


def preview(path, mode="preview"):
    ext = path.suffix.lower()
    if mode == "preview" and ext in ARCHIVES:
        return archive(path)
    if mode == "preview" and ext in {".docx", ".pptx", ".xlsx", ".odt", ".ods", ".odp"}:
        return office(path)
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    text = decode(data[:LIMIT])
    if mode == "hex" or (text is None and mode != "text"):
        return f"{path.stat().st_size:,} 字节 · 十六进制（最多 8 KiB）\n" + hex_view(
            data
        )
    if text is None:
        text = data[:LIMIT].decode(errors="replace").replace("\0", "·")
    if ext == ".json" and mode == "preview" and len(data) <= LIMIT:
        try:
            return json.dumps(json.loads(text), indent=2, ensure_ascii=False)[:LIMIT]
        except (ValueError, RecursionError):
            pass
    return text + ("\n…仅展示前 512 KiB" if len(data) > LIMIT else "")
