"""YouTube uslubidagi video kartalar setkasi va "Keyingi videolar" ro'yxati."""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QListView, QMenu, QStyle,
                               QStyledItemDelegate, QToolTip, QVBoxLayout, QWidget)

from app.i18n import t
from app.media import Media, fmt_count, time_ago
from app.models import ST_DONE, ST_ERR, ST_RUN, ST_WAIT

from . import icons
from .format_picker import preset_menu
from .images import ImageLoader
from .theme import C, qc
from .track_list import TrackModel, TrackRole
from .widgets import button, draw_image, label

AVATAR_COLORS = ["#e53935", "#8e24aa", "#3949ab", "#00897b", "#f4511e", "#6d4c41", "#1e88e5", "#43a047"]


def wrap_lines(fm: QFontMetrics, text: str, width: int, max_lines: int = 2) -> list[str]:
    words = (text or "").split()
    lines, cur, i = [], "", 0
    while i < len(words):
        cand = (cur + " " + words[i]).strip()
        if fm.horizontalAdvance(cand) <= width or not cur:
            cur, i = cand, i + 1
        else:
            lines.append(cur)
            cur = ""
            if len(lines) == max_lines - 1:
                cur, i = " ".join(words[i:]), len(words)
    if cur:
        lines.append(cur)
    return [fm.elidedText(x, Qt.TextElideMode.ElideRight, width) for x in lines[:max_lines]]


def draw_pill(p: QPainter, rect: QRectF, text: str, font: QFont):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 175))
    p.drawRoundedRect(rect, 6, 6)
    p.setPen(QColor("white"))
    p.setFont(font)
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def draw_avatar(p: QPainter, rect: QRectF, name: str):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(AVATAR_COLORS[sum(map(ord, name or "?")) % len(AVATAR_COLORS)]))
    p.drawEllipse(rect)
    f = QFont()
    f.setPixelSize(int(rect.height() * 0.45))
    f.setWeight(QFont.Weight.Bold)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, (name or "?").strip()[:1].upper())


