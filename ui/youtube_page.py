"""YouTube bo'limi: qidiruv setkasi (dublikatsiz) va video ko'rish sahifasi."""
from __future__ import annotations

import datetime
import os

from shiboken6 import isValid
from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QMenu, QSlider, QStackedLayout,
                               QVBoxLayout, QWidget)

from app import media
from app.errors import friendly, needs_login
from app.i18n import t
from app.media import fmt_count, time_ago
from app import stream_proxy
from app.paths import append_log, cache_dir

from . import icons
from .async_util import run_async
from .format_picker import FormatPicker, preset_menu
from .pages import ScrollPage
from .theme import C
from .track_list import ActionBar, TrackModel
from .video_grid import VideoPanel, VideoRowDelegate, VideoRowView
from .widgets import ask_cache, button, label

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    HAVE_MM = True
except Exception:  # pragma: no cover
    HAVE_MM = False
    QVideoWidget = QWidget

CHIP_QUERIES = ["o'zbek musiqa {y}", "yangi klip {y}", "podkast o'zbek", "kulgu prikol", "vlog o'zbek",
                "sport futbol", "o'yinlar gameplay", "ta'lim dars"]


class MediaActionBar(ActionBar):
    """ActionBar + format tanlash (video sifati / audio formati)."""

    def __init__(self, settings, parent=None):
        super().__init__(settings, parent)
        self.picker = FormatPicker(settings, compact=True)
        self.opts.layout().insertWidget(0, self.picker)
        self.cb_force.hide()


class YouTubePage(ScrollPage):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, with_actions=False, parent=parent)
        self.actions = MediaActionBar(ctx.settings)
        self.layout().addWidget(self.actions)
        self._req = 0
        self.query = ""
        self.n = 40

        chips = QHBoxLayout()
        chips.setSpacing(10)
        self.cgroup = QButtonGroup(self)
        for i in range(len(CHIP_QUERIES)):
            b = button(t(f"yt_chip_{i}"), "Chip")
            b.setCheckable(True)
            self.cgroup.addButton(b, i)
            chips.addWidget(b)
        chips.addStretch(1)
        self.lay.addLayout(chips)
        self.h1 = label(t("nav_youtube"), "H1")
        self.sub = label("", "Muted")
        hl = QVBoxLayout()
        hl.setSpacing(2)
        hl.addWidget(self.h1)
        hl.addWidget(self.sub)
        self.lay.addLayout(hl)
        self.lay.addLayout(self.status_row())
        self.panel = VideoPanel(ctx)
        self.panel.play_requested.connect(ctx.play)
        self.panel.download_with.connect(self._download_preset)
        self.actions.attach(self.panel)
        self.lay.addWidget(self.panel)
        self.btn_more = button(t("yt_more"))
        self.btn_more.hide()
        self.lay.addWidget(self.btn_more, 0, Qt.AlignmentFlag.AlignHCenter)
        self.lay.addStretch(1)

        self.cgroup.idClicked.connect(self._chip)
        self.btn_more.clicked.connect(self._more)
        self.btn_retry.clicked.connect(lambda: self.search(self.query, self.n))
        self.actions.download.connect(self._download)
        self.loaded_once = False

    def ensure_loaded(self):
        if not self.loaded_once:
            self.loaded_once = True
            i = int(self.ctx.settings.get("yt_chip"))
            b = self.cgroup.button(i) or self.cgroup.button(0)
            b.setChecked(True)
            self._chip(self.cgroup.id(b))

    def _chip(self, i):
        self.ctx.settings.set("yt_chip", int(i))
        q = CHIP_QUERIES[i].format(y=datetime.date.today().year)
        self.search(q, 40, title=t(f"yt_chip_{i}"))

    def _more(self):
        self.search(self.query, self.n + 40, keep_scroll=True)

    def search(self, query: str, n: int = 40, title: str | None = None, keep_scroll: bool = False):
        query = (query or "").strip()
        if not query:
            return
        self.loaded_once = True
        if title is None:
            for b in self.cgroup.buttons():
                b.setChecked(False)
        self.query, self.n = query, n
        self._req += 1
        req = self._req
        self.h1.setText(title or f"“{query}”")
        self.show_loading(t("searching"))
        self.btn_more.setEnabled(False)
        if not keep_scroll:
            self.panel.set_tracks([])
            self.scroll.verticalScrollBar().setValue(0)
        run_async(media.yt_search, query, n,
                  on_done=lambda r, q=req, k=keep_scroll: self._loaded(q, r, k),
                  on_error=lambda e, q=req: self._failed(q, e))

    def _loaded(self, req, items, keep_scroll):
        if req != self._req:
            return
        checked = {m.base for m in self.panel.model.all if m.checked}
        items, removed = media.dedupe_videos(items)
        for m in items:
            m.checked = m.base in checked
        bar = self.scroll.verticalScrollBar()
        pos = bar.value()
        self.panel.set_tracks(items)
        if keep_scroll:
            bar.setValue(pos)
        txt = t("yt_count", n=len(items))
        if removed:
            txt += " · " + t("yt_dups", n=removed)
        self.sub.setText(txt)
        if items:
            self.hide_status()
        else:
            self.show_loading(t("nothing_found"))
        self.btn_more.setVisible(bool(items) and self.n < 200)
        self.btn_more.setEnabled(True)

    def _failed(self, req, err):
        if req == self._req:
            self.show_error(friendly(err))
            self.btn_more.setEnabled(True)

    def _download(self, items, zip_, num, force):
        self._enqueue(items, self.actions.picker.options(), zip_, num, force)

    def _download_preset(self, items, opts):
        self._enqueue(items, opts, False, False, False)

    def _enqueue(self, items, opts, zip_, num, force):
        jobs = [media.with_opts(m, opts) for m in items]
        name = jobs[0].uploader if len(jobs) == 1 and jobs[0].uploader else ("YouTube - " + (self.h1.text().strip("“”") or "video"))
        self.ctx.download(jobs, name, zip_, num, force)


