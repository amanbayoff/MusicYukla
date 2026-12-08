"""Yon panel (bo'limlar ro'yxati): ☰ bilan yoki surib ochish/yopish, silliq animatsiya, holat eslab qolinadi.

Surish:
- sichqoncha / sensorli ekran: oynaning chap chetidan o'ngga sudrash - ochadi; panelning bo'sh joyidan chapga - yopadi;
- touchpad: ikki barmoq bilan gorizontal surish (o'ngga - ochadi, chapga - yopadi); ichki brauzer
  sahifasi ustida emas (u surishni o'zi ishlatadi).
"""
from __future__ import annotations

import time

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, Qt, QVariantAnimation, Signal
from PySide6.QtWidgets import QAbstractScrollArea, QWidget

SWIPE_PX = 60          # sudrash masofasi
WHEEL_PX = 140         # touchpad: shuncha gorizontal surish (WHEEL_WINDOW ichida)
WHEEL_WINDOW = 0.45
EDGE_W = 18            # yopiq panelda chap chetdagi sezgir zona


class EdgeZone(QWidget):
    """Panel yopiq bo'lganda chap chetdagi ko'rinmas zona: o'ngga sudralsa panel ochiladi."""
    swiped = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._start: QPoint | None = None

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._start = e.globalPosition().toPoint()
            e.accept()

    def mouseMoveEvent(self, e):
        if self._start is not None and e.globalPosition().toPoint().x() - self._start.x() >= SWIPE_PX:
            self._start = None
            self.swiped.emit()

    def mouseReleaseEvent(self, e):
        self._start = None


class Sidebar(QObject):
    changed = Signal(bool)

    def __init__(self, side: QWidget, root: QWidget, settings, width: int, parent=None):
        super().__init__(parent)
        self.side, self.root, self.settings, self.width = side, root, settings, width
        self.open = bool(settings.get("sidebar_open"))
        self.suspended = False
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(180)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(lambda v: self.side.setFixedWidth(int(v)))
        self.anim.finished.connect(self._finished)
        self.edge = EdgeZone(root)
        self.edge.swiped.connect(lambda: self.set_open(True))
        self._drag: QPoint | None = None
        self._wheel = 0.0
        self._wheel_t = 0.0
        side.installEventFilter(self)
        root.installEventFilter(self)
        self._apply(self.open)

    # ---------------------------------------------------------------- API
    def toggle(self):
        self.set_open(not self.open)

    def set_open(self, on: bool, animate: bool = True):
        if on == self.open and not self.anim.state() == QVariantAnimation.State.Running:
            return
        self.open = on
        self.settings.set("sidebar_open", on)
        if not animate:
            self.anim.stop()
            self._apply(on)
        else:
            self.side.show()
            self.anim.stop()
            self.anim.setStartValue(self.side.width() if self.side.isVisible() else 0)
            self.anim.setEndValue(self.width if on else 0)
            self.anim.start()
        self._place_edge()
        self.changed.emit(on)

    def _apply(self, on: bool):
        self.side.setFixedWidth(self.width if on else 0)
        self.side.setVisible(on)
        self._place_edge()

    def _finished(self):
        if not self.open:
            self.side.hide()

    def _place_edge(self):
        self.edge.setGeometry(0, 0, EDGE_W, self.root.height())
        self.edge.setVisible(not self.open and not self.suspended)
        if not self.open:
            self.edge.raise_()

    def suspend(self, on: bool):
        """Butun ekran (immersive) rejimida surish ishlamaydi."""
        self.suspended = on
        self._place_edge()

    def relayout(self):
        """Oyna o'lchami o'zgarganda (MainWindow.resizeEvent)."""
        self._place_edge()

    # ---------------------------------------------------------------- surish
    def eventFilter(self, obj, e):
        et = e.type()
        if obj is self.side:
            if et == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton:
                self._drag = e.globalPosition().toPoint()
            elif et == QEvent.Type.MouseMove and self._drag is not None:
                if self._drag.x() - e.globalPosition().toPoint().x() >= SWIPE_PX:
                    self._drag = None
                    self.set_open(False)
            elif et == QEvent.Type.MouseButtonRelease:
                self._drag = None
            return False
        if obj is self.root and et == QEvent.Type.Resize:
            self._place_edge()
            return False
        if obj is self.root and et == QEvent.Type.Wheel:
            # bolalar qabul qilmagan (yuqoriga uzatilgan) gorizontal surishlar shu yerga keladi.
            # Ilova darajasidagi filtr ishlatilmaydi: Qt WebEngine bilan birga jarayon yiqiladi.
            self.wheel(e.pixelDelta().x() or e.angleDelta().x(), e.pixelDelta().y() or e.angleDelta().y())
        return False

    def wheel(self, dx: float, dy: float, widget: QWidget | None = None, now: float | None = None) -> bool:
        """Touchpad gorizontal surish. Gorizontal aylantiriladigan joyda (karusel) ishlamaydi."""
        if self.suspended or not dx or abs(dx) < 2 * abs(dy):
            return False
        w = widget
        while w is not None:
            if isinstance(w, QAbstractScrollArea) and w.horizontalScrollBar().isVisible():
                return False
            w = w.parentWidget()
        now = time.monotonic() if now is None else now
        if now - self._wheel_t > WHEEL_WINDOW or (self._wheel and (dx > 0) != (self._wheel > 0)):
            self._wheel = 0.0
        self._wheel_t = now
        self._wheel += dx
        if self._wheel >= WHEEL_PX and not self.open:
            self._wheel = 0.0
            self.set_open(True)
            return True
        if self._wheel <= -WHEEL_PX and self.open:
            self._wheel = 0.0
            self.set_open(False)
            return True
        return False