class VideoCardDelegate(QStyledItemDelegate):
    open = Signal(object)
    toggled = Signal(int)
    download = Signal(object, object)   # media, opts|None
    menu = Signal(object, QPoint)

    TEXT_H = 104

    def __init__(self, view, ctx):
        super().__init__(view)
        self.view = view
        self.ctx = ctx
        self.f_title = QFont()
        self.f_title.setPixelSize(15)
        self.f_title.setWeight(QFont.Weight.DemiBold)
        self.f_sub = QFont()
        self.f_sub.setPixelSize(13)
        self.f_pill = QFont()
        self.f_pill.setPixelSize(12)
        self.f_pill.setWeight(QFont.Weight.DemiBold)

    def sizeHint(self, option, index):
        return self.view.gridSize()

    def regions(self, rect: QRect) -> dict:
        r = rect.adjusted(8, 8, -8, -8)
        th = int(r.width() * 9 / 16)
        thumb = QRect(r.x(), r.y(), r.width(), th)
        return {
            "thumb": thumb,
            "check": QRect(thumb.x() + 10, thumb.y() + 10, 26, 26),
            "dl": QRect(thumb.right() - 46, thumb.y() + 10, 36, 36),
            "avatar": QRect(r.x(), thumb.bottom() + 12, 36, 36),
            "text": QRect(r.x() + 48, thumb.bottom() + 10, r.width() - 48 - 30, self.TEXT_H - 14),
            "more": QRect(r.right() - 28, thumb.bottom() + 8, 30, 30),
        }

    def paint(self, p: QPainter, option, index):
        m: Media = index.data(TrackRole)
        if m is None:
            return
        rg = self.regions(option.rect)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        thumb = QRectF(rg["thumb"])
        draw_image(p, thumb, ImageLoader.instance().get(m.thumb), 12, placeholder="▶")
        if m.checked:
            p.setPen(QPen(qc("accent"), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(thumb.adjusted(1.5, 1.5, -1.5, -1.5), 12, 12)
        # ko'rishlar va davomiylik
        if m.view_count:
            txt = "▷ " + fmt_count(m.view_count)
            fm = QFontMetrics(self.f_pill)
            w = fm.horizontalAdvance(txt) + 16
            draw_pill(p, QRectF(thumb.left() + 8, thumb.bottom() - 30, w, 22), txt, self.f_pill)
        if m.duration:
            fm = QFontMetrics(self.f_pill)
            w = fm.horizontalAdvance(m.duration) + 14
            draw_pill(p, QRectF(thumb.right() - 8 - w, thumb.bottom() - 30, w, 22), m.duration, self.f_pill)
        # yuklash holati
        st = self.ctx.state(m.video_id)
        if st and st[0] in (ST_RUN, ST_WAIT):
            prog = st[1] if st[0] == ST_RUN else 0.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 90))
            p.drawRect(QRectF(thumb.left() + 6, thumb.bottom() - 4, thumb.width() - 12, 3))
            p.setBrush(qc("accent"))
            p.drawRect(QRectF(thumb.left() + 6, thumb.bottom() - 4, (thumb.width() - 12) * max(0.03, prog), 3))
        done = (st and st[0] == ST_DONE) or self.ctx.is_downloaded(m)
        err = st and st[0] == ST_ERR
        # checkbox (hover yoki belgilangan bo'lsa)
        if hover or m.checked or done or err:
            cb = QRectF(rg["check"])
            if hover or m.checked:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc("accent") if m.checked else QColor(0, 0, 0, 150))
                p.drawRoundedRect(cb, 6, 6)
                if m.checked:
                    p.drawPixmap(cb.adjusted(3, 3, -3, -3).toRect(), icons.pixmap("check", "#ffffff", 20))
                else:
                    p.setPen(QPen(QColor("white"), 1.6))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(cb.adjusted(5, 5, -5, -5), 3, 3)
        if hover:
            d = QRectF(rg["dl"])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawEllipse(d)
            p.drawPixmap(d.adjusted(8, 8, -8, -8).toRect(), icons.pixmap("download", "#ffffff", 20))
        if done or err:
            txt = "✓" if done and not err else "!"
            r = QRectF(rg["dl"].left() - (44 if hover else 0), rg["dl"].top(), 36, 36)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("ok") if txt == "✓" else qc("err"))
            p.drawEllipse(r.adjusted(4, 4, -4, -4))
            p.setPen(QColor("white"))
            f = QFont(self.f_pill)
            f.setPixelSize(15)
            p.setFont(f)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)
        # avatar, matn
        draw_avatar(p, QRectF(rg["avatar"]), m.uploader)
        tr = rg["text"]
        fm = QFontMetrics(self.f_title)
        lines = wrap_lines(fm, m.title, tr.width(), 2)
        p.setFont(self.f_title)
        p.setPen(qc("text"))
        y = tr.top()
        for ln in lines:
            p.drawText(QRect(tr.left(), y, tr.width(), 21), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ln)
            y += 21
        p.setFont(self.f_sub)
        p.setPen(qc("text2"))
        fs = QFontMetrics(self.f_sub)
        sub = "  ".join(x for x in (m.uploader, time_ago(m.timestamp)) if x)
        p.drawText(QRect(tr.left(), y + 4, tr.width(), 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fs.elidedText(sub, Qt.TextElideMode.ElideRight, tr.width()))
        if st and st[0] == ST_RUN:
            p.setPen(qc("text"))
            p.drawText(QRect(tr.left(), y + 24, tr.width(), 18), Qt.AlignmentFlag.AlignLeft,
                       f"{t('st_run')} {int(st[1] * 100)}%")
        elif err:
            p.setPen(qc("err"))
            p.drawText(QRect(tr.left(), y + 24, tr.width(), 18), Qt.AlignmentFlag.AlignLeft,
                       fs.elidedText("⚠ " + (st[2] or t("st_error")), Qt.TextElideMode.ElideRight, tr.width()))
        mp = self.view.viewport().mapFromGlobal(QCursor.pos())
        mr = rg["more"]
        if hover and mr.contains(mp):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("chip_hover"))
            p.drawEllipse(QRectF(mr))
        p.drawPixmap(mr.adjusted(5, 5, -5, -5), icons.pixmap("more", C["text"], 20))
        p.restore()

    def editorEvent(self, event, model, option, index):
        et = event.type()
        if et not in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            return False
        m: Media = index.data(TrackRole)
        pos = event.position().toPoint()
        rg = self.regions(option.rect)
        if et != QEvent.Type.MouseButtonRelease:
            return True
        if event.button() == Qt.MouseButton.RightButton:
            self.menu.emit(m, self.view.viewport().mapToGlobal(pos))
        elif rg["check"].contains(pos):
            self.toggled.emit(index.row())
        elif rg["dl"].contains(pos):
            self.download.emit(m, None)
        elif rg["more"].contains(pos):
            self.menu.emit(m, self.view.viewport().mapToGlobal(rg["more"].bottomLeft()))
        elif event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.toggled.emit(index.row())
        else:
            self.open.emit(m)
        return True

    def helpEvent(self, event, view, option, index):
        m: Media = index.data(TrackRole)
        if m is None:
            return False
        rg = self.regions(option.rect)
        pos = event.pos()
        tip = ""
        if rg["check"].contains(pos):
            tip = t("m_select")
        elif rg["dl"].contains(pos):
            tip = t("m_download")
        elif rg["thumb"].contains(pos) or rg["text"].contains(pos):
            tip = m.title
            st = self.ctx.state(m.video_id)
            if st and st[2]:
                tip += "\n" + st[2]
        if tip:
            QToolTip.showText(event.globalPos(), tip, view)
            return True
        return False


