"""Umumiy kichik vidjetlar va chizish yordamchilari."""
from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSizePolicy, QStackedWidget, QWidget)

from . import icons
from .theme import C, qc


def draw_image(p: QPainter, rect: QRectF, pm: QPixmap | None, radius: float = 4, circle: bool = False,
               placeholder: str = "♪"):
    """Rasmni markazdan kvadrat qilib qirqib, yumaloq burchak bilan chizadi."""
    path = QPainterPath()
    if circle:
        path.addEllipse(rect)
    else:
        path.addRoundedRect(rect, radius, radius)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setClipPath(path)
    if pm is None or pm.isNull():
        p.fillRect(rect, qc("card"))
        p.setPen(qc("text3"))
        f = p.font()
        f.setPixelSize(int(rect.height() * 0.38))
        p.setFont(f)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, placeholder)
    else:
        w, h = float(pm.width()), float(pm.height())
        x0, y0 = 0.0, 0.0
        if abs(w / h - 4 / 3) < 0.05:  # YouTube hqdefault: 16:9 kadr qora chiziqlar ichida
            band = w * 9 / 16
            y0, h = (h - band) / 2, band
        tr = rect.width() / rect.height()
        if w / h > tr:
            sw = h * tr
            src = QRectF(x0 + (w - sw) / 2, y0, sw, h)
        else:
            sh = w / tr
            src = QRectF(x0, y0 + (h - sh) / 2, w, sh)
        p.drawPixmap(rect, pm, src)
    p.restore()


class GradientBackground(QWidget):
    """Tepada yengil gradientli fon (YouTube Music kabi)."""

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), qc("bg"))
        g = QLinearGradient(0, 0, 0, min(420, self.height()))
        g.setColorAt(0.0, qc("grad_top"))
        g.setColorAt(0.55, qc("grad_mid"))
        g.setColorAt(1.0, qc("bg"))
        p.fillRect(0, 0, self.width(), min(420, self.height()), g)


class Toast(QLabel):
    """Pastki o'ng burchakda qisqa xabar."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setWordWrap(True)
        self.setMaximumWidth(460)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade)
        self._eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._eff)
        self._anim = QPropertyAnimation(self._eff, b"opacity", self)

    def show_msg(self, text: str, ms: int = 3500, error: bool = False):
        self.setText(text)
        self.setStyleSheet(f"color: {C['err']};" if error else "")
        w = min(460, self.fontMetrics().horizontalAdvance(text) + 40)
        self.setFixedWidth(w)
        self.setFixedHeight(self.heightForWidth(w))
        par = self.parentWidget()
        self.move(par.width() - self.width() - 24, par.height() - self.height() - 150)
        self._anim.stop()
        self._eff.setOpacity(1.0)
        self.show()
        self.raise_()
        self._timer.start(ms)

    def _fade(self):
        self._anim.stop()
        self._anim.setDuration(400)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self.hide)
        self._anim.start()


class CurrentStack(QStackedWidget):
    """QStackedWidget, lekin minimal/afzal o'lcham faqat joriy sahifadan: yashirin sahifalar (masalan uzun
    sozlamalar bo'limi) oynani kattalashtirmasin - moslashuvchan oyna (ui/scale.py)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(lambda _i: self.updateGeometry())

    def minimumSizeHint(self):
        w = self.currentWidget()
        return w.minimumSizeHint().expandedTo(w.minimumSize()) if w is not None else super().minimumSizeHint()

    def sizeHint(self):
        w = self.currentWidget()
        return w.sizeHint() if w is not None else super().sizeHint()


class ElideLabel(QLabel):
    """Bir qatorli matn: joy yetmasa oxiri "…" bilan qisqaradi (oynani kengaytirib yubormaydi).
    To'liq matn maslahatda (tooltip) ko'rinadi."""

    def __init__(self, text: str = "", name: str | None = None, parent=None):
        super().__init__(parent)
        if name:
            self.setObjectName(name)
        self._full = ""
        self._link = None          # (href, rang): matn havola sifatida (set_link)
        self._tip = ""             # doimiy maslahat (setToolTip); qisqargan bo'lsa to'liq matn ham qo'shiladi
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(1)
        self.setText(text)

    def setText(self, text: str):
        self._full = text or ""
        if self._link is not None:
            self._link = None
            self.setTextFormat(Qt.TextFormat.PlainText)
        super().setText(self._full)
        self._elide()

    def set_link(self, href: str, text: str, color: str = ""):
        """Havola: ko'rinadigan matn qisqaradi, HTML buzilmaydi (elidedText HTML manbasiga qo'llanmaydi)."""
        self._full = text or ""
        self._link = (href, color)
        self.setTextFormat(Qt.TextFormat.RichText)
        QLabel.setText(self, "")
        self._elide()

    def setToolTip(self, tip: str):
        self._tip = tip or ""
        self._elide()

    def text(self) -> str:
        return self._full

    def full_text(self) -> str:
        return self._full

    def is_elided(self) -> bool:
        return self._shown != self._full

    def minimumSizeHint(self):
        sh = super().minimumSizeHint()
        sh.setWidth(1)
        return sh

    def sizeHint(self):
        sh = super().sizeHint()
        sh.setWidth(min(sh.width(), self.fontMetrics().horizontalAdvance(self._full) + 4))
        return sh

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def changeEvent(self, e):
        super().changeEvent(e)
        from PySide6.QtCore import QEvent
        if e.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._elide()

    _shown = ""

    def _elide(self):
        import html
        w = max(1, self.width() - 2)
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, w)
        self._shown = shown
        if self._link is not None:
            href, color = self._link
            style = f' style="color: {color};"' if color else ""
            out = f'<a href="{html.escape(href, quote=True)}"{style}>{html.escape(shown)}</a>'
        else:
            out = shown
        if out != QLabel.text(self):
            QLabel.setText(self, out)
        parts = [x for x in ((self._full if shown != self._full else ""), self._tip) if x]
        tip = "\n".join(parts)
        if QLabel.toolTip(self) != tip:
            QLabel.setToolTip(self, tip)


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def button(text: str = "", name: str | None = None, icon_name: str | None = None,
           tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if tooltip:
        b.setToolTip(tooltip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        b.setProperty("icon_name", icon_name)
        refresh_icon(b)
    return b


def refresh_icon(b: QPushButton, color: str | None = None):
    name = b.property("icon_name")
    if name:
        col = color or (C["chip_on_fg"] if b.objectName() == "Primary" else C["text"])
        b.setIcon(icons.icon(name, col, 20))


def refresh_icons(root: QWidget):
    for b in root.findChildren(QPushButton):
        refresh_icon(b)


def hsep() -> QFrame:
    f = QFrame()
    f.setObjectName("Sep")
    f.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return f


def hbox(*widgets, spacing: int = 8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for w in widgets:
        if w is None:
            lay.addStretch(1)
        elif isinstance(w, int):
            lay.addSpacing(w)
        else:
            lay.addWidget(w)
    return lay


def ask(parent, title: str, text: str) -> bool:
    """Ha/Yo'q savoli (tugmalar tanlangan tilda)."""
    from app.i18n import t
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Question)
    yes = box.addButton(t("yes"), QMessageBox.ButtonRole.YesRole)
    box.addButton(t("no"), QMessageBox.ButtonRole.NoRole)
    box.setDefaultButton(yes)
    box.exec()
    return box.clickedButton() is yes