# ====================================================================== video pleer
class VideoSurface(QVideoWidget):
    toggle_play = Signal()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.setFullScreen(False)
        elif e.key() == Qt.Key.Key_F:
            self.setFullScreen(not self.isFullScreen())
        elif e.key() == Qt.Key.Key_Space:
            self.toggle_play.emit()
        else:
            super().keyPressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.setFullScreen(not self.isFullScreen())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self.isFullScreen():
            self.toggle_play.emit()
        super().mousePressEvent(e)


class VideoPlayer(QFrame):
    ended = Signal()
    next_requested = Signal()
    info_loaded = Signal(dict)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setStyleSheet("VideoPlayer { background: #000; border-radius: 12px; }")
        self.settings = settings
        self._req = 0
        self._url = ""
        self._fallback = False
        self._fallback_busy = False  # zaxira (kesh) yuklanmoqda: shu payt xato ko'rsatilmaydi
        self.surface = VideoSurface()
        self.surface.setStyleSheet("background: #000;")
        self.msg = label("", None, wrap=True)
        self.msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.msg.setStyleSheet("color: #fff; font-size: 15px; background: #000;")
        self.stackw = QWidget()
        self.stack = QStackedLayout(self.stackw)
        self.stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.stack.addWidget(self.msg)
        self.stack.addWidget(self.surface)
        self.btn_play = button("", "Icon", "play")
        self.btn_next = button("", "Icon", "next")
        self.pos = QSlider(Qt.Orientation.Horizontal)
        self.time = label("0:00 / 0:00", "Small")
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(settings.get("volume")))
        self.vol.setFixedWidth(90)
        self.btn_full = button("", "Icon", "fullscreen", tooltip=t("fullscreen"))
        ctr = QHBoxLayout()
        ctr.setContentsMargins(8, 4, 8, 6)
        ctr.addWidget(self.btn_play)
        ctr.addWidget(self.btn_next)
        ctr.addWidget(self.pos, 1)
        ctr.addWidget(self.time)
        ctr.addSpacing(6)
        ctr.addWidget(self.vol)
        ctr.addWidget(self.btn_full)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.stackw, 1)
        lay.addLayout(ctr)
        self.player = None
        if HAVE_MM:
            self.audio = QAudioOutput(self)
            self.audio.setVolume(self.vol.value() / 100)
            self.player = QMediaPlayer(self)
            self.player.setAudioOutput(self.audio)
            self.player.setVideoOutput(self.surface)
            self.player.positionChanged.connect(self._on_pos)
            self.player.durationChanged.connect(lambda d: self.pos.setRange(0, max(0, d)))
            self.player.playbackStateChanged.connect(self._update_icon)
            self.player.mediaStatusChanged.connect(self._on_status)
            self.player.errorOccurred.connect(self._on_error)
        self.btn_play.clicked.connect(self.toggle)
        self.surface.toggle_play.connect(self.toggle)
        self.btn_next.clicked.connect(self.next_requested)
        self.btn_full.clicked.connect(lambda: self.surface.setFullScreen(True))
        self.pos.sliderReleased.connect(lambda: self.player and self.player.setPosition(self.pos.value()))
        self.vol.valueChanged.connect(self._vol)
        for b in (self.btn_play, self.btn_next, self.btn_full):
            b.setIcon(icons.icon(b.property("icon_name"), "#ffffff", 22))
        self.time.setStyleSheet("color: #ddd;")

    def heightForWidth(self, w):
        return int(w * 9 / 16) + 50

    def hasHeightForWidth(self):
        return True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        h = int(self.width() * 9 / 16) + 50
        if self.minimumHeight() != h:
            self.setFixedHeight(h)

    def _close_ask(self):
        box = getattr(self, "ask_box", None)
        if box is not None and isValid(box) and box.isVisible():
            box.reject()
        self.ask_box = None

    def load(self, url: str):
        self._close_ask()
        self._url = url
        self._title = ""
        self._autoplay = True   # sahifadan chiqilsa (pause) o'chadi: kechikkan yuklash fonda o'ynamasin
        self._fallback = False
        self._fallback_busy = False
        self._req += 1
        req = self._req
        if self.player:
            self.player.stop()
        self._show_msg(t("video_loading"))
        if not self.player:
            self._show_msg(t("video_err", e="QtMultimedia"))
            return
        run_async(media.stream_video, url,
                  on_done=lambda info, r=req: self._got(r, info),
                  on_error=lambda e, r=req: self._err(r, e))

    def _show_msg(self, text):
        self.msg.setText(text)
        self.stack.setCurrentWidget(self.msg)
        self.msg.raise_()

    def _got(self, req, info):
        if not isValid(self) or req != self._req:
            return
        self.info_loaded.emit(info)
        self._title = info.get("title") or ""
        if not info.get("url"):
            self._media_failed("no stream url")
            return
        self.stack.setCurrentWidget(self.surface)
        self.msg.lower()
        # keshga yuklamasdan: ichki oqim serveri orqali (kerakli sarlavhalar bilan, darhol boshlanadi)
        self.player.setSource(QUrl(stream_proxy.wrap(info)))
        if getattr(self, "_autoplay", True):
            self.player.play()

    def _err(self, req, e):
        if isValid(self) and req == self._req:
            self._fallback_busy = False
            self._show_msg(t("video_err", e=friendly(e)))
            if needs_login(e) and hasattr(self.ctx, "offer_login"):
                self.ctx.offer_login("")

    def _fallback_local(self):
        """Oxirgi chora: videoni vaqtinchalik keshga yuklab, o'sha fayldan ko'rsatish."""
        if not self._url:
            return False
        self._fallback = True
        self._fallback_busy = True
        self._req += 1
        req = self._req
        self._show_msg(t("cache_loading"))
        run_async(media.fetch_preview, self._url, os.path.join(cache_dir(), "video_preview"),
                  on_done=lambda p, r=req: self._play_file(r, p),
                  on_error=lambda e, r=req: self._err(r, e))
        return True

    def _play_file(self, req, path):
        if not isValid(self) or req != self._req:
            return
        self._fallback_busy = False
        self.stack.setCurrentWidget(self.surface)
        self.msg.lower()
        self.player.setSource(QUrl.fromLocalFile(path))
        if getattr(self, "_autoplay", True):
            self.player.play()

    def toggle(self):
        if not self.player:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self._autoplay = True
            self.player.play()

    def pause(self):
        self._autoplay = False
        self._close_ask()                      # sahifadan chiqildi: savol ham yopiladi
        if self.player and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()

    def stop(self):
        self._close_ask()
        self._req += 1
        if self.player:
            self.player.stop()

    def _on_pos(self, ms):
        if not self.pos.isSliderDown():
            self.pos.setValue(ms)
        self.time.setText(f"{media.fmt_duration(ms // 1000) or '0:00'} / "
                          f"{media.fmt_duration(self.player.duration() // 1000) or '0:00'}")

    def _vol(self, v):
        if self.player:
            self.audio.setVolume(v / 100)
        self.settings.set("volume", int(v))

    def _update_icon(self, *_):
        playing = self.player and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.btn_play.setIcon(icons.icon("pause" if playing else "play", "#ffffff", 22))

    def _on_status(self, st):
        if st == QMediaPlayer.MediaStatus.EndOfMedia:
            self.ended.emit()
        elif st == QMediaPlayer.MediaStatus.InvalidMedia:
            self._media_failed("media")

    def _on_error(self, err, msg=""):
        if err != QMediaPlayer.Error.NoError:
            self._media_failed(msg or str(err))

    def _media_failed(self, why: str):
        """Oqim ochilmadi. Sozlama bo'yicha: keshga yuklashni so'rash (standart), so'ramasdan yuklash yoki faqat xato.
        InvalidMedia va errorOccurred bitta xato uchun ikkalasi keladi: ikkinchisi savol/zaxira paytida jim."""
        if self._fallback_busy:
            return
        if self._fallback:                     # zaxira ham bo'ldi yoki rad etildi
            self._show_msg(t("video_err", e=why))
            return
        self._fallback = True
        append_log(f"video stream failed: {why} | proxy: {'; '.join(stream_proxy.recent_errors())} | {self._url}")
        mode = self.settings.get("stream_fallback")
        if mode == "always" and self._fallback_local():
            return
        self._show_msg(t("video_err", e=why))
        if mode != "ask" or not getattr(self, "_autoplay", True) or not self._url:
            return
        self._fallback_busy = True
        req = self._req

        def yes():
            if isValid(self) and req == self._req:
                self._fallback_local()

        def no():
            if isValid(self) and req == self._req:
                self._fallback_busy = False

        self.ask_box = ask_cache(self.window(), self.settings, self._title, why, yes, no)


