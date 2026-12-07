"""Pastdagi mini-pleer: qo'shiqni yuklamasdan tinglash (ichida ko'rinmaydigan YouTube sahifasi, ui/web.py)."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSlider, QVBoxLayout, QWidget

from app.errors import friendly
from app.i18n import t
from app.models import Track
from app.paths import append_log

from . import icons
from .images import ImageLoader
from .theme import C
from .widgets import button, draw_image, label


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
    engine_factory = None          # testlar uchun: soxta dvigatel (WebAudio o'rniga)
    artist_requested = Signal(str, str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setObjectName("Player")
        self.settings = settings
        self.queue: list[Track] = []
        self.current: Track | None = None
        self._req = 0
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
    def play_track(self, tr: Track, queue: list[Track] | None = None):
        if queue is not None:
            self.queue = list(queue)
        self.current = tr
        self._req += 1
        self._playing = False
        self._dur = 0
        self.title.setText(tr.title)
        self.sub.setText(t("player_loading"))
        self.cover.set_url(tr.thumb)
        self.pos.setRange(0, 0)
        self.time.setText("0:00 / 0:00")
        self.playing_changed.emit(tr.video_id)
        try:
            self._engine().load(tr.video_id)
        except Exception as e:  # WebEngine yo'q/ishga tushmadi
            self.sub.setText(t("player_err", e=friendly(e)))
        self._update_buttons()

    def toggle(self):
        if not self.current or self.engine is None:
            return
        if self._playing:
            self.engine.pause()
            self._playing = False
        else:
            if not self.engine.vid:              # to'xtatilgan (sahifa bo'shatilgan) - qaytadan
                self.play_track(self.current)
                return
            self.engine.play()
            self._playing = True
        self._update_buttons()

    def pause(self):
        """Tashqaridan (YouTube bo'limida video ovozi chiqsa)."""
        if self.engine is not None and self._playing:
            self.engine.pause()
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
        nx = self._neighbour(1)
        if nx:
            self.play_track(nx)

    def prev(self):
        if self.engine is not None and self.pos.value() > 4:
            self.engine.seek(0)
            return
        pv = self._neighbour(-1)
        if pv:
            self.play_track(pv)

    def stop(self):
        if self.engine is not None:
            self.engine.stop()
        self._playing = False
        self._update_buttons()

    # ---------------------------------------------------------------- hodisalar
    def _on_state(self, st: dict):
        if not self.current:
            return
        playing = not st.get("paused", True)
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
        self.sub.setText(t("player_err", e=why))
        self._update_buttons()

    def _seek(self):
        self._seeking = False
        if self.engine is not None:
            self.engine.seek(self.pos.value())

    def _on_vol(self, v):
        if self.engine is not None:
            self.engine.set_volume(v / 100)
        self.settings.set("volume", int(v))

    def _update_buttons(self):
        playing = self._playing
        self.btn_play.setProperty("icon_name", "pause" if playing else "play")
        self.btn_play.setIcon(icons.icon("pause" if playing else "play", C["text"], 26))
        self.btn_next.setEnabled(self._neighbour(1) is not None)
        self.btn_prev.setEnabled(self.current is not None)

    def refresh_theme(self):
        self._update_buttons()
