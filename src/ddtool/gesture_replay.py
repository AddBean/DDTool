"""Session-local touch macros. Never store text, clipboard data or screen contents."""
import time

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

from ddtool.mirror_session import touch


class GestureReplay(QObject):
    changed = Signal()

    def __init__(self, view):
        super().__init__(view)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self._next)
        self._state = "idle"
        self._release = None
        self.events = []
        self._count = 0

    @Property(str, notify=changed)
    def state(self):
        return self._state

    @Property(int, notify=changed)
    def count(self):
        return self._count

    @Slot()
    def clear(self):
        self.stop()
        self.events.clear()
        self._count = 0
        self.changed.emit()

    @Slot()
    def begin(self):
        view = self.parent()
        if view.ready and view.android and self._state == "idle":
            self.clear()
            self._state = "capture"
            self._start = time.monotonic()
            self.timer.start(60000)
            self.changed.emit()

    def capture(self, action, x, y):
        if self._state != "capture":
            return
        down = bool(self.events and self.events[-1][1] != 1)
        if (not down and action != 0) or (down and action == 0):
            return
        if not self.events:
            self._start = time.monotonic()
        self.events.append((time.monotonic() - self._start, action, x, y))
        if action == 0:
            self._count += 1
            self.changed.emit()
        if len(self.events) >= 10000:
            self.stop()

    @Slot()
    def stop(self):
        self.timer.stop()
        if self._state == "capture" and self.events and self.events[-1][1] != 1:
            _, _, x, y = self.events[-1]
            self.events.append((time.monotonic() - self._start, 1, x, y))
        if self._release:
            self.parent().session.commands.put(self._release)
            self._release = None
        self._state = "idle"
        self.changed.emit()

    @Slot(int)
    def play(self, repeats):
        view = self.parent()
        if not (self.events and self._state == "idle" and view.ready and view.android and 1 <= repeats <= 10):
            return
        self._state = "playing"
        self._remaining = repeats
        self._index = 0
        self._start = time.monotonic()
        self.changed.emit()
        self._next()

    def _next(self):
        if self._state != "playing":
            self.stop()
            return
        view = self.parent()
        _, action, x, y = self.events[self._index]
        size = (view.image.width(), view.image.height())
        view.session.commands.put(touch(action, x, y, *size))
        self._release = None if action == 1 else touch(1, x, y, *size)
        self._index += 1
        if self._index == len(self.events):
            self._remaining -= 1
            if not self._remaining:
                self.stop()
                return
            self._index = 0
            self._start = time.monotonic() + .5
        delay = self._start + self.events[self._index][0] - time.monotonic()
        self.timer.start(max(0, round(delay * 1000)))
