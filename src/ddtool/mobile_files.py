"""File type detection and bounded previews for Android downloads."""

from pathlib import Path
import json
import re
import zipfile
import xml.etree.ElementTree as ET

GROUPS = {
    "图片": "jpg jpeg jpe jfif png webp bmp gif tif tiff heic heif avif svg svgz ico cur icns psd tga pcx ppm pgm pbm pnm dds jp2 j2k jpx qoi apng dng cr2 nef arw rw2 orf",
    "视频": "mp4 mov m4v mkv avi webm flv 3gp 3g2 mpeg mpg ts wmv mts m2ts vob rm rmvb asf f4v ogv divx mxf m2v 3gpp",
    "音频": "mp3 wav m4a aac flac ogg opus amr wma aiff mid mka aif aifc midi ape alac ac3 dts oga caf m4b m4r wavpack wv dsf dff awb au ra",
    "文档": "pdf doc docx xls xlsx ppt pptx odt ods odp rtf epub mobi azw azw3 djvu fb2 cbz cbr pages numbers key wps et dps docm xlsm pptm ppsx dotx xltx potx odg eml vcf ics",
    "压缩包": "zip jar tar gz tgz 7z rar bz2 xz txz tbz tbz2 zst tzst lzma bzip2 gzip aar war whl kmz",
    "安装包": "apk apks xapk aab apkm ipa",
    "文本": "txt log csv tsv xml html htm md json jsonl yaml yml ini cfg conf properties srt vtt sql py js css java kt sh toml lua c cpp h jsx tsx kts rs go swift gradle dart vue rb php cs hpp m mm bat ps1 zsh fish ass ssa lrc smali proto ndjson geojson json5 env diff patch tex rst graphql",
    "数据": "sqlite sqlite3 db db3 s3db plist",
}
KINDS = {
    "." + ext: kind for kind, extensions in GROUPS.items() for ext in extensions.split()
}
OFFICE = {
    ".docx",
    ".pptx",
    ".xlsx",
    ".odt",
    ".ods",
    ".odp",
    ".docm",
    ".xlsm",
    ".pptm",
    ".ppsx",
    ".dotx",
    ".xltx",
    ".potx",
    ".odg",
}
ARCHIVES = {
    ".zip",
    ".apk",
    ".jar",
    ".aab",
    ".apks",
    ".xapk",
    ".apkm",
    ".ipa",
    ".aar",
    ".war",
    ".whl",
    ".kmz",
    ".cbz",
}
RAW = {".heic", ".heif", ".dng", ".cr2", ".nef", ".arw", ".rw2", ".orf"}
EXTERNAL = {
    ext for ext, kind in KINDS.items() if kind in {"视频", "音频", "文档", "图片"}
} - {".eml", ".vcf", ".ics", ".svg", ".svgz", ".cbz", ".cbr"}
DIRECT_IMAGES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".gif",
    ".ico",
    ".svg",
    ".svgz",
    ".apng",
}
LIMIT = 512 * 1024


def open_mode(name):
    ext = Path(name).suffix.lower()
    if ext in DIRECT_IMAGES:
        return "image"
    if ext in RAW or (
        ext in EXTERNAL and KINDS[ext] != "图片" and ext not in OFFICE and ext != ".ts"
    ):
        return "external"
    return "preview"


def sniff(path):
    with path.open("rb") as stream:
        head = stream.read(512)
    if not path.suffix or path.suffix.lower() in {".bin", ".dat", ".tmp"}:
        for magic, ext in (
            (b"%PDF-", ".pdf"),
            (b"ID3", ".mp3"),
            (b"fLaC", ".flac"),
            (b"OggS", ".ogg"),
        ):
            if head.startswith(magic):
                return ext
        if head[4:8] == b"ftyp" and head[8:12] in (
            b"isom",
            b"mp41",
            b"mp42",
            b"avc1",
            b"M4A ",
        ):
            return ".m4a" if head[8:12] == b"M4A " else ".mp4"
    if path.suffix.lower() == ".ts" and (
        head.startswith(b"G") and head[188:189] == b"G" or b"\0" in head
    ):
        return "external"
    if (
        head.startswith(
            (
                b"\x89PNG\r\n",
                b"\xff\xd8\xff",
                b"GIF87a",
                b"GIF89a",
                b"II*\0",
                b"MM\0*",
            )
        )
        or (head.startswith(b"BM") and head[6:10] == b"\0" * 4)
        or head[8:12] == b"WEBP"
    ):
        return "raster"
    if KINDS.get(path.suffix.lower()) == "图片":
        return "raster"
    return "preview"


def raster(path):
    from PIL import Image, ImageOps

    with Image.open(path) as image:
        if image.width * image.height > 80000000:
            raise ValueError("图片过大，请另存到电脑查看")
        image.thumbnail((2400, 2400))
        preview = ImageOps.exif_transpose(image).convert("RGBA")
    target = path.with_name("preview.png")
    preview.save(target, "PNG")
    return target


def database(path):
    import sqlite3
    from contextlib import closing

    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * 1024 * 1024)
        rows = db.execute(
            "SELECT type, name, substr(sql,1,4096) FROM sqlite_master WHERE type IN ('table','view','index','trigger') ORDER BY type, name LIMIT 100"
        )
        return (
            "SQLite · 只读结构预览（最多 100 项）\n\n"
            + "\n\n".join(f"{kind}  {name}\n{ddl or ''}" for kind, name, ddl in rows)[
                :LIMIT
            ]
        )


