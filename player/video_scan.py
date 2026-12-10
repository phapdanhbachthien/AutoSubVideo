"""Sample frames from a local video at signed playback speeds."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import av
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QImage


def frame_at(path, position):
    with av.open(path) as media:
        stream = media.streams.video[0]
        origin = stream.start_time or 0
        target = origin + int(position / 1000 / stream.time_base)
        media.seek(target, stream=stream, backward=True, any_frame=False)
        frame = None
        for frame in media.decode(stream):
            if frame.pts is not None and frame.pts >= target:
                break
        if frame is None:
            return QImage()
        scale = min(1, 1280 / frame.width, 720 / frame.height)
        rgb = frame.reformat(width=max(1, round(frame.width * scale)),
                             height=max(1, round(frame.height * scale)), format='rgb24')
        plane = rgb.planes[0]
        return QImage(bytes(plane), rgb.width, rgb.height, plane.line_size,
                      QImage.Format_RGB888).copy()


class VideoScan(QObject):
    frame_ready = Signal(QImage)
    position_changed = Signal(int)
    playing_changed = Signal(bool)
    error = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.tick)
        self.path = None
        self.playing = False
        self.position = 0
        self.duration = 0
        self.rate = 1
        self.anchor_time = 0
        self.anchor_position = 0
        self.future = None
        self.generation = 0
        self.requested = None

    def start(self, path, position, duration, rate, playing):
        self.path, self.duration, self.rate = path, duration, rate
        if rate < 0 and position <= 0:
            position = duration
        self.set_playing(False)
        self.seek(position)
        self.tick()
        self.set_playing(playing)
        self.timer.start()

    def seek(self, position):
        self.anchor_position = self.position = min(self.duration, max(0, position))
        self.anchor_time = monotonic()
        self.generation += 1
        self.requested = None
        self.position_changed.emit(self.position)

    def set_playing(self, playing):
        self.anchor_position = self.position
        self.anchor_time = monotonic()
        self.playing = playing
        self.playing_changed.emit(playing)

    def tick(self):
        if self.playing:
            position = self.anchor_position + round((monotonic() - self.anchor_time) * self.rate * 1000)
            self.position = min(self.duration, max(0, position))
            self.position_changed.emit(self.position)
            if position <= 0 or position >= self.duration:
                self.set_playing(False)
        if self.future is not None and self.future.done():
            future, generation = self.future, self.future_generation
            self.future = None
            if generation == self.generation:
                try:
                    frame = future.result()
                except (OSError, ValueError, IndexError, av.FFmpegError) as error:
                    self.set_playing(False)
                    self.timer.stop()
                    self.error.emit(str(error))
                    return
                if not frame.isNull():
                    self.frame_ready.emit(frame)
        target = min(self.position, max(0, self.duration - 40))
        if self.future is None and self.requested != target:
            self.requested = target
            self.future_generation = self.generation
            self.future = self.executor.submit(frame_at, self.path, target)

    def stop(self):
        self.timer.stop()
        self.path = None
        self.generation += 1
        self.set_playing(False)

    def close(self):
        self.stop()
        self.executor.shutdown(wait=False, cancel_futures=True)
