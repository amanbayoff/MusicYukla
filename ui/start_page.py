""""Brauzer" bo'limining bosh sahifasi: xatcho'plar plitkalari (Qt vidjeti, WebEngine kerak emas - tez ochiladi).

Plitka bosilsa - sayt ochiladi; ‹ › - tartibini o'zgartirish, ✕ - olib tashlash. Xatcho'plar app/bookmarks.py da.
"""
from __future__ import annotations

import zlib
from urllib.parse import urlparse

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from app import bookmarks
from app.i18n import t

from . import icons
from .scale import px
from .theme import C
from .widgets import ElideLabel, button, label

# taniqli saytlar uchun ilova belgilari (ui/icons.py), boshqalariga - bosh harf
_HOST_ICONS = {"youtube.com": ("youtube", "#ff0033"), "youtu.be": ("youtube", "#ff0033"),
               "instagram.com": ("instagram", ""), "tiktok.com": ("tiktok", "")}
_HOST_COLORS = {"ok.ru": "#ee8208", "vk.com": "#0077ff", "vk.ru": "#0077ff", "google.com": "#4285f4",
                "yandex.ru": "#fc3f1d", "pinterest.com": "#e60023", "facebook.com": "#1877f2"}


def _host(url: str) -> str:
    try:
        h = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def tile_pixmap(url: str, title: str, size: int) -> QPixmap:
    host = _host(url)
    for key, (name, col) in _HOST_ICONS.items():
        if host == key or host.endswith("." + key):
            return icons.pixmap(name, col or C["text"], size)
    col = next((c for k, c in _HOST_COLORS.items() if host == k or host.endswith("." + k)), "")
    if not col:
        col = QColor.fromHsv(zlib.crc32(host.encode()) % 360, 150, 190).name()   # har safar bir xil rang
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(col))
    p.drawEllipse(QRectF(0, 0, size, size))
    p.setPen(QColor("#ffffff"))
    f = p.font()
    f.setPixelSize(int(size * 0.48))
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, (title or host or "?")[:1].upper())
    p.end()
    return pm


class Tile(QFrame):
    def __init__(self, page, i: int, bm: dict, last: bool):
        super().__init__()
        self.setObjectName("Tile")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.page, self.i, self.url = page, i, bm["url"]
        self.setToolTip(bm["url"])
        self.setFixedSize(px(156), px(120))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(8), px(10), px(8), px(4))
        lay.setSpacing(px(4))
        ic = QLabel()
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setPixmap(tile_pixmap(bm["url"], bm["title"], px(40)))
        name = ElideLabel(bm["title"], "H3")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.btn_left = button("", "Link", "left", t("bm_left"))
        self.btn_right = button("", "Link", "right", t("bm_right"))
        self.btn_del = button("", "Link", "close", t("bm_delete"))
        for b in (self.btn_left, self.btn_right, self.btn_del):
            b.setIconSize(QSize(px(14), px(14)))
        self.btn_left.setEnabled(i > 0)
        self.btn_right.setEnabled(not last)
        row.addWidget(self.btn_left)
        row.addWidget(self.btn_right)
        row.addStretch(1)
        row.addWidget(self.btn_del)
        lay.addWidget(ic)
        lay.addWidget(name)
        lay.addLayout(row)
        self.btn_left.clicked.connect(lambda: page.move_tile(self.i, -1))
        self.btn_right.clicked.connect(lambda: page.move_tile(self.i, 1))
        self.btn_del.clicked.connect(lambda: page.remove_tile(self.i))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.page.on_open(self.url)
            e.accept()
            return
        super().mouseReleaseEvent(e)


class StartPage(QScrollArea):
    def __init__(self, ctx, on_open, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.on_open = on_open
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("ScrollBody")
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(px(8), px(24), px(8), px(16))
        v.setSpacing(px(10))
        v.addWidget(label(t("bm_title"), "H2"))
        v.addWidget(label(t("bm_hint"), "Muted", wrap=True))
        self.empty = label(t("bm_empty"), "Muted", wrap=True)
        v.addWidget(self.empty)
        self.grid_w = QWidget()
        from .links_page import FlowLayout
        self.grid = FlowLayout(self.grid_w, spacing=px(12))
        v.addWidget(self.grid_w)
        v.addStretch(1)
        self.tiles: list[Tile] = []
        self.refresh()

    def refresh(self):
        for w in self.tiles:
            self.grid.removeWidget(w)
            w.deleteLater()
        items = bookmarks.load(self.ctx.settings)
        self.tiles = [Tile(self, i, bm, i == len(items) - 1) for i, bm in enumerate(items)]
        for w in self.tiles:
            self.grid.addWidget(w)
        self.empty.setVisible(not items)
        self.grid_w.updateGeometry()

    def move_tile(self, i: int, step: int):
        bookmarks.move(self.ctx.settings, i, step)
        self.refresh()

    def remove_tile(self, i: int):
        bookmarks.remove(self.ctx.settings, i)
        self.refresh()
