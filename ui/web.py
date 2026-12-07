"""Ichki brauzer (Qt WebEngine, ichida Chromium): "YouTube" bo'limi va musiqa pleeri.

Dasturning o'z pleeri (QtMultimedia) YouTube oqimlarini Windows'da ocha olmasdi ("Не удалось воспроизвести медиа"),
endi video ham, musiqa ham YouTube'ning o'z sahifasida, xuddi Chrome'dagidek ijro etiladi.
- WebEngine faqat kerak bo'lganda yuklanadi (dastur ochilishi sekinlashmaydi).
- Bitta umumiy profil: kukilar `paths.web_dir()`, HTTP kesh `paths.web_cache_dir()` (hajmi cheklangan).
- Musiqa pleeri: ko'rinmaydigan bitta sahifa (WebAudio), tugmalar uni JavaScript orqali boshqaradi.
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote_plus, urlparse

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QMenu, QStackedLayout, QVBoxLayout, QWidget

from app import media
from app.errors import friendly
from app.i18n import t
from app.paths import web_cache_dir, web_dir

from .async_util import run_async
from .format_picker import preset_menu
from .widgets import button, label

HOME_URL = "https://www.youtube.com/"
WATCH_URL = "https://www.youtube.com/watch?v={id}"
CACHE_MB = 300
_YT_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")

_profile = None


def available() -> tuple[bool, str]:
    try:
        from PySide6 import QtWebEngineCore, QtWebEngineWidgets  # noqa: F401
        return True, ""
    except Exception as e:  # pragma: no cover - paket yo'q/buzilgan
        return False, str(e)


def profile():
    """Umumiy brauzer profili (dastur yopilguncha bitta; oyna qayta qurilsa ham saqlanadi)."""
    global _profile
    if _profile is None:
        import os
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtWebEngineCore import QWebEngineProfile
        os.makedirs(web_dir(), exist_ok=True)
        os.makedirs(web_cache_dir(), exist_ok=True)
        p = QWebEngineProfile("YuklaPro", QCoreApplication.instance())
        p.setPersistentStoragePath(web_dir())
        p.setCachePath(web_cache_dir())
        p.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
        p.setHttpCacheMaximumSize(CACHE_MB * 1024 * 1024)
        p.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        # "QtWebEngine/6.x" belgisi bo'lsa ba'zi saytlar (Google) eski/noma'lum brauzer deb biladi
        p.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", p.httpUserAgent()))
        _profile = p
    return _profile


def profile_alive():
    return _profile


def _settings(page):
    from PySide6.QtWebEngineCore import QWebEngineSettings as S
    st = page.settings()
    st.setAttribute(S.WebAttribute.PlaybackRequiresUserGesture, False)
    st.setAttribute(S.WebAttribute.FullScreenSupportEnabled, True)
    st.setAttribute(S.WebAttribute.PluginsEnabled, False)
    st.setAttribute(S.WebAttribute.PdfViewerEnabled, False)


def video_id(url: str) -> str:
    """YouTube video sahifasi bo'lsa - uning id si."""
    try:
        u = urlparse(url)
    except ValueError:
        return ""
    host = (u.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in _YT_HOSTS):
        return ""
    if host.endswith("youtu.be"):
        return u.path.strip("/").split("/")[0]
    m = re.search(r"(?:^|&)v=([\w-]{6,})", u.query or "")
    if m:
        return m.group(1)
    m = re.match(r"^/(?:shorts|live|embed)/([\w-]{6,})", u.path or "")
    return m.group(1) if m else ""


def downloadable(url: str) -> bool:
    """"Yuklab olish" tugmasi: YouTube'da faqat video/pleylist sahifasi, boshqa saytlarda har qanday sahifa."""
    if not url.startswith(("http://", "https://")):
        return False
    host = (urlparse(url).hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in _YT_HOSTS):
        return bool(video_id(url)) or "list=" in url
    return True


