"""Local text detection. Frames never leave the machine or enter the cache."""

from collections import OrderedDict
from io import BytesIO
from dataclasses import replace
from hashlib import blake2b
import json
import re
import subprocess
import sys
import time
from threading import Thread

from .config import get_config_dir
from .phone_page import Node

INSTALL_HINT = "未安装 OCR，请在 Windows 本机执行 ddtool device install-ocr"


def runtime():
    return get_config_dir() / "ocr-v6" / "Scripts" / "python.exe"


def install():
    if sys.platform != "win32":
        raise ValueError("此安装命令仅用于 Windows，macOS 使用系统 Vision")
    exe = runtime()
    try:
        if not exe.exists():
            subprocess.run(
                ["py", "-3.11", "-I", "-m", "venv", str(exe.parents[1])], check=True
            )
        subprocess.run(
            [
                str(exe),
                "-I",
                "-m",
                "pip",
                "install",
                "--only-binary=:all:",
                "rapidocr==3.10.1",
                "onnxruntime==1.32.0",
            ],
            check=True,
        )
        subprocess.run(
            [str(exe), "-I", "-c", "from rapidocr import RapidOCR; RapidOCR()"],
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("OCR 安装失败，请检查 Python 3.11、网络和运行库") from exc
    return {"ocr": "RapidOCR"}


def backend():
    if sys.platform == "darwin":
        return "Vision"
    if sys.platform == "win32" and runtime().is_file():
        return "RapidOCR"
    return None


def vision(rgb, w, h):
    import Quartz as cg
    import objc
    import Vision
    from Foundation import NSData

    with objc.autorelease_pool():
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        req.setRecognitionLanguages_(["zh-Hans", "en-US"])
        req.setUsesLanguageCorrection_(False)
        # Reuse the packed RGB bytes already needed for the frame cache.
        data = NSData.dataWithBytes_length_(rgb, len(rgb))
        image = cg.CGImageCreate(
            w,
            h,
            8,
            24,
            3 * w,
            cg.CGColorSpaceCreateWithName(cg.kCGColorSpaceSRGB),
            cg.kCGImageAlphaNone,
            cg.CGDataProviderCreateWithCFData(data),
            None,
            False,
            cg.kCGRenderingIntentDefault,
        )
        if image is None:
            raise ValueError("Vision 无法读取画面")
        handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(
            image, {}
        )
        ok, err = handler.performRequests_error_([req], None)
        if not ok:
            raise ValueError("Vision 文字识别失败")
        rows = []
        for observation in req.results() or []:
            candidates = observation.topCandidates_(1)
            if candidates:
                best = candidates[0]
                (x, y), (dx, dy) = observation.boundingBox()
                rows.append(
                    (
                        str(best.string()),
                        float(best.confidence()),
                        (x * w, (1 - y - dy) * h, (x + dx) * w, (1 - y) * h),
                    )
                )
        return rows


# The optional Windows runtime is isolated from the frozen application's Qt, numpy and DLLs.
WORKER = """
import sys, json, contextlib
with contextlib.redirect_stdout(sys.stderr):
    from rapidocr import RapidOCR
    engine=RapidOCR(params={"Det.limit_side_len":960,"Det.limit_type":"max"})
for line in sys.stdin.buffer:
    data=sys.stdin.buffer.read(int(line))
    with contextlib.redirect_stdout(sys.stderr):
        out=engine(data,use_cls=False)
    rows=[]
    if out.txts:
        for text, score, box in zip(out.txts,out.scores,out.boxes):
            x,y=zip(*box)
            rows.append([text,float(score),list(map(float,(min(x),min(y),max(x),max(y))))])
    print(json.dumps(rows), flush=True)
"""


class Reader:
    def __init__(self):
        self.cache = OrderedDict()
        self._visual = None
        self.process = None
        self.last = 0
        self.reset_stats()

    def reset_stats(self):
        self.vision_ms = 0
        self.calls = self.hits = self.elapsed = self.frames = 0

    def close(self):
        self.cache.clear()
        self._visual = None
        p, self.process = self.process, None
        if p:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()

    def rapid(self, png):
        if not self.process or self.process.poll() is not None:
            self.close()
            self.process = subprocess.Popen(
                [str(runtime()), "-I", "-u", "-c", WORKER],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        p = self.process
        reply = []

        def exchange():
            try:
                p.stdin.write(str(len(png)).encode() + b"\n" + png)
                p.stdin.flush()
                reply.append(p.stdout.readline())
            except (OSError, ValueError):
                pass

        thread = Thread(target=exchange, daemon=True)
        thread.start()
        thread.join(15)
        if not reply or not reply[0]:
            self.close()
            raise ValueError("RapidOCR 无响应，请重新安装 OCR 扩展")
        return json.loads(reply[0])

    def proposals(self, frame, size, words):
        # The OCR LRU returns the same list only for an identical frame and scale.
        if self._visual and self._visual[0] is words:
            return self._visual[1]
        start = time.perf_counter()
        from .phone_vision import detect

        hints = detect(frame, size, words)
        self.vision_ms += round((time.perf_counter() - start) * 1000)
        self._visual = (words, hints)
        return hints

    def confirm(self, frame, package, size, node):
        if frame.size != size:
            return node
        x, y, r, b = node.bounds
        pad = max(8, (b - y) // 2)
        left, top = max(0, x - pad), max(0, y - pad)
        crop = frame.crop((left, top, min(r + pad, size[0]), min(b + pad, size[1])))
        words = self.recognize(crop, package, crop.size)
        if len(words) == 1:
            word = words[0]
            a, c, d, e = word.bounds
            absolute = replace(word, bounds=(left + a, top + c, left + d, top + e))
            if node.near(absolute):
                return absolute
        return node

    def recognize(self, image, package, device, region="full"):
        self.last = time.monotonic()
        w, h = image.size
        dw, dh = device
        if abs((w / h) / (dw / dh) - 1) > 0.04:
            raise ValueError("识别画面方向与设备不一致")
        top, end = {"top": (0, h // 3), "bottom": (h * 2 // 3, h), "full": (0, h)}[
            region
        ]
        if region != "full":
            image = image.crop((0, top, w, end))
        if image.mode != "RGB":
            image = image.convert("RGB")
        rgb = image.tobytes()
        key = (
            package,
            device,
            w,
            h,
            region,
            blake2b(rgb, digest_size=16).digest(),
        )
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        started = time.monotonic()
        self.calls += 1
        if backend() == "Vision":
            rows = vision(rgb, *image.size)
        elif backend() == "RapidOCR":
            output = BytesIO()
            image.save(output, "PNG", compress_level=1)
            rows = self.rapid(output.getvalue())
        else:
            raise ValueError(INSTALL_HINT)
        self.elapsed += round((time.monotonic() - started) * 1000)
        nodes = []
        for text, score, (x, y, r, b) in rows:
            label = " ".join(text.split())[:160]
            if not label or score < 0.35:
                continue
            box = (
                max(0, round(x * dw / w)),
                max(0, round((y + top) * dh / h)),
                min(dw, round(r * dw / w)),
                min(dh, round((b + top) * dh / h)),
            )
            if box[0] >= box[2] or box[1] >= box[3]:
                continue
            secret = bool(
                re.search(
                    r"验证码|动态码|校验码|密码|verification code|(?<!\d)\d{4,8}(?!\d)",
                    label,
                    re.I,
                )
            )
            nodes.append(
                Node(
                    "敏感内容" if secret else label,
                    "",
                    "OCR",
                    box,
                    (),
                    "",
                    False,
                    False,
                    secret,
                    False,
                    round(score, 3),
                )
            )
        nodes.sort(key=lambda n: (n.bounds[1], n.bounds[0]))
        self.cache[key] = nodes
        if len(self.cache) > 4:
            self.cache.popitem(last=False)
        return nodes


def merge(controls, words):
    """Keep the interactive control when its text is also present in the frame."""
    result = list(controls)
    for word in words:
        x, y, r, b = word.bounds
        for n in controls:
            left, top, right, bottom = n.bounds
            if not (
                left - 4 <= (x + r) / 2 <= right + 4
                and top - 4 <= (y + b) / 2 <= bottom + 4
            ):
                continue
            if (
                n.secret
                or n.editable
                or n.label.replace(" ", "") == word.label.replace(" ", "")
            ):
                break
        else:
            result.append(word)
    return result


def sections(frame, size, nodes):
    """Recognize a smaller section label on a contrasting horizontal band."""
    from PIL import Image

    w, h = size
    column = sorted(
        (n for n in nodes if n.label and not n.visual and n.bounds[0] < w / 3),
        key=lambda n: n.bounds[1],
    )
    if len(column) < 3:
        return {}
    # Sample a few pixels across each row. Text and icons occupy a minority.
    strip = frame.resize((17, frame.height), Image.Resampling.NEAREST).convert("L")

    def background(n):
        y = min(strip.height - 1, (n.bounds[1] + n.bounds[3]) * strip.height // (2 * h))
        return sorted(strip.crop((0, y, 17, y + 1)).tobytes())[8]

    result = {}
    heading = None
    previous = None
    last_tint = 0
    for n in column:
        x, top, _, bottom = n.bounds
        height = bottom - top
        tint = background(n)
        if previous:
            a, y, _, b = previous.bounds
            aligned = abs(x - a) <= height / 3 and 0 <= top - b <= 4 * height
            if not aligned or abs(tint - last_tint) >= 10:
                heading = None
                if (
                    aligned
                    and abs(tint - last_tint) >= 10
                    and (b - y) <= height * 0.92
                    and not previous.secret
                    and not previous.editable
                ):
                    heading = previous.label
            if heading and not n.secret and not n.scope:
                result[n] = heading
        previous, last_tint = n, tint
    return result
