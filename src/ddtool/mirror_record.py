"""Bounded video-only recording, independent of input frame cadence."""
from fractions import Fraction
import queue
import threading
import time

from ddtool.mirror_components import decoder


class Recording:
    def __init__(self, path, finished):
        self.path = path
        self.finished = finished
        self.frames = queue.Queue(maxsize=3)
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()

    def submit(self, image):
        if self.stop.is_set():
            return
        try:
            self.frames.put_nowait((time.monotonic(), image))
        except queue.Full:
            pass

    def _run(self):
        try:
            from PIL import ImageOps
            av = decoder(self.stop, lambda _: None)
            with av.open(self.path, mode="w", format="mp4") as output:
                video = output.add_stream("mpeg4", rate=30)
                video.bit_rate = 4_000_000
                last = -1
                while not self.stop.is_set() or not self.frames.empty():
                    try:
                        when, image = self.frames.get(timeout=.1)
                    except queue.Empty:
                        continue
                    if last < 0:
                        start = when
                        video.width = image.width() // 2 * 2
                        video.height = image.height() // 2 * 2
                    pts = round((when - start) * 30)
                    if pts <= last:
                        continue
                    last = pts
                    picture = image_to_pil(image)
                    if picture.size != (video.width, video.height):
                        picture = ImageOps.pad(picture, (video.width, video.height))
                    frame = av.VideoFrame.from_image(picture)
                    frame = frame.reformat(video.width, video.height, "yuv420p")
                    frame.pts = pts
                    frame.time_base = Fraction(1, 30)
                    for packet in video.encode(frame):
                        output.mux(packet)
                if last >= 0:
                    for packet in video.encode():
                        output.mux(packet)
            self.finished("录屏已保存" if last >= 0 else "未收到录屏画面")
        except Exception as exc:
            self.finished(f"录屏失败：{exc}")


def image_to_pil(image):
    from PIL import Image
    from PySide6.QtGui import QImage
    rgb = image.convertToFormat(QImage.Format_RGB888)
    return Image.frombytes("RGB", (rgb.width(), rgb.height()), rgb.constBits(),
                           "raw", "RGB", rgb.bytesPerLine(), 1)