def to_url(text: str) -> str:
    """Manzil satri: havola bo'lsa o'sha, aks holda YouTube'da qidiruv."""
    s = text.strip()
    if not s:
        return HOME_URL
    if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        return s
    if " " not in s and re.match(r"^[\w-]+(\.[\w-]+)+(/.*)?$", s):
        return "https://" + s
    return "https://www.youtube.com/results?search_query=" + quote_plus(s)


# ====================================================================== "YouTube" bo'limi
class BrowserPage(QWidget):
    """YouTube (va boshqa saytlar) dastur ichida: tepada boshqaruv paneli va "Yuklab olish"."""
    audible = Signal(bool)          # sahifadan ovoz chiqyaptimi (musiqa pleerini to'xtatish uchun)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.view = None
        self._pending = HOME_URL
        self._fs = False
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)
        self.btn_back = button("", "Icon", "left", t("web_back"))
        self.btn_fwd = button("", "Icon", "right", t("web_forward"))
        self.btn_reload = button("", "Icon", "reload", t("web_reload"))
        self.btn_home = button("", "Icon", "home", t("web_home"))
        self.address = QLineEdit()
        self.address.setPlaceholderText(t("web_address_ph"))
        self.address.setClearButtonEnabled(True)
        self.btn_dl = button(t("web_download"), "Primary", "download")
        self.dl_menu = QMenu(self)
        preset_menu(self.dl_menu, self._download)
        self.dl_menu.addSeparator()
        self.dl_menu.addAction(t("web_more_options"), self._to_links)
        self.btn_dl.setMenu(self.dl_menu)
        for w in (self.btn_back, self.btn_fwd, self.btn_reload, self.btn_home):
            bar.addWidget(w)
        bar.addWidget(self.address, 1)
        bar.addWidget(self.btn_dl)
        self.msg = label(t("loading"), "Muted", wrap=True)
        self.body = QWidget()
        self.stack = QStackedLayout(self.body)
        self.stack.addWidget(self.msg)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(8)
        lay.addLayout(bar)
        lay.addWidget(self.body, 1)
        self.btn_back.clicked.connect(lambda: self.view and self.view.back())
        self.btn_fwd.clicked.connect(lambda: self.view and self.view.forward())
        self.btn_reload.clicked.connect(lambda: self.view and self.view.reload())
        self.btn_home.clicked.connect(lambda: self.open(HOME_URL))
        self.address.returnPressed.connect(lambda: self.open(to_url(self.address.text())))
        self._nav_state()

    # ------------------------------------------------------------------ API
    def ensure_loaded(self):
        """Birinchi ochilganda: WebEngine shu payt yuklanadi (dastur ochilishini sekinlashtirmaydi)."""
        if self.view is not None:
            return True
        ok, err = available()
        if not ok:
            self.msg.setText(t("web_unavailable", e=err))
            return False
        from PySide6.QtWebEngineCore import QWebEnginePage
        from PySide6.QtWebEngineWidgets import QWebEngineView

        class View(QWebEngineView):
            def createWindow(self, _type):      # yangi oyna/yorliq so'ralsa - shu oynaning o'zida
                return self

        self.view = View(self.body)
        page = QWebEnginePage(profile(), self.view)
        _settings(page)
        self.view.setPage(page)
        page.fullScreenRequested.connect(self._fullscreen)
        page.recentlyAudibleChanged.connect(self.audible.emit)
        self.view.urlChanged.connect(self._url_changed)
        self.view.loadFinished.connect(lambda _ok: self._nav_state())
        self.stack.addWidget(self.view)
        self.stack.setCurrentWidget(self.view)
        self.view.setUrl(QUrl(self._pending))
        return True

    def open(self, url: str):
        self._pending = url          # sahifa hali ochilmagan bo'lsa ham "Yuklab olish" shu manzil bilan ishlaydi
        if self.ensure_loaded():
            self.view.setUrl(QUrl(url))
        self.address.setText(url)
        self._nav_state()

    def search(self, q: str):
        self.open(to_url(q) if not media.find_urls(q) else media.find_urls(q)[0])

    def url(self) -> str:
        if self.view is None or self._pending:
            return self._pending
        return self.view.url().toString()

    def pause(self):
        """Sahifadagi video/audio to'xtatiladi (boshqa bo'limga o'tilganda yoki musiqa yoqilganda)."""
        if self.view is not None:
            self.view.page().runJavaScript(
                "document.querySelectorAll('video,audio').forEach(function(m){try{m.pause()}catch(e){}});")

    def shutdown(self):
        if self.view is not None:
            self.view.setUrl(QUrl("about:blank"))

    # ------------------------------------------------------------------ ichki
    def _url_changed(self, qurl):
        u = qurl.toString()
        self._pending = ""
        if not self.address.hasFocus():
            self.address.setText(u if u != "about:blank" else "")
        self._nav_state()

    def _nav_state(self):
        v = self.view
        self.btn_back.setEnabled(bool(v) and v.history().canGoBack())
        self.btn_fwd.setEnabled(bool(v) and v.history().canGoForward())
        self.btn_reload.setEnabled(bool(v))
        self.btn_dl.setEnabled(downloadable(self.url()))

    def _fullscreen(self, req):
        req.accept()
        win = self.window()
        if req.toggleOn():
            self._fs_max = win.isMaximized()
            self._fs = True
            self.ctx.set_immersive(True)
            win.showFullScreen()
        else:
            self._fs = False
            self.ctx.set_immersive(False)
            win.showMaximized() if getattr(self, "_fs_max", False) else win.showNormal()

    def _download(self, opts: dict):
        url = self.url()
        if not downloadable(url):
            self.ctx.toast(t("web_dl_no_video"), error=True)
            return
        vid = video_id(url)
        if vid and "list=" not in url:
            url = WATCH_URL.format(id=vid)      # ortiqcha parametrlarsiz (t=, pp= ...)
        self.ctx.toast(t("web_analyzing"))

        def done(res):
            items = res.get("items") or []
            if not items:
                self.ctx.toast(t("web_dl_no_video"), error=True)
                return
            jobs = [media.with_opts(m, opts) for m in items]
            name = res.get("title") if res.get("playlist") else (jobs[0].uploader or "YouTube")
            self.ctx.download(jobs, name or "YouTube", False, False, False)

        run_async(media.analyze, url, on_done=done,
                  on_error=lambda e: self.ctx.toast(t("web_dl_err", e=friendly(e)), error=True))

    def _to_links(self):
        self.ctx.open_links(self.url())


