"""Umumiy kichik vidjetlar va chizish yordamchilari."""
from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSizePolicy, QWidget)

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


def ask_cache(parent, settings, name: str, why: str, on_yes, on_no=None) -> QMessageBox:
    """Oqim ochilmadi: "keshga yuklab ko'rsatilsinmi?" (oynani to'xtatmaydi). "Eslab qolish" belgilansa,
    javob stream_fallback sozlamasiga yoziladi (always/never)."""
    from app.i18n import t
    box = QMessageBox(parent)
    box.setWindowTitle(t("cache_ask_title"))
    box.setText(t("cache_ask_text", name=name or "video", e=why or "-"))
    box.setIcon(QMessageBox.Icon.Question)
    yes = box.addButton(t("cache_ask_yes"), QMessageBox.ButtonRole.YesRole)
    box.addButton(t("cancel"), QMessageBox.ButtonRole.NoRole)
    box.setDefaultButton(yes)
    cb = QCheckBox(t("cache_ask_remember"), box)    # ota bilan: Python obyekti yig'ilsa ham o'chib ketmasin
    box.setCheckBox(cb)
    box.setModal(False)

    def done(*_):
        ok = box.clickedButton() is yes
        if cb.isChecked():
            settings.set("stream_fallback", "always" if ok else "never")
        (on_yes if ok else (on_no or (lambda: None)))()

    box.finished.connect(done)
    box.yes_button = yes
    box.show()
    return box

