"""Gorizontal karusel: sarlavha yonida ‹ › strelkalar (YouTube Music kabi)."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from .images import ImageLoader
from .scale import px
from .theme import qc
from .widgets import button, draw_image, label

CARD = 160        # asosiy karta o'lchami (1.0 masshtab); haqiqiysi oyna kengligiga moslanadi
TEXT_H = 52       # karta ostidagi ikki qator matn


def text_h(size: int) -> int:
    return max(30, int(TEXT_H * size / CARD))


class Card(QWidget):
    clicked = Signal(object)

    def __init__(self, data: dict, round_: bool = False, size: int = 160, parent=None):
        super().__init__(parent)
        self.data = data
        self.round = round_
        self.size_ = size
        self.selected = False
        self.set_size(size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(data.get("name") or data.get("title") or "")
        ImageLoader.instance().loaded.connect(self._loaded)

    def set_size(self, size: int):
        self.size_ = size
        self.setFixedSize(size, size + text_h(size))
        self.update()

    def _loaded(self, url):
        if url == self.data.get("thumb"):
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.size_
        img = QRectF(0, 0, s, s)
        pm = ImageLoader.instance().get(self.data.get("thumb", ""))
        draw_image(p, img, pm, 8, circle=self.round, placeholder="♫" if not self.round else "☺")
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 60))
            if self.round:
                p.drawEllipse(img)
            else:
                p.drawRoundedRect(img, 8, 8)
        if self.selected:
            p.setPen(qc("accent"))
            p.setBrush(Qt.BrushStyle.NoBrush)
            pen = p.pen()
            pen.setWidth(3)
            p.setPen(pen)
            if self.round:
                p.drawEllipse(img.adjusted(1.5, 1.5, -1.5, -1.5))
            else:
                p.drawRoundedRect(img.adjusted(1.5, 1.5, -1.5, -1.5), 8, 8)
        k = s / CARD
        th = text_h(s)
        f = QFont(self.font())
        f.setPixelSize(max(9, int(14 * k)))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(qc("text"))
        align = Qt.AlignmentFlag.AlignHCenter if self.round else Qt.AlignmentFlag.AlignLeft
        title = self.data.get("name") or self.data.get("title") or ""
        p.drawText(QRectF(0, s + th * 6 / TEXT_H, s, th * 20 / TEXT_H), align | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f).elidedText(title, Qt.TextElideMode.ElideRight, s))
        f.setPixelSize(max(9, int(13 * k)))
        f.setWeight(QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(qc("text2"))
        sub = self.data.get("subtitle") or ""
        p.drawText(QRectF(0, s + th * 27 / TEXT_H, s, th * 20 / TEXT_H), align | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f).elidedText(sub, Qt.TextElideMode.ElideRight, s))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.data)


class Carousel(QWidget):
    item_clicked = Signal(object)

    def __init__(self, title: str, round_: bool = False, parent=None):
        super().__init__(parent)
        self.round = round_
        self.cards: list[Card] = []
        self.limit = 0          # eng katta karta (oyna balandligidan; 0 - cheklanmagan)
        self.card = CARD
        self.title = label(title, "H2")
        self.btn_l = button("", "Round", "left")
        self.btn_r = button("", "Round", "right")
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(self.btn_l)
        head.addSpacing(6)
        head.addWidget(self.btn_r)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.body = QWidget()
        self.body.setObjectName("ScrollBody")
        self.row = QHBoxLayout(self.body)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(20)
        self.row.addStretch(1)
        self.scroll.setWidget(self.body)
        self.scroll.setFixedHeight(CARD + TEXT_H + 4)
        self.scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addLayout(head)
        lay.addWidget(self.scroll)

        self.anim = QPropertyAnimation(self.scroll.horizontalScrollBar(), b"value", self)
        self.anim.setDuration(350)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.btn_l.clicked.connect(lambda: self._step(-1))
        self.btn_r.clicked.connect(lambda: self._step(1))
        sb = self.scroll.horizontalScrollBar()
        sb.rangeChanged.connect(self._update_buttons)
        sb.valueChanged.connect(self._update_buttons)

    def set_items(self, items: list[dict]):
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        for d in items:
            c = Card(d, self.round, self.card)
            c.clicked.connect(self.item_clicked)
            self.row.insertWidget(self.row.count() - 1, c)
            self.cards.append(c)
        self.scroll.horizontalScrollBar().setValue(0)
        self.setVisible(bool(items))
        self.relayout()
        self._update_buttons()

    def set_limit(self, n: int):
        if n != self.limit:
            self.limit = n
            self.relayout()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()

    def relayout(self):
        """Kartalar o'lchami: masshtabdagi o'lcham atrofida, ko'rinadigan qism butun kartalar bilan to'ladi
        (o'ngda bo'sh joy qolmaydi) - oyna kengaysa ustunlar ko'payadi, torayganda kamayadi."""
        gap = px(20)
        self.row.setSpacing(gap)
        target = px(CARD)
        if self.limit:
            target = max(px(64), min(target, self.limit - text_h(target)))
        w = self.scroll.viewport().width() or self.width()
        n = max(1, -(-(w + gap) // (target + gap)))        # ceil: karta target dan katta bo'lmasin
        size = max(px(56), (w - gap * (n - 1)) // n)
        if size != self.card or any(c.size_ != size for c in self.cards):
            self.card = size
            for c in self.cards:
                c.set_size(size)
        self.scroll.setFixedHeight(size + text_h(size) + 4)

    def set_selected(self, key: str | None, field: str = "browseId"):
        for c in self.cards:
            c.selected = bool(key) and c.data.get(field) == key
            c.update()

    def _step(self, direction: int):
        sb = self.scroll.horizontalScrollBar()
        step = max(self.card + px(20), self.scroll.viewport().width() // (self.card + px(20)) * (self.card + px(20)))
        target = max(0, min(sb.maximum(), (self.anim.endValue() if self.anim.state() else sb.value())
                            + direction * step))
        self.anim.stop()
        self.anim.setStartValue(sb.value())
        self.anim.setEndValue(target)
        self.anim.start()

    def _update_buttons(self, *_):
        sb = self.scroll.horizontalScrollBar()
        self.btn_l.setEnabled(sb.value() > 0)
        self.btn_r.setEnabled(sb.value() < sb.maximum())
        self.btn_l.setVisible(sb.maximum() > 0)
        self.btn_r.setVisible(sb.maximum() > 0)

    def wheelEvent(self, e):
        e.ignore()
