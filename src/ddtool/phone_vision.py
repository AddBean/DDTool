"""Small, local shape proposals for text-poor screens. No native CV dependency."""

from functools import lru_cache
import re
from PIL import Image, ImageChops, ImageDraw
from .phone_page import Node

# Work at a fixed logical width. Bound the work on photographs and noisy frames.
_RUN = re.compile(b"\xff+")


def components(gray):
    edges = ImageChops.lighter(
        *(
            ImageChops.difference(gray, ImageChops.offset(gray, dx, dy))
            for dx, dy in ((1, 0), (0, 1))
        )
    )
    edges.paste(0, (0, 0, gray.width, 1))
    edges.paste(0, (0, 0, 1, gray.height))
    rows = edges.point([0] * 5 + [255] * 251).tobytes()
    # Join overlapping runs on adjacent scan lines. Each group shares a box.
    previous = []
    count = 0
    for y in range(gray.height):
        current = []
        start = y * gray.width
        for m in _RUN.finditer(rows, start, start + gray.width):
            count += 1
            if count > 9000:
                raise OverflowError("too many edge runs")
            x, r = m.start() - start, m.end() - start
            touching = [old for a, b, old in previous if b >= x and a <= r]
            box = touching[0] if touching else [x, y, r, y + 1]
            box[0] = min(box[0], x)
            box[2] = max(box[2], r)
            box[3] = y + 1
            for other in touching[1:]:
                if other is box:
                    continue
                box[0] = min(box[0], other[0])
                box[1] = min(box[1], other[1])
                box[2] = max(box[2], other[2])
                for run in previous + current:
                    if run[2] is other:
                        run[2] = box
            current.append([x, r, box])
        for _, _, box in previous:
            if box[3] == y:
                yield tuple(box)
                box[3] = -1
        previous = current


def signature(mask):
    bounds = mask.getbbox()
    if not bounds:
        return 0
    small = mask.crop(bounds).resize((20, 20), Image.Resampling.BILINEAR)
    return int.from_bytes(
        small.point([0] * 110 + [255] * 146).convert("1").tobytes(), "big"
    )


@lru_cache(maxsize=1)
def templates():
    shapes = []
    for pen in (6, 10):
        for name, points in (
            ("返回", [(46, 6), (18, 32), (46, 58)]),
            ("返回", [(32, 6), (6, 32), (32, 58), (6, 32), (58, 32)]),
            ("新增", [(32, 6), (32, 58), (32, 32), (6, 32), (58, 32)]),
            ("关闭", [(8, 8), (56, 56), (32, 32), (56, 8), (8, 56)]),
            ("搜索", [(39, 39), (58, 58)]),
            ("搜索", [(45, 45), (58, 58)]),
            ("新增", [(32, 17), (32, 47), (32, 32), (17, 32), (47, 32)]),
        ):
            im = Image.new("L", (64, 64))
            draw = ImageDraw.Draw(im)
            if name == "搜索":
                end = 53 if points[0][0] == 45 else 48
                draw.ellipse((3, 3, end, end), outline=255, width=pen)
            if name == "新增" and points[0][1] == 17:
                draw.ellipse((1, 1, 62, 62), outline=255, width=pen)
            draw.line(points, fill=255, width=pen, joint="curve")
            for x, y in points:
                d = pen // 2
                draw.ellipse((x - d, y - d, x + d, y + d), fill=255)
            shapes.append((name, signature(im)))
    return shapes


def classify(gray, box):
    x, y, r, b = box
    tile = gray.crop((x - 1, y - 1, r, b))
    lo, hi = tile.getextrema()
    if hi - lo < 10:
        return None
    mid = (hi + lo) // 2
    light = tile.getpixel((0, 0)) > mid
    mask = tile.point([255 if (v > mid) != light else 0 for v in range(256)])
    bits = signature(mask)
    if not bits:
        return None
    scores = {}
    for name, ref in templates():
        score = 2 * (bits & ref).bit_count() / (bits.bit_count() + ref.bit_count())
        scores[name] = max(scores.get(name, 0), score)
    (name, best), (_, second) = sorted(scores.items(), key=lambda s: -s[1])[:2]
    if name == "新增":
        # A circle with clock hands can score well against the circled plus.
        # Require foreground on all four arms, inside any outer rim.
        if best < 0.81 or bits.bit_count() > 260:
            return None
        core = mask.crop(mask.getbbox()).resize((20, 20), Image.Resampling.BILINEAR)
        for point in ((6, 10), (13, 10), (10, 6), (10, 13)):
            if core.getpixel(point) < 100:
                return None
    if best >= 0.78 and best - second >= 0.08:
        return name, round(best, 2)


def triples(dots):
    for axis in (0, 1):
        across = 1 - axis
        for first in dots:
            x, y, r, b = first
            unit = max(r - x, b - y)
            row = sorted(
                [
                    p
                    for p in dots
                    if abs(p[across] - first[across]) <= 1
                    and 0 < p[axis] - first[axis] <= 6 * unit
                    and abs((p[2] - p[0]) - (r - x)) <= 1
                    and abs((p[3] - p[1]) - (b - y)) <= 1
                ],
                key=lambda p: p[axis],
            )
            if len(row) != 2:
                continue
            d = row[0][axis] - first[axis]
            if (
                1.1 * unit <= d <= 3 * unit
                and abs(row[1][axis] - first[axis] - 2 * d) <= 1
            ):
                yield x, y, row[1][2], row[1][3]


def detect(frame, device, words):
    w, h = device
    if min(w, h) < 320 or len(words) > 300:
        return []
    scale = min(w, h) / 360
    if max(w, h) / scale > 1200:
        return []
    gray = frame.convert("L").resize(
        (round(w / scale), round(h / scale)), Image.Resampling.BOX
    )
    out = []
    dots = []

    def propose(box, name, confidence):
        bounds = tuple(round(v * scale) for v in box)
        x, y, r, b = bounds
        if any(
            a.bounds[0] < (x + r) / 2 < a.bounds[2]
            and a.bounds[1] < (y + b) / 2 < a.bounds[3]
            for a in words
        ):
            return
        field = name == "空白输入区"
        out.append(
            Node(
                name if field else "图标:" + name,
                "",
                "FieldHint" if field else "Icon",
                bounds,
                ("候选",),
                "",
                False,
                False,
                False,
                False,
                confidence,
            )
        )

    try:
        boxes = list(components(gray))
    except OverflowError:
        return []
    if len(boxes) > 900:
        return []
    for box in boxes:
        x, y, r, b = box
        width, height = r - x, b - y
        if y < 18 or b > gray.height - 12:
            continue
        if 3 <= width <= 7 and 3 <= height <= 7 and abs(width - height) <= 1:
            dots.append(box)
        if width >= 130 and 26 <= height <= 64 and width >= 3 * height:
            lo, hi = gray.crop((x + 10, y + 7, r - 10, b - 7)).getextrema()
            if hi - lo <= 5 and not any(
                abs((x + r) * scale - a.bounds[0] - a.bounds[2]) < width * scale
                and abs((y + b) * scale - a.bounds[1] - a.bounds[3]) < height * scale
                for a in words
            ):
                propose(box, "空白输入区", 0.7)
        if 8 <= width <= 36 and 12 <= height <= 36 and 0.39 <= width / height <= 1.27:
            match = classify(gray, box)
            if match:
                propose(box, *match)
    if len(dots) <= 100:
        for box in triples(dots):
            propose(box, "更多", 0.85)
    return out if len(out) <= 16 else []