# ====================================================================== musiqa pleeri
# YouTube sahifasidagi pleerni kuzatish va boshqarish. Har 0.5 s: holat, reklama ("O'tkazib yuborish" bosiladi),
# "Ko'rishni davom ettirasizmi?" oynasi, ovoz balandligi va eng past video sifati (tarmoq/protsessor tejaladi).
_POLL_JS = """(function(vol){
var p=document.getElementById('movie_player'); var v=document.querySelector('video');
var c=document.querySelector('yt-confirm-dialog-renderer #confirm-button, ytd-popup-container #confirm-button');
if(c&&c.offsetParent){try{c.click()}catch(e){}}
if(!v) return '';
var ad=!!(p&&p.classList&&p.classList.contains('ad-showing'));
if(ad){var s=document.querySelector('.ytp-skip-ad-button,.ytp-ad-skip-button,.ytp-ad-skip-button-modern');
 if(s&&s.offsetParent){try{s.click()}catch(e){}}}
if(p&&p.setPlaybackQualityRange&&!window.__ypq){try{p.setPlaybackQualityRange('tiny','tiny');window.__ypq=1}catch(e){}}
if(vol>=0&&Math.abs(v.volume-vol)>0.01){v.volume=vol}
if(v.muted&&!ad){v.muted=false}
var er=document.querySelector('.ytp-error');
return JSON.stringify({t:v.currentTime||0,d:v.duration||0,paused:v.paused,ended:v.ended,ad:ad,
 err:(er&&er.offsetParent)?(er.innerText||'error').trim().split('\\n')[0]:''});
})(%s)"""


