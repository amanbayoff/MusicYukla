"""Pastdagi mini-pleer: qo'shiqni yuklamasdan tinglash (ichida ko'rinmaydigan YouTube sahifasi, ui/web.py)."""
from __future__ import annotations

import json
from dataclasses import asdict

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSlider, QVBoxLayout, QWidget

from app.errors import friendly
from app.i18n import t
from app.models import Track
from app.paths import append_log

from . import icons
from .images import ImageLoader
from .scale import px, set_icon
from .theme import C
from .widgets import ElideLabel, button, draw_image, label


def _fmt(ms: int) -> str:
    s = max(0, int(ms // 1000))
    return f"{s // 60}:{s % 60:02d}"


class Cover(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.url = ""
        self.setFixedSize(48, 48)
        ImageLoader.instance().loaded.connect(self._loaded)

    def set_size(self, n: int):
        self.setFixedSize(n, n)
        self.update()

    def set_url(self, url):
        self.url = url
        self.update()

    def _loaded(self, u):
        if u == self.url:
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        draw_image(p, QRectF(0, 0, self.width(), self.height()), ImageLoader.instance().get(self.url), 4)


class MiniPlayer(QFrame):
    playing_changed = Signal(str)  # video_id yoki ""
    engine_factory = None          # testlar uchun: soxta dvigatel (WebAudio o'rniga)
    artist_requested = Signal(str, str)
    user_play = Signal()           # foydalanuvchi musiqani yoqdi (YouTube bo'limidagi video to'xtatiladi)
    state_changed = Signal()       # o'ynash/pauza yoki qo'shiq o'zgardi (tray menyusi, mini-pleer oynasi)
    remote_changed = Signal(bool)  # pastki pleer YouTube Music bo'limini boshqaryapti (True) / o'z qo'shig'i
    PRELOAD_S = 30                 # qo'shiq tugashiga shuncha qolganda keyingisi tayyorlanadi

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setObjectName("Player")
        self.settings = settings
        self.queue: list[Track] = []
        self.current: Track | None = None
        self._req = 0
        self._seeking = False
        self._start = 0            # tiklangan qo'shiq: shu soniyadan boshlanadi
        self._preloaded = ""
        # YouTube Music bo'limi (BrowserPage music=True) o'ynasa - pastki pleer uni ko'rsatadi va boshqaradi
        self.remote = None
        self._rst: dict = {}

        self.cover = Cover()
        from .spinner import Spinner
        self.spin = Spinner(30, 3, self.cover)     # qo'shiq ochilayotganda / qayta ulanayotganda muqova ustida
        self.spin.move(9, 9)
        self.title = ElideLabel(t("player_idle"), "H3")
        self.sub = ElideLabel("", "Muted")
        self.btn_prev = button("", "Icon", "prev")
        self.btn_play = button("", "Icon", "play")
        set_icon(self.btn_play, 26)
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
        self.leftw = leftw
        self.left_lay = left

        ctr = QHBoxLayout()
        self.ctr_lay = ctr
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
        self.lay = lay
        lay.addWidget(leftw)
        lay.addLayout(ctr, 1)
        lay.addSpacing(10)
        lay.addWidget(self.vol_icon)
        lay.addWidget(self.vol)

        # "dvigatel": ko'rinmaydigan YouTube sahifasi (web.WebAudio), birinchi ijroda yaratiladi
        self.engine = None
        self._playing = False
        self._dur = 0
        self.btn_play.clicked.connect(self.toggle)
        self.btn_next.clicked.connect(self.next)
        self.btn_prev.clicked.connect(self.prev)
        self.pos.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.pos.sliderReleased.connect(self._seek)
        self.vol.valueChanged.connect(self._on_vol)
        self._update_buttons()

    def apply_scale(self):
        """Moslashuvchan oyna: muqova, kenglik va oraliqlar masshtab bilan; chap qism (nom) oyna torayganda
        qisqaradi (matn "…" bilan), boshqaruv tugmalari doim ko'rinadi."""
        cv = px(48)
        self.cover.set_size(cv)
        self.spin.set_size(px(30))
        self.spin.move((cv - self.spin.width()) // 2, (cv - self.spin.height()) // 2)
        self.lay.setContentsMargins(px(16), px(8), px(20), px(8))
        self.lay.setSpacing(px(16))
        self.left_lay.setSpacing(px(12))
        self.ctr_lay.setSpacing(px(4))
        self.vol.setFixedWidth(px(110))
        self._fit_left()

    def _fit_left(self):
        # chap qism: oyna kengligining ~26 % i (asosiy 340 px dan oshmaydi va 150 dan kam emas)
        w = self.width() or 1280
        self.leftw.setFixedWidth(max(px(150), min(px(340), int(w * 0.27))))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_left()

    login_hint = None   # MainWindow: YouTube hisobiga kirilmaganmi (xatoda maslahat ko'rsatiladi)

    def _engine(self):
        if self.engine is None:
            if self.engine_factory is not None:
                self.engine = self.engine_factory(self)
            else:
                from .web import WebAudio, available
                ok, err = available()
                if not ok:
                    raise RuntimeError(err)
                self.engine = WebAudio(self)
            self.engine.set_volume(self.vol.value() / 100)
            self.engine.state.connect(self._on_state)
            self.engine.ended.connect(self._on_ended)
            self.engine.failed.connect(self._on_failed)
        return self.engine

    # ---------------------------------------------------------------- API
    def play_track(self, tr: Track, queue: list[Track] | None = None, start: int = 0):
        self.detach_remote(pause=True)      # dasturning o'z pleeri qaytadan boshqaradi
        if queue is not None:
            self.queue = list(queue)
        self.current = tr
        self._start = 0
        self._req += 1
        self._playing = True               # tugma darhol "pauza" ko'rinadi; holat sahifadan keladi
        self._dur = 0
        self._preloaded = ""
        # YouTube Music bo'limi (BrowserPage music=True) o'ynasa - pastki pleer uni ko'rsatadi va boshqaradi
        self.remote = None
        self._rst: dict = {}
        self.title.setText(tr.title)
        self.sub.setText(t("player_loading"))
        self.spin.start()
        self.cover.set_url(tr.thumb)
        self.pos.setRange(0, 0)
        self.time.setText("0:00 / 0:00")
        self.playing_changed.emit(tr.video_id)
        try:
            eng = self._engine()
            eng.load(tr.video_id, start=start) if start else eng.load(tr.video_id)
        except Exception as e:  # WebEngine yo'q/ishga tushmadi
            self._playing = False
            self.spin.stop()
            self.sub.setText(t("player_err", e=friendly(e)))
        self._update_buttons()
        self.save_state()

    @property
    def is_playing(self) -> bool:
        if self.remote is not None:
            return bool(self._rst) and not self._rst.get("paused", True)
        return self._playing

    # ---------------------------------------------------------------- YouTube Music bo'limini boshqarish
    def attach_remote(self, page):
        """YouTube Music bo'limida qo'shiq boshlandi: o'z qo'shig'imiz pauza, pastki pleer o'sha sahifani
        ko'rsatadi (nom, ijrochi, muqova, vaqt) va tugmalari uni boshqaradi."""
        if self.remote is page:
            return
        if self.engine is not None and self._playing:
            self.engine.pause()
        self._playing = False
        self.spin.stop()
        if self.remote is not None:
            try:
                self.remote.music_state.disconnect(self._remote_state)
            except (RuntimeError, TypeError):
                pass
        self.remote = page
        self._rst = {}
        page.music_state.connect(self._remote_state)
        self.title.setText(t("player_ytm"))
        self.sub.setText("")
        self.pos.setRange(0, 0)
        self.remote_changed.emit(True)
        self._update_buttons()

    def detach_remote(self, pause: bool = False):
        if self.remote is None:
            return
        page, self.remote = self.remote, None
        try:
            page.music_state.disconnect(self._remote_state)
        except (RuntimeError, TypeError):
            pass
        if pause:
            page.music_cmd("pause")
        self._rst = {}
        if self.current is not None:          # o'z qo'shig'imiz (pauzada) qaytadan ko'rinadi
            self.title.setText(self.current.title)
            self.sub.setText(self.current.artist_text)
            self.cover.set_url(self.current.thumb)
            self.pos.setRange(0, max(0, self._dur))
            self.time.setText(f"{_fmt(self.pos.value() * 1000)} / {_fmt(self._dur * 1000)}")
        else:
            self.title.setText(t("player_idle"))
            self.sub.setText("")
            self.cover.set_url("")
            self.pos.setRange(0, 0)
            self.time.setText("0:00 / 0:00")
        self.remote_changed.emit(False)
        self._update_buttons()

    def _remote_state(self, st: dict):
        if self.remote is None:
            return
        old = self._rst
        self._rst = st
        title, artist = st.get("title") or t("player_ytm"), st.get("artist") or ""
        if self.title.text() != title:
            self.title.setText(title)
        if self.sub.text() != artist:
            self.sub.setText(artist)
        if st.get("art") and st.get("art") != self.cover.url:
            self.cover.set_url(st["art"])
        d, pos = int(float(st.get("d") or 0)), int(float(st.get("t") or 0))
        if d > 0 and self.pos.maximum() != d:
            self.pos.setRange(0, d)
        if not self._seeking:
            self.pos.setValue(pos)
        self.time.setText(f"{_fmt(pos * 1000)} / {_fmt(d * 1000)}")
        if (old.get("paused"), old.get("title"), old.get("artist")) != (st.get("paused"), st.get("title"),
                                                                         st.get("artist")):
            self._update_buttons()

    def display(self) -> tuple[str, str]:
        """Hozir ko'rsatilayotgan qo'shiq (nom, ijrochi) - tray va mini-pleer oynasi uchun."""
        if self.remote is not None:
            return (self._rst.get("title") or t("player_ytm"), self._rst.get("artist") or "")
        if self.current is not None:
            return self.current.title, self.current.artist_text
        return "", ""

    def has_media(self) -> bool:
        return self.remote is not None or self.current is not None

    def toggle(self):
        """Pleerdagi ▶/⏸ (shuningdek media tugmalar va tray menyusi)."""
        if self.remote is not None:
            if self.is_playing:
                self.remote.music_cmd("pause")
                self._rst = dict(self._rst, paused=True)
            else:
                self.remote.music_cmd("play")
                self._rst = dict(self._rst, paused=False)
                self.user_play.emit()
            self._update_buttons()
            return
        if not self.current:
            return
        if self._playing:
            self.pause()
        else:
            self.resume()
            self.user_play.emit()

    def resume(self):
        if self.remote is not None:
            if not self.is_playing:
                self.toggle()
            return
        if not self.current or self._playing:
            return
        if self.engine is None or not self.engine.vid:     # to'xtatilgan yoki tiklangan - qaytadan ochiladi
            self.play_track(self.current, start=self._start)
            return
        self.engine.play()
        self._playing = True
        self._update_buttons()

    def pause(self):
        """Pauza (tugma yoki tashqaridan: YouTube bo'limida video ovoz bilan o'ynasa)."""
        if self.remote is not None:
            if self.is_playing:
                self.toggle()
            return
        if self.engine is not None and self._playing:
            self.engine.pause()
            self.spin.stop()
            self._playing = False
            self._update_buttons()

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
        if self.remote is not None:
            self.remote.music_cmd("next")
            return
        nx = self._neighbour(1)
        if nx:
            self.play_track(nx)

    def prev(self):
        if self.remote is not None:
            self.remote.music_cmd("prev")
            return
        if self.engine is not None and self.pos.value() > 4:
            self.engine.seek(0)
            return
        pv = self._neighbour(-1)
        if pv:
            self.play_track(pv)

    def stop(self):
        if self.remote is not None:
            self.remote.music_cmd("stop")
            self._rst = dict(self._rst, paused=True)
            self._update_buttons()
            return
        if self.engine is not None:
            self.engine.stop()
        self.spin.stop()
        self._playing = False
        self._update_buttons()

    def release(self) -> bool:
        """Fonda uzoq pauzada: dvigatel sahifalari yopiladi (xotira bo'shaydi). ▶ bosilsa o'sha joydan ochiladi."""
        if self._playing or self.engine is None or not getattr(self.engine, "vid", ""):
            return False
        if self.current and self._dur:
            self._start = int(self.pos.value())
        rel = getattr(self.engine, "release", None)
        rel() if rel is not None else self.engine.stop()
        self.save_state()
        return True

    # ---------------------------------------------------------------- oxirgi qo'shiqni eslab qolish
    _TRACK_FIELDS = ("video_id", "title", "artists", "artist_ids", "album", "album_id", "thumb", "cover", "duration",
                     "is_video", "source")

    def _track_dict(self, tr: Track) -> dict:
        d = asdict(tr)
        return {k: d[k] for k in self._TRACK_FIELDS}

    def save_state(self):
        if not self.current:
            return
        pos = int(self.pos.value()) if self._dur else self._start
        q = self.queue[:300]
        self.settings.set("last_track", json.dumps({
            "track": self._track_dict(self.current), "pos": pos,
            "queue": [self._track_dict(x) for x in q]}, ensure_ascii=False))

    def restore_state(self) -> bool:
        """Dastur ochilganda: oxirgi qo'shiq pleerda turadi (o'zi yoqilmaydi), ▶ - o'sha joydan."""
        try:
            data = json.loads(self.settings.get("last_track") or "null")
            if not isinstance(data, dict):
                return False
            tr = Track(**data["track"])
            queue = [Track(**x) for x in data.get("queue") or []]
            pos = max(0, int(data.get("pos") or 0))
        except (ValueError, TypeError, KeyError):
            return False
        self.current, self.queue, self._start = tr, queue, pos
        self.title.setText(tr.title)
        self.sub.setText(tr.artist_text)
        self.cover.set_url(tr.thumb)
        self.time.setText(f"{_fmt(pos * 1000)} / {tr.duration or '0:00'}")
        self._playing = False
        self._update_buttons()
        return True

    # ---------------------------------------------------------------- hodisalar
    def _on_state(self, st: dict):
        if not self.current or self.remote is not None:
            return
        if st.get("net") or st.get("retry"):
            self.sub.setText(t("player_net") if st.get("net") else t("player_retry"))
            self.spin.start()
            return
        if st.get("ad") or (float(st.get("t") or 0) > 0 and not st.get("paused", True)) or not getattr(
                self.engine, "want", True):
            self.spin.stop()
        # dvigatel "o'ynashi kerak" desa (qayta yuklayapti, bufer) - tugma pauza ko'rinishida qoladi
        want = getattr(self.engine, "want", None)
        playing = bool(want) if want is not None else not st.get("paused", True)
        if playing != self._playing:
            self._playing = playing
            self._update_buttons()
        if st.get("ad"):
            self.sub.setText(t("player_ad"))
            return
        self.sub.setText(self.current.artist_text)
        d = int(st.get("d") or 0)
        if d != self._dur and d > 0:
            self._dur = d
            self.pos.setRange(0, d)
        pos = int(st.get("t") or 0)
        if not self._seeking:
            self.pos.setValue(pos)
        self.time.setText(f"{_fmt(pos * 1000)} / {_fmt(self._dur * 1000)}")
        # keyingi qo'shiq oldindan tayyorlanadi (qo'shiqlar orasida pauza bo'lmasin)
        nx = self._neighbour(1)
        if (nx is not None and self._dur and self._dur - pos < self.PRELOAD_S and playing
                and self._preloaded != nx.video_id and hasattr(self.engine, "preload")):
            self._preloaded = nx.video_id
            self.engine.preload(nx.video_id)

    def _on_ended(self):
        self._playing = False
        if self._neighbour(1) is not None:
            self.next()
        else:
            self.stop()
            self.pos.setValue(0)

    def _on_failed(self, why: str):
        append_log(f"music player failed: {why} | {self.current.video_id if self.current else ''}")
        self._playing = False
        self.spin.stop()
        msg = t("player_err", e=why)
        if self.login_hint is not None and self.login_hint():
            msg += " " + t("player_login_hint")     # hisobsiz YouTube "bot" deb gumon qilishi mumkin
        self.sub.setText(msg)
        self.sub.setToolTip(msg)
        self._update_buttons()
        # tuzalmadi - navbatda keyingisi bo'lsa, unga o'tiladi
        if self._neighbour(1) is not None:
            req = self._req
            QTimer.singleShot(1500, lambda: req == self._req and not self._playing and self.next())

    def _seek(self):
        self._seeking = False
        if self.remote is not None:
            self.remote.music_cmd("seek", self.pos.value())
            return
        if self.engine is not None:
            self.engine.seek(self.pos.value())

    def _on_vol(self, v):
        if self.remote is not None:
            self.remote.music_cmd("volume", v / 100)
        if self.engine is not None:
            self.engine.set_volume(v / 100)
        self.settings.set("volume", int(v))

    def _update_buttons(self):
        playing = self.is_playing
        self.btn_play.setProperty("icon_name", "pause" if playing else "play")
        self.btn_play.setIcon(icons.icon("pause" if playing else "play", C["text"], 26))
        self.btn_next.setEnabled(self.remote is not None or self._neighbour(1) is not None)
        self.btn_prev.setEnabled(self.remote is not None or self.current is not None)
        self.state_changed.emit()

    def refresh_theme(self):
        self._update_buttons()
