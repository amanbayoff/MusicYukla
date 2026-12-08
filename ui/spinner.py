"""Yuklanish animatsiyasi: aylanuvchi yoy (ixtiyoriy - o'rtasida foiz). Ko'rinmasa taymer to'xtaydi (CPU sarflamaydi)."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .theme import C


class Spinner(QWidget):
    FPS_MS = 16

    def __init__(self, size: int = 20, width: float = 2.5, parent=None, color: str | None = None):
        super().__init__(parent)
        self._size = size
        self._width = width
        self._color = color
        self.angle = 0
        self.percent = -1
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.timer = QTimer(self)
        self.timer.setInterval(self.FPS_MS)
        self.timer.timeout.connect(self._tick)
        self.hide()

    def set_size(self, size: int):
        self._size = size
        self.setFixedSize(size, size)
        self.update()

    def start(self, percent: int = -1):
        self.percent = percent
        self.show()
        self.raise_()
        self.update()

    def stop(self):
        self.hide()

    def set_percent(self, p: int):
        self.percent = int(p)
        self.update()

    @property
    def spinning(self) -> bool:
        return self.isVisible() and self.timer.isActive()

    def showEvent(self, e):
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _tick(self):
        self.angle = (self.angle + 6) % 360
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        m = self._width / 2 + 1
        r = QRectF(m, m, self._size - 2 * m, self._size - 2 * m)
        track = QColor(C["text3"])
        track.setAlpha(70)
        p.setPen(QPen(track, self._width))
        p.drawEllipse(r)
        pen = QPen(QColor(self._color or C["accent"]), self._width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, int(-self.angle * 16), 100 * 16)
        if self.percent >= 0 and self._size >= 40:
            p.setPen(QColor(C["text"]))
            f = p.font()
            f.setPixelSize(max(10, self._size // 4))
            f.setBold(True)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self.percent}%")
        p.end()
