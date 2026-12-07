"""Pastdagi mini-pleer: qo'shiqni yuklamasdan oqimda tinglash."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QPainter
from shiboken6 import isValid
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSlider, QVBoxLayout, QWidget

from app.errors import friendly
from app.i18n import t
from app.models import Track
from app import stream_proxy
from app.paths import append_log, cache_dir

from . import icons
from .async_util import run_async
from .images import ImageLoader
from .theme import C
from .widgets import ask_cache, button, draw_image, label

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAVE_MM = True
except Exception:  # pragma: no cover
    HAVE_MM = False


def _fmt(ms: int) -> str:
    s = max(0, int(ms // 1000))
    return f"{s // 60}:{s % 60:02d}"


class Cover(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.url = ""
        self.setFixedSize(48, 48)
        ImageLoader.instance().loaded.connect(self._loaded)

    def set_url(self, url):
        self.url = url
        self.update()

    def _loaded(self, u):
        if u == self.url:
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        draw_image(p, QRectF(0, 0, 48, 48), ImageLoader.instance().get(self.url), 4)


class MiniPlayer(QFrame):
    playing_changed = Signal(str)  # video_id yoki ""
    artist_requested = Signal(str, str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setObjectName("Player")
        self.settings = settings
        self.queue: list[Track] = []
        self.current: Track | None = None
        self._req = 0
        self._fallback_tried = False
        self._fallback_busy = False  # zaxira (kesh) yuklanmoqda: shu payt xato ko'rsatilmaydi
        self._seeking = False

        self.cover = Cover()
        self.title = label(t("player_idle"), "H3")
        self.sub = label("", "Muted")
        self.btn_prev = button("", "Icon", "prev")
        self.btn_play = button("", "Icon", "play")
        self.btn_play.setIconSize(QSize(26, 26))
        self.btn_next = button("", "Icon", "next")
        self.pos = QSlider(Qt.Orientation.Horizontal)
        self.pos.setRange(0, 0)
        self.time = label("0:00 / 0:00", "Small")
        self.vol_icon = button("", "Icon", "volume")
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(settings.get("volume")))
        self.vol.setFixedWidth(110)

        info = QVBoxLayout()
        info.setSpacing(0)
        info.addWidget(self.title)
        info.addWidget(self.sub)
        left = QHBoxLayout()
        left.setSpacing(12)
        left.addWidget(self.cover)
        left.addLayout(info)
        leftw = QWidget()
        leftw.setLayout(left)
        leftw.setFixedWidth(340)

        ctr = QHBoxLayout()
        ctr.setSpacing(4)
        ctr.addWidget(self.btn_prev)
        ctr.addWidget(self.btn_play)
        ctr.addWidget(self.btn_next)
        ctr.addSpacing(12)
        ctr.addWidget(self.pos, 1)
        ctr.addSpacing(8)
        ctr.addWidget(self.time)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 20, 8)
        lay.setSpacing(16)
        lay.addWidget(leftw)
        lay.addLayout(ctr, 1)
        lay.addSpacing(10)
        lay.addWidget(self.vol_icon)
        lay.addWidget(self.vol)

        self.player = None
        if HAVE_MM:
            self.audio = QAudioOutput(self)
            self.audio.setVolume(self.vol.value() / 100)
            self.player = QMediaPlayer(self)
            self.player.setAudioOutput(self.audio)
            self.player.positionChanged.connect(self._on_pos)
            self.player.durationChanged.connect(self._on_dur)
            self.player.playbackStateChanged.connect(self._on_state)
            self.player.mediaStatusChanged.connect(self._on_status)
            self.player.errorOccurred.connect(self._on_error)
        self.btn_play.clicked.connect(self.toggle)
        self.btn_next.clicked.connect(self.next)
        self.btn_prev.clicked.connect(self.prev)
        self.pos.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.pos.sliderReleased.connect(self._seek)
        self.vol.valueChanged.connect(self._on_vol)
        self._update_buttons()

    # ---------------------------------------------------------------- API
    def play_track(self, tr: Track, queue: list[Track] | None = None):
        if queue is not None:
            self.queue = list(queue)
        self._close_ask()
        self.current = tr
        self._fallback_tried = False
        self._fallback_busy = False
        self._req += 1
        req = self._req
        self.title.setText(tr.title)
        self.sub.setText(t("player_loading"))
        self.cover.set_url(tr.thumb)
        if self.player:
            self.player.stop()
        self.playing_changed.emit(tr.video_id)
        self._update_buttons()
        if not self.player:
            self.sub.setText(t("player_err", e="QtMultimedia"))
            return
        from app.downloader import stream_info
        run_async(stream_info, tr.video_id,
                  on_done=lambda info, r=req: self._got_stream(r, info),
                  on_error=lambda e, r=req: self._stream_failed(r, e))

    def _got_stream(self, req, info):
        if not isValid(self) or req != self._req or not info.get("url"):
            return
        self.sub.setText(self.current.artist_text if self.current else "")
        self.player.setSource(QUrl(stream_proxy.wrap(info)))
        self.player.play()

    def _close_ask(self):
        box = getattr(self, "ask_box", None)
        if box is not None and isValid(box) and box.isVisible():
            box.reject()
        self.ask_box = None

    def _stream_failed(self, req, err):
        # oyna qayta qurilgan (til/mavzu) - eski pleer o'chirilgan, kechikkan javob e'tiborsiz
        if not isValid(self) or req != self._req:
            return
        self._fallback_busy = False
        self.sub.setText(t("player_err", e=friendly(err)))

    def _fallback_local(self):
        """Oxirgi chora: audio vaqtinchalik keshga yuklanib, o'sha joydan ijro etiladi."""
        if not self.current:
            return False
        self._fallback_tried = True
        self._fallback_busy = True
        self._req += 1
        req = self._req
        vid = self.current.video_id
        self.sub.setText(t("cache_loading"))
        folder = os.path.join(cache_dir(), "preview")
        os.makedirs(folder, exist_ok=True)
        for f in os.listdir(folder):  # eski fayllar
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass

        def job():
            from app.downloader import fetch_audio
            return fetch_audio(vid, folder)[0]

        def done(path, r=req):
            if not isValid(self) or r != self._req:
                return
            self._fallback_busy = False
            self.sub.setText(self.current.artist_text if self.current else "")
            self.player.setSource(QUrl.fromLocalFile(path))
            self.player.play()

        run_async(job, on_done=done, on_error=lambda e, r=req: self._stream_failed(r, e))
        return True

    def toggle(self):
        if not self.player or not self.current:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _neighbour(self, step):
        if not self.current or not self.queue:
            return None
        ids = [x.video_id for x in self.queue]
        try:
            i = ids.index(self.current.video_id)
        except ValueError:
            return self.queue[0]
        j = i + step
        return self.queue[j] if 0 <= j < len(self.queue) else None

    def next(self):
        nx = self._neighbour(1)
        if nx:
            self.play_track(nx)

    def prev(self):
        if self.player and self.player.position() > 4000:
            self.player.setPosition(0)
            return
        pv = self._neighbour(-1)
        if pv:
            self.play_track(pv)

    def stop(self):
        self._close_ask()
        if self.player:
            self.player.stop()

    # ---------------------------------------------------------------- hodisalar
    def _on_pos(self, ms):
        if not self._seeking:
            self.pos.setValue(ms)
        self.time.setText(f"{_fmt(ms)} / {_fmt(self.player.duration())}")

    def _on_dur(self, ms):
        self.pos.setRange(0, max(0, ms))

    def _seek(self):
        self._seeking = False
        if self.player:
            self.player.setPosition(self.pos.value())

    def _on_vol(self, v):
        if self.player:
            self.audio.setVolume(v / 100)
        self.settings.set("volume", int(v))

    def _on_state(self, *_):
        self._update_buttons()

    def _on_status(self, st):
        if st == QMediaPlayer.MediaStatus.EndOfMedia:
            self.next()
        elif st == QMediaPlayer.MediaStatus.InvalidMedia:
            self._media_failed("media")

    def _on_error(self, err, msg=""):
        if err != QMediaPlayer.Error.NoError:
            self._media_failed(msg or str(err))

    def _media_failed(self, why: str):
        """To'g'ridan-to'g'ri oqim ochilmadi. QMediaPlayer bitta xato uchun ham mediaStatusChanged(InvalidMedia),
        ham errorOccurred yuboradi: birinchisi zaxirani boshlaydi, ikkinchisi esa zaxira yuklanayotganda
        "Не удалось воспроизвести" deb yozib qo'yardi. Endi zaxira ishlayotgan paytda xato ko'rsatilmaydi."""
        if self._fallback_busy:
            return
        if self._fallback_tried or not self.current:
            self.sub.setText(t("player_err", e=why))
            return
        self._fallback_tried = True
        append_log(f"audio stream failed: {why} | proxy: {'; '.join(stream_proxy.recent_errors())} | "
                   f"{self.current.video_id}")
        mode = self.settings.get("stream_fallback")
        if mode == "always" and self._fallback_local():
            return
        self.sub.setText(t("player_err", e=why))
        if mode != "ask":
            return
        self._fallback_busy = True
        req = self._req

        def yes():
            if isValid(self) and req == self._req:
                self._fallback_local()

        def no():
            if isValid(self) and req == self._req:
                self._fallback_busy = False

        self.ask_box = ask_cache(self.window(), self.settings, self.current.title, why, yes, no)

    def _update_buttons(self):
        playing = bool(self.player) and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.btn_play.setProperty("icon_name", "pause" if playing else "play")
        self.btn_play.setIcon(icons.icon("pause" if playing else "play", C["text"], 26))
        self.btn_next.setEnabled(self._neighbour(1) is not None)
        self.btn_prev.setEnabled(self.current is not None)

    def refresh_theme(self):
        self._update_buttons()