class WebAudio(QObject):
    """Musiqa pleerining "dvigateli": ko'rinmaydigan bitta YouTube sahifasi (Chrome'dagidek ijro)."""
    state = Signal(dict)       # {t, d (soniya), paused, ended, ad, err}
    ended = Signal()
    failed = Signal(str)

    POLL_MS = 500

    def __init__(self, parent=None):
        super().__init__(parent)
        self.page = None
        self.vid = ""
        self.volume = 1.0
        self._busy = 0
        self._last: dict = {}
        self._ended_sent = False
        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(self._poll)

    def _ensure(self):
        if self.page is None:
            from PySide6.QtWebEngineCore import QWebEnginePage
            self.page = QWebEnginePage(profile(), self)
            _settings(self.page)
            self.page.loadFinished.connect(self._loaded)
        return self.page

    def load(self, vid: str, url: str | None = None):
        self.vid = vid
        self._last = {}
        self._ended_sent = False
        self._busy = 0
        self._ensure().setUrl(QUrl(url or WATCH_URL.format(id=vid)))
        self.timer.start()

    def _loaded(self, ok: bool):
        if not ok and self.vid and self.page.url().toString() != "about:blank":
            self.failed.emit(t("web_load_failed"))

    def _js(self, code: str):
        if self.page is not None:
            self.page.runJavaScript(code)

    def play(self):
        self._js("var v=document.querySelector('video'); if(v){v.play()}")
        self.timer.start()

    def pause(self):
        self._js("var v=document.querySelector('video'); if(v){v.pause()}")

    def seek(self, sec: float):
        self._js(f"var v=document.querySelector('video'); if(v){{v.currentTime={float(sec):.2f}}}")

    def set_volume(self, v: float):
        self.volume = max(0.0, min(1.0, v))
        self._js(f"var v=document.querySelector('video'); if(v){{v.volume={self.volume:.2f}}}")

    def stop(self):
        """Sahifa bo'shatiladi (xotira va tarmoq ishlatilmaydi)."""
        self.timer.stop()
        self.vid = ""
        self._last = {}
        if self.page is not None:
            self.page.setUrl(QUrl("about:blank"))

    @property
    def playing(self) -> bool:
        return bool(self._last) and not self._last.get("paused", True)

    def _poll(self):
        import time
        if self.page is None:
            return
        if self._busy and time.monotonic() - self._busy < 3:   # javob kutilmoqda (sahifa almashsa kelmasligi mumkin)
            return
        # YouTube o'zi boshqa videoga o'tib ketsa (avtoijro) - bizniki tugagan hisoblanadi
        cur = video_id(self.page.url().toString())
        if self.vid and cur and cur != self.vid:
            self.pause()
            self._finish()
            return
        self._busy = time.monotonic()
        self.page.runJavaScript(_POLL_JS % f"{self.volume:.3f}", 0, self._got)

    def _got(self, raw):
        # PySide6 runJavaScript JS obyektlarini Python'ga o'tkazmaydi ('' keladi) - JSON satr qilib olinadi
        self._busy = 0
        if not raw or not self.vid:
            return
        try:
            st = json.loads(raw)
        except (TypeError, ValueError):
            return
        if not isinstance(st, dict):
            return
        self._last = st
        self.state.emit(st)
        if st.get("err"):
            self.timer.stop()
            self.failed.emit(str(st["err"]))
        elif st.get("ended") and not st.get("ad"):
            self._finish()

    def _finish(self):
        if not self._ended_sent:
            self._ended_sent = True
            self.timer.stop()
            self.ended.emit()