class WatchPage(ScrollPage):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, with_actions=False, parent=parent)
        self.current: media.Media | None = None
        self.queue: list = []
        self.lay.setContentsMargins(28, 10, 28, 28)
        self.btn_back = button(t("back"), "Link", "back")
        self.btn_back.clicked.connect(ctx.go_back)
        self.lay.addWidget(self.btn_back, 0, Qt.AlignmentFlag.AlignLeft)

        self.video = VideoPlayer(ctx.settings)
        self.title = label("", "H2", wrap=True)
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.avatar = label()
        self.avatar.setFixedSize(40, 40)
        self.channel = label("", "H3")
        self.channel_sub = label("", "Small")
        ch = QVBoxLayout()
        ch.setSpacing(0)
        ch.addWidget(self.channel)
        ch.addWidget(self.channel_sub)
        self.btn_dl = button(t("download_btn"), "Primary", "download")
        self.btn_copy = button(t("copy_link"), None, "copy")
        self.btn_open = button(t("open_browser"))
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.avatar)
        row.addLayout(ch)
        row.addStretch(1)
        row.addWidget(self.btn_dl)
        row.addWidget(self.btn_copy)
        row.addWidget(self.btn_open)
        self.info_card = QFrame()
        self.info_card.setObjectName("Card")
        ic = QVBoxLayout(self.info_card)
        ic.setContentsMargins(14, 12, 14, 12)
        self.stats = label("", "H3")
        self.desc = label("", None, wrap=True)
        self.desc.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.btn_desc = button(t("show_more"), "Link")
        ic.addWidget(self.stats)
        ic.addWidget(self.desc)
        ic.addWidget(self.btn_desc, 0, Qt.AlignmentFlag.AlignLeft)

        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(self.video)
        left.addWidget(self.title)
        left.addLayout(row)
        left.addWidget(self.info_card)
        left.addStretch(1)

        self.next_model = TrackModel(self)
        self.next_view = VideoRowView()
        self.next_delegate = VideoRowDelegate(self.next_view, ctx)
        self.next_view.setItemDelegate(self.next_delegate)
        self.next_view.setModel(self.next_model)
        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(label(t("up_next"), "H3"))
        right.addWidget(self.next_view)
        right.addStretch(1)
        rightw = QWidget()
        rightw.setLayout(right)
        rightw.setFixedWidth(410)
        self.rightw = rightw

        cols = QHBoxLayout()
        cols.setSpacing(24)
        cols.addLayout(left, 1)
        cols.addWidget(rightw, 0, Qt.AlignmentFlag.AlignTop)
        self.lay.addLayout(cols)

        self._desc_full = ""
        self._desc_open = False
        self.btn_desc.clicked.connect(self._toggle_desc)
        self.btn_copy.clicked.connect(self._copy)
        self.btn_open.clicked.connect(lambda: self.current and _open(self.current.url))
        self.btn_dl.clicked.connect(self._dl_menu)
        self.next_delegate.open.connect(lambda m: self.play(m, self.queue))
        self.video.ended.connect(self.play_next)
        self.video.next_requested.connect(self.play_next)
        self.video.info_loaded.connect(self._info)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.rightw.setVisible(self.width() > 1050)

    def play(self, m, queue=None):
        if queue is not None:
            self.queue = [x for x in queue if getattr(x, "kind", "video") != "image"]
        self.current = m
        self.title.setText(m.title)
        self.channel.setText(m.uploader or m.extractor)
        self.channel_sub.setText(m.extractor.capitalize() if m.extractor else "")
        self._avatar(m.uploader)
        self.stats.setText(" · ".join(x for x in (m.views, time_ago(m.timestamp)) if x))
        self._set_desc("")
        self.next_model.set_tracks([x for x in self.queue if x.base != m.base][:40])
        self.scroll.verticalScrollBar().setValue(0)
        self.video.load(m.url)

    def _avatar(self, name):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainter, QPixmap
        from .video_grid import draw_avatar
        pm = QPixmap(80, 80)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_avatar(p, QRectF(0, 0, 40, 40), name or "?")
        p.end()
        self.avatar.setPixmap(pm)

    def _info(self, info):
        if not self.current:
            return
        parts = []
        if info.get("view_count"):
            parts.append(t("views_n", n=fmt_count(info["view_count"])))
        ts = info.get("timestamp")
        if not ts and info.get("upload_date"):
            try:
                ts = int(datetime.datetime.strptime(info["upload_date"], "%Y%m%d").timestamp())
            except ValueError:
                ts = 0
        if ts:
            parts.append(time_ago(ts))
        if info.get("like_count"):
            parts.append(t("likes", n=fmt_count(info["like_count"])))
        if parts:
            self.stats.setText(" · ".join(parts))
        if info.get("title"):
            self.title.setText(info["title"])
        if info.get("channel_follower_count"):
            self.channel_sub.setText(t("subscribers", n=fmt_count(info["channel_follower_count"])))
        self._set_desc(info.get("description") or "")

    def _set_desc(self, text):
        self._desc_full = text
        self._desc_open = False
        self._render_desc()

    def _render_desc(self):
        lines = self._desc_full.splitlines()
        long_ = len(lines) > 3 or len(self._desc_full) > 300
        shown = self._desc_full if (self._desc_open or not long_) else "\n".join(lines[:3])[:300] + "…"
        self.desc.setText(shown)
        self.desc.setVisible(bool(self._desc_full))
        self.btn_desc.setVisible(long_)
        self.btn_desc.setText(t("show_less") if self._desc_open else t("show_more"))

    def _toggle_desc(self):
        self._desc_open = not self._desc_open
        self._render_desc()

    def _copy(self):
        if self.current:
            QGuiApplication.clipboard().setText(self.current.url)
            self.ctx.toast(t("link_copied"))

    def _dl_menu(self):
        if not self.current:
            return
        m = QMenu(self)
        preset_menu(m, self._download)
        m.exec(self.btn_dl.mapToGlobal(self.btn_dl.rect().bottomLeft()))

    def _download(self, opts):
        job = media.with_opts(self.current, opts)
        self.ctx.download([job], self.current.uploader or "YouTube", False, False, False)

    def play_next(self):
        if not self.current or not self.queue:
            return
        bases = [x.base for x in self.queue]
        try:
            i = bases.index(self.current.base)
        except ValueError:
            i = -1
        if i + 1 < len(self.queue):
            self.play(self.queue[i + 1])

    def pause(self):
        self.video.pause()

    def stop(self):
        self.video.stop()

    def refresh_theme(self):
        pass


def _open(url):
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl(url))


__all__ = ["YouTubePage", "WatchPage", "MediaActionBar", "QSize", "C"]
