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
    return QPoint(
        max(0, min(image.width() - 1, round(x * image.width()))),
        max(0, min(image.height() - 1, round(y * image.height()))),
    )


def _rect(image, rect):
    if not rect:
        return QRect()
    x, y, w, h = rect
    width, height = image.width(), image.height()
    return QRect(
        round(x * width),
        round(y * height),
        max(1, round(w * width)),
        max(1, round(h * height)),
    ).intersected(image.rect())


def _target(image, row):
    return _rect(image, row.get("rect"))


def _auto_rect(image, row):
    if row.get("rect"):
        return QRect()
    return _rect(image, _node(row).get("rect"))


def _expand(rect, pad):
    return rect.adjusted(-pad, -pad, pad, pad)


def crop(image: QImage, row: dict) -> QImage:
    """Include context around the selection without resampling or drawing on it."""
    target = _target(image, row)
    short = min(image.width(), image.height())
    if target.isEmpty():
        if "x" in row and "y" in row:
            point = _point(image, row["x"], row["y"])
            target = _expand(QRect(point, point), short // 8)
        else:
            target = _auto_rect(image, row)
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
        body = QFontMetrics(font).boundingRect(bounds, _WRAP, note) if note else QRect()
        self.offset = head.height() + (pad // 2 if note else 0)
        self.size = QSize(
            max(head.width(), body.width()) + 2 * pad,
            self.offset + body.height() + 2 * pad,
        )

    def draw(self, painter, box, badge=False):
        painter.setPen(QPen(Qt.white, max(1, self.pad // 5)))
        painter.setBrush(_MARK if badge else _INK)
        painter.drawRoundedRect(box, self.pad, self.pad)
        text = _expand(box, -self.pad)
        painter.setFont(self.bold)
        painter.setPen(Qt.white if badge else _ACCENT)
        painter.drawText(text, _WRAP, self.title)
        if self.note:
            painter.setFont(self.font)
            painter.setPen(Qt.white)
            painter.drawText(text.adjusted(0, self.offset, 0, 0), _WRAP, self.note)


def _nearest(rect, point):
    return QPoint(
        max(rect.left(), min(rect.right(), point.x())),
        max(rect.top(), min(rect.bottom(), point.y())),
    )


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
    # Edge targets can have their first clear lane occupied by the fixed ID.
    choices.extend(
        [
            QPoint(x, above - size.height()),
            QPoint(x, below + size.height()),
            QPoint(left - size.width(), y),
            QPoint(right + size.width(), y),
        ]
    )
    for corner in choices:
        box = QRect(_nearest(limits, corner), size)
        if not any(box.intersects(other) for other in blocked):
            return box
    return None


def badge_boxes(bounds, marks, sizes, gap):
    """Anchor IDs to manual boxes or click points, independently of movable note positions."""
    points = [_expand(QRect(p, p), gap * 2) for t, p, _ in marks if not t]
    targets = [_expand(t, gap // 2) for t, _, _ in marks if t]
    placed = []
    for (target, click, _), size in zip(marks, sizes):
        limits = bounds.adjusted(1, 1, -size.width(), -size.height())
        if target:
            x, y = target.left(), target.top()
            above, below = y - size.height() - gap, target.bottom() + gap
            left, right = x - size.width() - gap, target.right() + gap
            choices = [
                (x, above),
                (x, below),
                (right, y),
                (left, y),
                (target.right() - size.width(), above),
                (target.right() - size.width(), below),
            ]
        else:
            cx, cy = click.x(), click.y()
            d = max(gap * 2, size.height() // 2 + gap)
            choices = [
                (cx + d, cy - size.height() - d),
                (cx + d, cy + d),
                (cx - size.width() - d, cy - size.height() - d),
                (cx - size.width() - d, cy + d),
                (cx - size.width() // 2, cy - size.height() - d),
                (cx - size.width() // 2, cy + d),
                (cx + d, cy - size.height() // 2),
                (cx - size.width() - d, cy - size.height() // 2),
            ]
        # Extra radial lanes for dense selections.
        for step in range(1, len(placed) + 4):
            offset = step * (size.height() + gap)
            for dx, dy in ((1, -1), (1, 1), (-1, -1), (-1, 1), (0, -1), (0, 1)):
                choices.append(
                    (
                        click.x() + dx * offset - size.width() // 2,
                        click.y() + dy * offset - size.height() // 2,
                    )
                )
        options = [QRect(_nearest(limits, QPoint(x, y)), size) for x, y in choices]
        for avoid in (targets, []):
            box = next(
                (
                    r
                    for r in options
                    if not any(r.intersects(o) for o in points + placed + avoid)
                ),
                None,
            )
            if box is not None:
                break
        placed.append(box if box is not None else options[0])
    return placed


def _layout(image, rows, marks, font, pad, panel):
    """Place fixed IDs first, then arrange text around them or in a legend."""
    em = font.pixelSize()
    landscape = image.width() > image.height()
    x = 0 if landscape else image.width()
    y = (image.height() if landscape else 0) + pad
    column = max(8 * em, image.width() - 2 * pad) if landscape else 18 * em
    blocked = [_expand(QRect(click, click), pad * 2) for _, click, _ in marks]
    blocked.extend(_expand(target, pad) for target, _, _ in marks if target)
    ids = [_Card(f"#{row['number']:03d}", "", font, column, pad // 2) for row in rows]
    badges = badge_boxes(image.rect(), marks, [c.size for c in ids], pad)
    blocked.extend(_expand(box, pad // 2) for box in badges)
    cards, leaders = [], []
    for row, (target, click, anchor), badge in zip(rows, marks, badges):
        card = _Card(
            _heading(row), row["note"], font, column if panel else 15 * em, pad
        )
        if panel:
            box = QRect(x + pad, y, column, card.size.height())
            y += box.height() + pad
            leaders.append(badge)
        else:
            avoid = target if target else _expand(QRect(click, click), pad)
            box = _place(image.rect(), card.size, avoid, click, anchor, blocked, pad)
            if box is None or card.size.height() > 7 * em:
                return _layout(image, rows, marks, font, pad, True)
            blocked.append(_expand(box, pad))
            leaders.append(box)
        cards.append((card, box))
    size = (
        QSize(x + column + 2 * pad, max(image.height(), y)) if panel else image.size()
    )
    return size, cards, leaders, list(zip(ids, badges))


def _draw_mark(painter, target, auto_rect, click, box, pad, badge):
    edge = _nearest(target, box.center()) if target else click
    end = _nearest(box, edge)
    stroke = max(2, pad // 3)
    painter.setBrush(Qt.NoBrush)
    if auto_rect and not target:
        dash_w = max(1, stroke // 2)
        for color, width in ((QColor(255, 255, 255, 190), dash_w + 2), (QColor(204, 40, 66, 170), dash_w)):
            pen = QPen(color, width, Qt.DashLine)
            painter.setPen(pen)
            painter.drawRect(auto_rect)
    for color, width in ((Qt.white, stroke * 2), (_MARK, stroke)):
        painter.setPen(QPen(color, width))
        if target:
            painter.drawRect(target)
            if box != badge:
                painter.drawLine(edge, end)
        else:
            painter.drawLine(click, _nearest(badge, click))
            if box != badge:
                painter.drawLine(click, end)
    if not target:
        radius = max(4, pad // 2)
        painter.setPen(QPen(Qt.white, max(2, stroke)))
        painter.setBrush(_MARK)
        painter.drawEllipse(click, radius, radius)


def render(image: QImage, rows, hotspots=None) -> QImage:
    """Paint a group on a fresh image; only a running GUI application is required."""
    if image.isNull() or not rows:
        return image.copy()
    em = max(14, round(min(image.width(), image.height()) / 33))
    pad = em // 2
    font = QFont()
    font.setPixelSize(em)
    marks = []
    auto_rects = []
    for row in rows:
        target = _target(image, row)
        click = _point(image, row["x"], row["y"])
        anchor = _point(image, *row["anchor"]) if row.get("anchor") else None
        marks.append((target, click, anchor))
        auto_rects.append(_auto_rect(image, row))

    size, cards, leaders, badges = _layout(image, rows, marks, font, pad, len(rows) > 4)
    if hotspots is not None:
        for row, (_, badge), (_, card), (target, click, _) in zip(rows, badges, cards, marks):
            for rect in (badge, card, target or _expand(QRect(click, click), pad)):
                hotspots.append(dict(key=row["key"], x=rect.x(), y=rect.y(),
                                     w=rect.width(), h=rect.height()))
    result = QImage(size, QImage.Format_ARGB32_Premultiplied)
    result.fill(QColor("#e8edf4"))
    with QPainter(result) as painter:
        painter.drawImage(image.rect(), image, image.rect())
        painter.setRenderHint(QPainter.Antialiasing)
        for (target, click, _), auto_rect, box, (_, badge) in zip(marks, auto_rects, leaders, badges):
            _draw_mark(painter, target, auto_rect, click, box, pad, badge)
        for card, box in cards:
            card.draw(painter, box)
        for card, box in badges:
            card.draw(painter, box, badge=True)
    return result
