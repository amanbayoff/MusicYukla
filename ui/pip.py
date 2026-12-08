"""Tasvir ichida tasvir (PiP): YouTube videosi kichik, doim ustida turadigan ramkasiz oynada.

Qt WebEngine HTML PiP API'sini ishonchli qo'llamaydi - o'z oynamiz: ichida o'sha profil (kirish umumiy) bilan
QWebEngineView, YouTube embed sahifasi (Referer bilan; video joylashtirishga ruxsat bermasa - oddiy video sahifasi,
video butun oynaga yoyiladi). Oyna sudraladi (tepa panel), o'ng pastki burchakdan kattalashtiriladi, 16:9 saqlanadi.
Yopilganda closed(video_id, soniya, qaytish) - sahifadagi video o'sha joyga o'tkaziladi.
"""
from __future__ import annotations

import json

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizeGrip, QVBoxLayout, QWidget

from app.i18n import t
from app.paths import append_log

from .titlebar import start_move
from .widgets import ElideLabel, button

MARGIN = 16

# har soniyada: joriy vaqt va xato (embed taqiqlangan bo'lsa .ytp-error ko'rinadi)
_POLL_JS = r"""(function(fit){
var v=document.querySelector('video');
if(fit&&!document.getElementById('yp-pip-css')&&document.documentElement){
 var s=document.createElement('style'); s.id='yp-pip-css';
 s.textContent='video{position:fixed!important;left:0!important;top:0!important;width:100vw!important;'+
  'height:100vh!important;z-index:2147483647!important;background:#000!important;object-fit:contain!important}'+
  'html,body{overflow:hidden!important}';
 (document.head||document.documentElement).appendChild(s)}
var er=document.querySelector('.ytp-error');
return JSON.stringify({t:v?(v.currentTime||0):-1, err:!!(er&&er.offsetParent)});
})(%s)"""


class _Bar(QWidget):
    """Tepa panel: sudrash (oyna joyini o'zgartirish)."""

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and start_move(self):
            e.accept()
            return
        super().mousePressEvent(e)


class PipWindow(QFrame):
    closed = Signal(str, float, bool)    # video_id, soniya, "sahifaga qaytish" bosildimi
    media_started = Signal()

    RATIO = 16 / 9

    def __init__(self):
        super().__init__(None)
        self.setObjectName("PipWindow")
        self.setWindowTitle("YuklaPro")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(240)
        self.vid = ""
        self.sec = 0.0
        self._fallback = False
        self._fitting = False
        self._closing = False
        self.bar = _Bar()
        self.bar.setObjectName("PipBar")
        self.bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bl = QHBoxLayout(self.bar)
        bl.setContentsMargins(10, 2, 2, 2)
        bl.setSpacing(2)
        self.title = ElideLabel("", "Small")
        self.btn_back = button("", "Icon", "win_max", t("pip_back"))
        self.btn_close = button("", "Icon", "close", t("pip_close"))
        bl.addWidget(self.title, 1)
        bl.addWidget(self.btn_back)
        bl.addWidget(self.btn_close)
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from .web import _page_class, _settings, profile
        self.view = QWebEngineView(self)
        page = _page_class()(profile(), self.view)
        _settings(page)
        self.view.setPage(page)
        page.media_play.connect(self.media_started.emit)
        page.loadFinished.connect(lambda _ok: self._poll())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        lay.addWidget(self.bar)
        lay.addWidget(self.view, 1)
        self.grip = QSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self.btn_back.clicked.connect(lambda: self._finish(True))
        self.btn_close.clicked.connect(lambda: self._finish(False))
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._poll)

    # ------------------------------------------------------------------ API
    def open_video(self, vid: str, sec: float, title: str = "", screen=None):
        from PySide6.QtWebEngineCore import QWebEngineHttpRequest
        from .web import EMBED_URL
        self.vid, self.sec, self._fallback = vid, float(sec or 0), False
        self.title.setText(title)
        req = QWebEngineHttpRequest(QUrl(EMBED_URL.format(id=vid, t=int(self.sec))))
        # embed pleer Referer'siz ishlamaydi ("Error 153")
        req.setHeader(QByteArray(b"Referer"), QByteArray(b"https://www.youtube.com/"))
        self.view.page().load(req)
        if not self.isVisible():
            self.resize(480, self._height_for(480))
            self._place(screen)
        self.show()
        self.raise_()
        self.timer.start()

    def pause(self):
        self.view.page().runJavaScript("var v=document.querySelector('video'); if(v){v.pause()}")

    def shutdown(self):
        """Dastur yopilmoqda: signalsiz yopiladi."""
        self._closing = True
        self.timer.stop()
        self.view.setUrl(QUrl("about:blank"))
        self.hide()
        self.deleteLater()

    # ------------------------------------------------------------------ ichki
    def _place(self, screen=None):
        scr = screen or self.screen() or QGuiApplication.primaryScreen()
        if scr is None:
            return
        g = scr.availableGeometry()
        self.move(g.right() - self.width() - MARGIN + 1, g.bottom() - self.height() - MARGIN + 1)

    def _height_for(self, w: int) -> int:
        return int((w - 2) / self.RATIO) + self.bar.sizeHint().height() + 2

    def _poll(self):
        if self._closing or not self.vid:
            return
        self.view.page().runJavaScript(_POLL_JS % ("true" if self._fallback else "false"), 0, self._got)

    def _got(self, raw):
        try:
            st = json.loads(raw) if isinstance(raw, str) and raw else {}
        except ValueError:
            return
        if float(st.get("t", -1)) >= 0:
            self.sec = float(st["t"])
        if st.get("err") and not self._fallback:
            # video joylashtirishga ruxsat bermagan: oddiy video sahifasi, video butun oynaga
            from .web import WATCH_URL
            append_log(f"pip: embed refused for {self.vid} -> watch page")
            self._fallback = True
            self.view.setUrl(QUrl(WATCH_URL.format(id=self.vid) + f"&t={int(self.sec)}s"))

    def _finish(self, back: bool):
        if self._closing:
            return
        self.timer.stop()
        vid, sec = self.vid, self.sec
        self.vid = ""
        self.view.setUrl(QUrl("about:blank"))
        self.hide()
        if vid:
            self.closed.emit(vid, sec, back)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.grip.move(self.width() - self.grip.width(), self.height() - self.grip.height())
        self.grip.raise_()
        if not self._fitting:            # 16:9 saqlanadi (kenglik bo'yicha)
            h = self._height_for(self.width())
            if abs(self.height() - h) > 2:
                self._fitting = True
                self.resize(self.width(), h)
                self._fitting = False

    def closeEvent(self, e):
        # Alt+F4: oddiy yopish kabi (sahifadagi video o'sha joyga o'tadi)
        if not self._closing and self.vid:
            self._finish(False)
        super().closeEvent(e)