def packed(path):
    import bz2
    import gzip
    import lzma
    import subprocess
    import tempfile
    from ddtool.platform import subprocess_creation_flags

    ext = path.suffix.lower()
    opener = {
        ".gz": gzip.open,
        ".gzip": gzip.open,
        ".bz2": bz2.open,
        ".bzip2": bz2.open,
        ".xz": lzma.open,
        ".lzma": lzma.open,
    }.get(ext)
    if not opener:
        with path.open("rb") as f:
            if f.read(2) == b"\x1f\x8b":
                opener = gzip.open
    if opener and not path.stem.lower().endswith(".tar"):
        with opener(path, "rb") as source:
            data = source.read(LIMIT + 1)
        if data[257:262] != b"ustar":
            text = decode(data[:LIMIT])
            return (text if text is not None else hex_view(data)) + (
                "\n…内容已截断" if len(data) > LIMIT else ""
            )
    # bsdtar on macOS and Windows lists members without extracting paths.
    with tempfile.TemporaryFile() as output:
        result = subprocess.run(
            ["tar", "-tf", str(path)],
            stdout=output,
            stderr=subprocess.PIPE,
            timeout=20,
            creationflags=subprocess_creation_flags(),
        )
        if result.returncode:
            raise ValueError("系统 tar 无法列出这个压缩包，可能需要密码或其他解压工具")
        output.seek(0)
        data = output.read(LIMIT + 1)
        return (
            "压缩包目录\n"
            + data[:LIMIT].decode(errors="replace")
            + ("\n…内容已截断" if len(data) > LIMIT else "")
        )


def mail(path):
    from email import policy
    from email.parser import BytesParser

    if path.stat().st_size > 12 * 1024 * 1024:
        raise ValueError("邮件超过 12 MiB，请另存后查看")
    message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    headers = [
        f"{name}: {message.get(name,'')}" for name in ("From", "To", "Subject", "Date")
    ]
    body = message.get_body(preferencelist=("plain", "html"))
    attachments = [
        part.get_filename() or part.get_content_type()
        for part in message.iter_attachments()
    ]
    if attachments:
        headers.append("附件：" + "、".join(attachments))
    return ("\n".join(headers) + "\n\n" + (body.get_content() if body else ""))[:LIMIT]


def contact_or_event(text):
    import quopri

    labels = {
        "FN": "姓名",
        "TEL": "电话",
        "EMAIL": "邮箱",
        "ORG": "组织",
        "TITLE": "职位",
        "ADR": "地址",
        "URL": "网址",
        "NOTE": "备注",
        "BDAY": "生日",
        "SUMMARY": "主题",
        "DTSTART": "开始",
        "DTEND": "结束",
        "LOCATION": "地点",
        "DESCRIPTION": "说明",
        "ORGANIZER": "组织者",
        "ATTENDEE": "参与者",
    }
    lines = []
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        field, _, value = line.partition(":")
        key = field.split(";")[0].split(".")[-1].upper()
        if key == "BEGIN" and value in ("VCARD", "VEVENT"):
            lines.append("")
        if key not in labels:
            continue
        if "QUOTED-PRINTABLE" in field.upper():
            value = quopri.decodestring(value.encode()).decode(errors="replace")
        if key in {"DTSTART", "DTEND"}:
            zone = re.search(r"TZID=([^;]+)", field)
            if zone:
                value += " (" + zone[1] + ")"
        if key in {"ADR", "ORG"}:
            value = " ".join(value.split(";"))
        value = value.replace(r"\n", "\n").replace(r"\,", ",")
        lines.append(labels[key] + "：" + value)
    return "\n".join(lines).strip() or text


def category(name):
    return KINDS.get(Path(name).suffix.lower(), "其他")


def decode(data):
    if data.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):
        return data.decode("utf-32", errors="replace")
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
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if mode == "preview":
        if ext in OFFICE:
            return office(path)
        if ext in ARCHIVES or data.startswith(b"PK\x03\x04"):
            return archive(path)
        if data.startswith(b"SQLite format 3\0"):
            return database(path)
        if ext == ".eml":
            return mail(path)
        if ext == ".plist" or data.startswith(b"bplist00"):
            import plistlib

            if len(data) > LIMIT:
                raise ValueError("属性列表过大，请另存后查看")
            return json.dumps(
                plistlib.loads(data), ensure_ascii=False, indent=2, default=str
            )[:LIMIT]
        if (
            KINDS.get(ext) == "压缩包"
            or ext == ".cbr"
            or data.startswith((b"7z\xbc\xaf", b"Rar!", b"\x1f\x8b"))
        ):
            return packed(path)
    text = decode(data[:LIMIT])
    if mode == "hex" or (text is None and mode != "text"):
        return f"{path.stat().st_size:,} 字节 · 十六进制（最多 8 KiB）\n" + hex_view(
            data
        )
    if text is None:
        text = data[:LIMIT].decode(errors="replace").replace("\0", "·")
    if ext in {".vcf", ".ics"} and mode == "preview":
        return contact_or_event(text)
    if ext in {".json", ".geojson"} and mode == "preview" and len(data) <= LIMIT:
        try:
            return json.dumps(json.loads(text), indent=2, ensure_ascii=False)[:LIMIT]
        except (ValueError, RecursionError):
            pass
    return text + ("\n…仅展示前 512 KiB" if len(data) > LIMIT else "")
