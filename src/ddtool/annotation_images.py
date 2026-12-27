"""On-demand desktop previews and exports. Originals never contain markup."""

from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QUrl
from PySide6.QtGui import QImage


def group_key(row):
    return row.get("group") or row["key"]


def original_path(folder, row):
    group = group_key(row)
    if not isinstance(group, str) or not group or "\x00" in group:
        raise ValueError("截图分组无效")
    name = group + ".png"
    if Path(name).name != name or (folder / name).is_symlink():
        raise ValueError("截图路径无效")
    return folder / name


def image_for(folder, rows, key, original=False, hotspots=None):
    row = next((r for r in rows if r["key"] == key), None)
    if row is None:
        raise ValueError("找不到标注")
    path = original_path(folder, row)
    image = QImage(str(path))
    if image.isNull():
        raise ValueError("原始截图不可用")
    if original:
        return image
    from ddtool.annotation_render import render

    group = [r for r in reversed(rows) if group_key(r) == group_key(row)]
    return render(image, group, hotspots)


def data_url(image):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("无法生成预览")
    return "data:image/png;base64," + bytes(buffer.data().toBase64()).decode("ascii")


def thumbnail_url(folder, row):
    try:
        return QUrl.fromLocalFile(str(original_path(folder, row))).toString()
    except ValueError:
        return ""
