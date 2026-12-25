"""Draw annotation groups and extract unmarked detail in screenshot pixels."""
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen


_WRAP = Qt.TextWordWrap | Qt.TextWrapAnywhere
_INK = QColor("#152238")
_ACCENT = QColor("#ffcb69")
_MARK = QColor("#db3048")


def _node(row):
    nodes, level = row.get("nodes", []), row.get("level", 0)
    return nodes[level] if 0 <= level < len(nodes) else {}


def _point(image, x, y):
    return QPoint(max(0, min(image.width() - 1, round(x * image.width()))),
                  max(0, min(image.height() - 1, round(y * image.height()))))


def _target(image, row):
    rect = row.get("rect") or _node(row).get("rect")
    if not rect:
        return QRect()
    x, y, w, h = rect
    width, height = image.width(), image.height()
    return QRect(round(x * width), round(y * height), max(1, round(w * width)),
                 max(1, round(h * height))).intersected(image.rect())


def _expand(rect, pad):
    return rect.adjusted(-pad, -pad, pad, pad)


def crop(image: QImage, row: dict) -> QImage:
    """Include context around the selection without resampling or drawing on it."""
    target = _target(image, row)
    short = min(image.width(), image.height())
    if target.isEmpty():
        point = _point(image, row["x"], row["y"])
        target = _expand(QRect(point, point), short // 8)
    return image.copy(_expand(target, max(12, short // 16)).intersected(image.rect()))


def _heading(row):
    attrs = _node(row).get("attributes", {})
    number = f"#{row['number']:03d}"
    if str(attrs.get("password", "")).lower() == "true":
        return number
    name = attrs.get("text", "").strip() or attrs.get("content-desc", "").strip()
    return f"{number}  {name}" if name else number


class _Card:
    def __init__(self, title, note, font, width, pad):
        self.title, self.note, self.pad = title, note, pad
        self.font = font
        self.bold = QFont(font)
        self.bold.setBold(True)
        bounds = QRect(0, 0, width - 2 * pad, 0)
        head = QFontMetrics(self.bold).boundingRect(bounds, _WRAP, title)
        body = QFontMetrics(font).boundingRect(bounds, _WRAP, note)
        self.offset = head.height() + (pad // 2 if note else 0)
        self.size = QSize(max(head.width(), body.width()) + 2 * pad,
                          self.offset + body.height() + 2 * pad)

    def draw(self, painter, box):
        painter.setPen(QPen(Qt.white, max(1, self.pad // 5)))
        painter.setBrush(_INK)
        painter.drawRoundedRect(box, self.pad, self.pad)
        text = _expand(box, -self.pad)
        painter.setFont(self.bold)
        painter.setPen(_ACCENT)
        painter.drawText(text, _WRAP, self.title)
        if self.note:
            painter.setFont(self.font)
            painter.setPen(Qt.white)
            painter.drawText(text.adjusted(0, self.offset, 0, 0), _WRAP, self.note)


def _nearest(rect, point):
    return QPoint(max(rect.left(), min(rect.right(), point.x())),
                  max(rect.top(), min(rect.bottom(), point.y())))


def _place(bounds, size, target, click, anchor, blocked, gap):
    """Try the preferred center, then slide around all four sides of the target."""
    room = _expand(bounds, -gap)
    if size.width() > room.width() or size.height() > room.height():
        return None
    limits = room.adjusted(0, 0, 1 - size.width(), 1 - size.height())
    x = click.x() - size.width() // 2
    y = click.y() - size.height() // 2
    above = target.top() - size.height() - 2 * gap
    below = target.bottom() + 2 * gap
    left = target.left() - size.width() - 2 * gap
    right = target.right() + 2 * gap
    choices = []
    if anchor is not None:
        choices.append(anchor - QPoint(size.width() // 2, size.height() // 2))
    for dx in (x, left, right):
        choices.extend([QPoint(dx, above), QPoint(dx, below)])
    choices.extend([QPoint(right, y), QPoint(left, y)])
    for corner in choices:
        box = QRect(_nearest(limits, corner), size)
        if not any(box.intersects(other) for other in blocked):
            return box
    return None


def _layout(image, rows, marks, font, pad, panel):
    """Keep all notes inline, or move the entire legend out and place only IDs."""
    em = font.pixelSize()
    landscape = image.width() > image.height()
    x = 0 if landscape else image.width()
    y = (image.height() if landscape else 0) + pad
    column = max(8 * em, image.width() - 2 * pad) if landscape else 18 * em
    blocked = [_expand(QRect(click, click), pad * 2) for _, click, _ in marks]
    blocked.extend(_expand(target, pad) for target, _, _ in marks if target)
    cards, leaders = [], []
    for row, (target, click, anchor) in zip(rows, marks):
        card = _Card(_heading(row), row["note"], font, column if panel else 15 * em, pad)
        if panel:
            legend = QRect(x + pad, y, column, card.size.height())
            cards.append((card, legend))
            y += legend.height() + pad
            card = _Card(f"#{row['number']:03d}", "", font, column, pad)
        avoid = target if target else _expand(QRect(click, click), pad)
        box = _place(image.rect(), card.size, avoid, click, anchor, blocked, pad)
        if not panel and (box is None or card.size.height() > 7 * em):
            return _layout(image, rows, marks, font, pad, True)
        if box is not None:
            blocked.append(_expand(box, pad))
            cards.append((card, box))
            leaders.append(box)
        else:
            # Even a compact ID can obscure a full-screen target. Point directly
            # to the legend instead of covering the selection.
            leaders.append(legend)
    size = QSize(x + column + 2 * pad, max(image.height(), y)) if panel else image.size()
    return size, cards, leaders


def _draw_mark(painter, target, click, box, pad):
    edge = _nearest(target, box.center()) if target else click
    end = _nearest(box, edge)
    stroke = max(2, pad // 3)
    painter.setBrush(Qt.NoBrush)
    for color, width in ((Qt.white, stroke * 2), (_MARK, stroke)):
        painter.setPen(QPen(color, width))
        painter.drawLine(edge, end)
        if target:
            painter.drawRect(target)
        painter.drawLine(click.x() - pad, click.y(), click.x() + pad, click.y())
        painter.drawLine(click.x(), click.y() - pad, click.x(), click.y() + pad)


def render(image: QImage, rows) -> QImage:
    """Paint a group on a fresh image; only a running GUI application is required."""
    if image.isNull() or not rows:
        return image.copy()
    em = max(14, round(min(image.width(), image.height()) / 33))
    pad = em // 2
    font = QFont()
    font.setPixelSize(em)
    marks = []
    for row in rows:
        target = _target(image, row)
        click = _point(image, row["x"], row["y"])
        anchor = _point(image, *row["anchor"]) if row.get("anchor") else None
        marks.append((target, click, anchor))

    size, cards, leaders = _layout(image, rows, marks, font, pad, len(rows) > 4)
    result = QImage(size, QImage.Format_ARGB32_Premultiplied)
    result.fill(QColor("#e8edf4"))
    with QPainter(result) as painter:
        painter.drawImage(image.rect(), image, image.rect())
        painter.setRenderHint(QPainter.Antialiasing)
        for (target, click, _), box in zip(marks, leaders):
            _draw_mark(painter, target, click, box, pad)
        for card, box in cards:
            card.draw(painter, box)
    return result