class VideoGridView(QListView):
    MIN_CARD = 300

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSpacing(0)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setGridSize(QSize(320, 300))

    def setModel(self, model):
        super().setModel(model)
        model.modelReset.connect(self._fit)
        self._fit()

    def _fit(self, *_):
        w = max(320, self.width())
        cols = max(1, w // self.MIN_CARD)
        cw = w // cols
        ch = int((cw - 16) * 9 / 16) + 16 + VideoCardDelegate.TEXT_H
        if self.gridSize() != QSize(cw, ch):
            self.setGridSize(QSize(cw, ch))
        n = self.model().rowCount() if self.model() else 0
        self.setFixedHeight(max(1, math.ceil(n / cols) * ch + 4))
        self.doItemsLayout()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self._fit()

    def wheelEvent(self, e):
        e.ignore()

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        self.viewport().update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.viewport().update()


class VideoPanel(QWidget):
    """Setka + yuqori panel. TrackPanel bilan bir xil signallar (ActionBar ga ulanadi)."""

    play_requested = Signal(object, list)
    download_requested = Signal(list, object)
    download_with = Signal(list, object)      # media ro'yxati, opts (preset)
    artist_requested = Signal(str, str)
    selection_changed = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.model = TrackModel(self)
        self.view = VideoGridView(self)
        self.delegate = VideoCardDelegate(self.view, ctx)
        self.view.setItemDelegate(self.delegate)
        self.view.setModel(self.model)
        self.btn_all = button(t("select_all"), icon_name="check")
        self.btn_none = button(t("select_none"))
        self.info = label("", "Muted")
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.btn_all)
        top.addWidget(self.btn_none)
        top.addStretch(1)
        top.addWidget(self.info)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addLayout(top)
        lay.addWidget(self.view)
        self.btn_all.clicked.connect(lambda: self.model.set_all_checked(True))
        self.btn_none.clicked.connect(lambda: self.model.set_all_checked(False))
        self.model.selection_changed.connect(self.selection_changed)
        self.delegate.toggled.connect(self.model.toggle)
        self.delegate.open.connect(lambda m: self.play_requested.emit(m, list(self.model.rows)))
        self.delegate.download.connect(lambda m, o: self.download_requested.emit([m], None))
        self.delegate.menu.connect(self._menu)

    def set_tracks(self, items):
        self.model.set_tracks(items)

    def _menu(self, m: Media, pos: QPoint):
        from PySide6.QtGui import QGuiApplication
        menu = QMenu(self)
        sub = menu.addMenu(icons.icon("download", C["text"], 18), t("download_btn"))
        preset_menu(sub, lambda o: self.download_with.emit([m], o))
        menu.addAction(icons.icon("play", C["text"], 18), t("m_play"),
                       lambda: self.play_requested.emit(m, list(self.model.rows)))
        menu.addAction(icons.icon("check", C["text"], 18), t("m_select"), lambda: self._toggle(m))
        menu.addSeparator()
        menu.addAction(icons.icon("copy", C["text"], 18), t("copy_link"),
                       lambda: QGuiApplication.clipboard().setText(m.url))
        menu.addAction(t("open_browser"), lambda: _open(m.url))
        menu.exec(pos)

    def _toggle(self, m):
        rows = self.model._index.get(m.video_id, [])
        if rows:
            self.model.toggle(rows[0])


def _open(url):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl(url))


# ---------------------------------------------------------------- Keyingi videolar (ro'yxat)
class VideoRowDelegate(QStyledItemDelegate):
    open = Signal(object)
    ROW_H = 104

    def __init__(self, view, ctx):
        super().__init__(view)
        self.ctx = ctx
        self.f_title = QFont()
        self.f_title.setPixelSize(14)
        self.f_title.setWeight(QFont.Weight.DemiBold)
        self.f_sub = QFont()
        self.f_sub.setPixelSize(12)
        self.f_pill = QFont()
        self.f_pill.setPixelSize(11)
        self.f_pill.setWeight(QFont.Weight.DemiBold)

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), self.ROW_H)

    def paint(self, p, option, index):
        m: Media = index.data(TrackRole)
        if m is None:
            return
        r = option.rect.adjusted(0, 4, 0, -4)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        playing = self.ctx.watching_id() == m.base
        if option.state & QStyle.StateFlag.State_MouseOver or playing:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("hover") if not playing else qc("sel"))
            p.drawRoundedRect(QRectF(option.rect.adjusted(-4, 0, 4, 0)), 8, 8)
        tw = 168
        thumb = QRectF(r.left(), r.top(), tw, tw * 9 / 16)
        draw_image(p, thumb, ImageLoader.instance().get(m.thumb), 8, placeholder="▶")
        if m.duration:
            fm = QFontMetrics(self.f_pill)
            w = fm.horizontalAdvance(m.duration) + 10
            draw_pill(p, QRectF(thumb.right() - 4 - w, thumb.bottom() - 22, w, 18), m.duration, self.f_pill)
        x = int(thumb.right()) + 10
        width = r.right() - x
        fm = QFontMetrics(self.f_title)
        p.setFont(self.f_title)
        p.setPen(qc("accent") if playing else qc("text"))
        y = r.top()
        for ln in wrap_lines(fm, m.title, width, 2):
            p.drawText(QRect(x, y, width, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ln)
            y += 20
        p.setFont(self.f_sub)
        p.setPen(qc("text2"))
        fs = QFontMetrics(self.f_sub)
        p.drawText(QRect(x, y + 2, width, 17), Qt.AlignmentFlag.AlignLeft,
                   fs.elidedText(m.uploader, Qt.TextElideMode.ElideRight, width))
        p.drawText(QRect(x, y + 19, width, 17), Qt.AlignmentFlag.AlignLeft,
                   fs.elidedText(" · ".join(x2 for x2 in (m.views, time_ago(m.timestamp)) if x2),
                                 Qt.TextElideMode.ElideRight, width))
        p.restore()

    def editorEvent(self, event, model, option, index):
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self.open.emit(index.data(TrackRole))
            return True
        return event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)


class VideoRowView(QListView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def setModel(self, model):
        super().setModel(model)
        model.modelReset.connect(self._fit)
        self._fit()

    def _fit(self, *_):
        n = self.model().rowCount() if self.model() else 0
        self.setFixedHeight(max(1, n * VideoRowDelegate.ROW_H + 4))

    def wheelEvent(self, e):
        e.ignore()
