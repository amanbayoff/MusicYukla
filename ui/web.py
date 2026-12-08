"""Ichki brauzer (Qt WebEngine, ichida Chromium): "YouTube" bo'limi va musiqa pleeri.

Dasturning o'z pleeri (QtMultimedia) YouTube oqimlarini Windows'da ocha olmasdi ("Не удалось воспроизвести медиа"),
endi video ham, musiqa ham YouTube'ning o'z sahifasida, xuddi Chrome'dagidek ijro etiladi.
- WebEngine faqat kerak bo'lganda yuklanadi (dastur ochilishi sekinlashmaydi).
- Bitta umumiy profil: kukilar `paths.web_dir()`, HTTP kesh `paths.web_cache_dir()` (hajmi cheklangan).
- Musiqa pleeri: ko'rinmaydigan sahifa (WebAudio), tugmalar uni JavaScript orqali boshqaradi; nazoratchi qotib
  qolishni, xatoni va internet uzilishini o'zi tuzatadi, keyingi qo'shiq oldindan tayyorlanadi.
- Reklama bloklash va SponsorBlock: profil skripti (alohida JS dunyosi - sahifa kodi ko'rmaydi) + so'rovlar filtri.
- "YouTube'ga kirish" (Sozlamalar) kukilari shu profilga ham qo'yiladi; ichki brauzerda Google kirish sahifasi
  ochilmaydi (Google ichki brauzerlarni bloklaydi) - o'rniga Sozlamalardagi kirish boshlanadi.
"""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import parse_qs, quote_plus, urlparse

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (QHBoxLayout, QLineEdit, QMenu, QProgressBar, QStackedLayout, QVBoxLayout,
                               QWidget)

from app import media
from app.errors import friendly
from app.i18n import t
from app.paths import append_log, web_cache_dir, web_dir

from .async_util import run_async
from .format_picker import preset_menu
from .widgets import button, label

HOME_URL = "https://www.youtube.com/"
MUSIC_HOME_URL = "https://music.youtube.com/"
WATCH_URL = "https://www.youtube.com/watch?v={id}"
MUSIC_URL = "https://music.youtube.com/watch?v={id}"
CACHE_MB = 300
APP_WORLD = 1                     # QWebEngineScript.ApplicationWorld: sahifaning o'z JS kodidan ajratilgan dunyo
_YT_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")

_profile = None
_interceptor = None
# reklama bloklash / SponsorBlock (Sozlamalardan configure() orqali)
_cfg = {"adblock": False, "sponsorblock": False, "categories": []}
_login_file: str | None = None    # None - hali aytilmagan; "" - kirilmagan


def available() -> tuple[bool, str]:
    try:
        from PySide6 import QtWebEngineCore, QtWebEngineWidgets  # noqa: F401
        return True, ""
    except Exception as e:  # pragma: no cover - paket yo'q/buzilgan
        return False, str(e)


def profile():
    """Umumiy brauzer profili (dastur yopilguncha bitta; oyna qayta qurilsa ham saqlanadi)."""
    global _profile, _interceptor
    if _profile is None:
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
        _interceptor = _make_interceptor(p)
        p.setUrlRequestInterceptor(_interceptor)
        _profile = p
        _install_scripts()
        if _login_file is not None:
            sync_login()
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


# ====================================================================== Google kirish sahifasi
_LOGIN_PATHS = ("/servicelogin", "/signin", "/v3/signin", "/accountchooser", "/interactivelogin", "/addsession",
                "/signup", "/lifecycle/", "/embedded/setup", "/o/oauth2")


def is_login_url(url: str) -> bool:
    """Google hisobiga kirish sahifasi (ichki brauzerda Google uni "xavfsiz emas" deb bloklaydi)."""
    try:
        u = urlparse(url)
    except ValueError:
        return False
    if (u.hostname or "").lower() != "accounts.google.com" or not (u.path or "").lower().startswith(_LOGIN_PATHS):
        return False
    # passive=true: Google'ning yashirin tekshiruvi (sahifa ko'rsatilmaydi, darhol saytga qaytadi) - to'xtatilmaydi,
    # aks holda foydalanuvchi hech narsa bosmasa ham Sozlamalarga otib yuborilardi
    # (passive=true yoki passive=<soniya>, masalan passive=1209600)
    pv = (parse_qs(u.query or "").get("passive") or [""])[0].strip().lower()
    return pv in ("", "false", "0")


# ====================================================================== kirish kukilari
def set_login_file(path: str) -> bool:
    """"YouTube'ga kirish" fayli (bo'sh - chiqilgan). Profil ochiq bo'lsa darhol qo'llanadi.
    Qaytaradi: brauzer kukilari o'zgardimi (ochiq sahifani yangilash kerak)."""
    global _login_file
    _login_file = path or ""
    return sync_login() if _profile is not None else False


def _marker() -> str:
    return os.path.join(web_dir(), "login_sync.txt")


def sync_login() -> bool:
    """Kirish fayli yangi bo'lsa kukilar profilga qo'yiladi, chiqilgan bo'lsa profil kukilari o'chiriladi.
    Fayl o'zgarmagan bo'lsa qayta qo'yilmaydi: Google kukilarni yangilab turadi, eski nusxa ularni buzmasin."""
    if _profile is None or _login_file is None:
        return False
    from app.browser_login import read_netscape
    marker = _marker()
    try:
        old = open(marker, encoding="utf-8").read().strip()
    except OSError:
        old = ""
    store = _profile.cookieStore()
    if _login_file and os.path.isfile(_login_file):
        st = os.stat(_login_file)
        stamp = f"{st.st_mtime_ns}:{st.st_size}"
        if old == stamp:
            return False
        cookies = read_netscape(_login_file)
        for c in cookies:
            store.setCookie(_qcookie(c))
        os.makedirs(web_dir(), exist_ok=True)
        with open(marker, "w", encoding="utf-8") as f:
            f.write(stamp)
        append_log(f"web: login cookies applied ({len(cookies)})")
        return True
    if old:
        store.deleteAllCookies()
        try:
            os.remove(marker)
        except OSError:
            pass
        append_log("web: logged out, cookies cleared")
        return True
    return False


def _qcookie(c: dict):
    from PySide6.QtCore import QDateTime
    from PySide6.QtNetwork import QNetworkCookie
    q = QNetworkCookie(c["name"].encode(), c["value"].encode())
    q.setDomain(c["domain"])
    q.setPath(c.get("path") or "/")
    q.setSecure(bool(c.get("secure")))
    q.setHttpOnly(bool(c.get("httpOnly")))
    if int(c.get("expires") or 0) > 0:
        q.setExpirationDate(QDateTime.fromSecsSinceEpoch(int(c["expires"])))
    return q


# ====================================================================== reklama bloklash va SponsorBlock
_AD_HOSTS = ("doubleclick.net", "googlesyndication.com", "googleadservices.com", "adservice.google.com",
             "imasdk.googleapis.com")
_AD_PATHS = ("/pagead/", "/api/stats/ads", "/get_midroll_info", "/youtubei/v1/player/ad_break")


def is_ad_request(host: str, path: str) -> bool:
    host = (host or "").lower()
    if any(host == h or host.endswith("." + h) for h in _AD_HOSTS):
        return True
    return host.endswith("youtube.com") and (path or "").startswith(_AD_PATHS)


def _make_interceptor(parent):
    from PySide6.QtWebEngineCore import QWebEngineUrlRequestInterceptor

    class Interceptor(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, info):          # tarmoq oqimida chaqiriladi: tez va oddiy bo'lsin
            if _cfg["adblock"] and time.monotonic() >= _cfg.get("bypass_until", 0.0):
                u = info.requestUrl()
                if is_ad_request(u.host(), u.path()):
                    info.block(True)

    return Interceptor(parent)


# sahifadagi reklama joylari (YouTube va YouTube Music)
_AD_CSS = ",".join((
    "ytd-ad-slot-renderer", "ytd-in-feed-ad-layout-renderer", "ytd-promoted-sparkles-web-renderer",
    "ytd-display-ad-renderer", "ytd-banner-promo-renderer", "ytd-statement-banner-renderer", "#masthead-ad",
    "ytd-rich-item-renderer:has(ytd-ad-slot-renderer)", "ytd-player-legacy-desktop-watch-ads-renderer",
    "ytd-companion-slot-renderer", "#player-ads", ".ytp-ad-overlay-container", ".ytp-ad-image-overlay",
    "ytd-engagement-panel-section-list-renderer[target-id='engagement-panel-ads']",
    "ytd-search-pyv-renderer", "ytd-promoted-video-renderer", "ytmusic-mealbar-promo-renderer",
)) + "{display:none!important}"

# Alohida JS dunyosida ishlaydi (sahifa kodi ko'rmaydi): reklama videosi ovozsiz va oxiriga o'tkaziladi,
# "O'tkazib yuborish" bosiladi; SponsorBlock qismlari (window.__ypSeg[video_id]) bir marta o'tkaziladi.
_GUARD_JS = r"""(function(){
if(window.__ypGuard) return; window.__ypGuard=1;
var CFG=%CFG%, CSS=%CSS%;
window.__ypSeg=window.__ypSeg||{};
var h=location.hostname;
if(!(/(^|\.)youtube\.com$/.test(h)||location.protocol==='file:')) return;
var st=null, done={};
function vid(){var m=location.search.match(/[?&]v=([\w-]{6,})/); if(m) return m[1];
 m=location.pathname.match(/^\/(?:shorts|live|embed)\/([\w-]{6,})/); return m?m[1]:''}
setInterval(function(){
 if(CFG.ad&&(!st||!st.isConnected)&&document.documentElement){st=document.createElement('style');
  st.textContent=CSS; (document.head||document.documentElement).appendChild(st)}
 var p=document.getElementById('movie_player'); var vs=document.querySelectorAll('video');
 var ad=!!(p&&p.classList&&p.classList.contains('ad-showing'));
 for(var i=0;i<vs.length;i++){var v=vs[i];
  if(CFG.ad&&ad){ if(!v.muted){v.muted=true;v.__ypMuted=1}
   if(isFinite(v.duration)&&v.duration>0&&v.currentTime<v.duration-0.2){try{v.currentTime=v.duration-0.1}catch(e){}}
   var b=document.querySelectorAll('.ytp-skip-ad-button,.ytp-ad-skip-button,.ytp-ad-skip-button-modern');
   for(var j=0;j<b.length;j++){try{b[j].click()}catch(e){}}
  } else if(!ad&&v.__ypMuted){v.muted=false;v.__ypMuted=0}
  if(!ad){var id=vid(), sg=window.__ypSeg[id];
   if(sg) for(var k=0;k<sg.length;k++){var key=id+':'+k, s=sg[k][0], e=sg[k][1];
    if(!done[key]&&v.currentTime>=s&&v.currentTime<e-0.3){done[key]=1; try{v.currentTime=e}catch(x){}}}}
 }
},250);
})();"""


def bypass_adblock(seconds: float) -> None:
    """Pleerning oxirgi urinishi: so'rov filtri vaqtincha o'chadi (filtr pleerga kerakli so'rovni to'sgan bo'lsa)."""
    _cfg["bypass_until"] = time.monotonic() + seconds


def configure(adblock: bool, sponsorblock: bool, categories) -> None:
    """Sozlamalar o'zgarganda: yangi ochiladigan sahifalarga qo'llanadi (filtr - darhol)."""
    _cfg.update(adblock=bool(adblock), sponsorblock=bool(sponsorblock), categories=list(categories or []))
    if _profile is not None:
        _install_scripts()


def guard_source() -> str:
    return (_GUARD_JS.replace("%CFG%", json.dumps({"ad": _cfg["adblock"]}))
            .replace("%CSS%", json.dumps(_AD_CSS)))


# Ovoz manbai boshlandi: sahifadagi video/audio ovoz bilan o'ynay boshlasa - xabar (konsol orqali, Page ushlaydi).
# Bir vaqtda bitta manba: YouTube, YouTube Music va pastki pleer bir-birini pauza qiladi (MainWindow).
# Hisobga olinmaydi: ovozsiz (muted) video, bosh sahifa/qidiruvdagi sichqoncha ustidagi oldindan ko'rishlar
# (ytd-video-preview va youtube.com'da /watch, /shorts, /live, /embed dan boshqa sahifalar - _VIDEO_JS bilan bir xil).
# Xabar faqat "ovozsiz/pauza -> ovozli" o'tishida bir marta (ovoz balandligini surish xabar yog'dirmaydi);
# "play" dan keyin qisqa kutiladi: YouTube oldindan ko'rishni avval ishga tushirib, keyin ovozini o'chiradi.
PLAY_MSG = "__yp_media_play__"
_PLAY_JS = r"""(function(){
if(window.__ypPlay) return; window.__ypPlay=1;
var PREV='ytd-video-preview,#inline-preview-player,#video-preview,ytd-moving-thumbnail-renderer,'+
 'ytd-thumbnail,yt-lockup-view-model,ytd-rich-item-renderer';
function counted(){var h=location.hostname, p=location.pathname;
 if(location.protocol==='file:'||h.indexOf('music.youtube.com')>=0) return true;
 if(!/(^|\.)youtube\.com$/.test(h)) return true;
 return /^\/(watch|shorts\/|live\/|embed\/)/.test(p)}
function audible(m){if(!m||m.paused||m.ended||m.muted||m.volume===0) return false;
 try{if(m.closest&&m.closest(PREV)) return false}catch(e){}
 return counted()}
function check(m){if(audible(m)){if(!m.__ypAud){m.__ypAud=1; try{console.log('%s')}catch(x){}}}
 else if(m.paused||m.ended||m.muted||m.volume===0) m.__ypAud=0}
function later(e){var m=e.target; if(!m||m.tagName===undefined) return;
 if(m.tagName!=='VIDEO'&&m.tagName!=='AUDIO') return; setTimeout(function(){check(m)}, 250)}
document.addEventListener('play', later, true);
document.addEventListener('playing', later, true);
document.addEventListener('volumechange', later, true);
document.addEventListener('pause', function(e){if(e.target) e.target.__ypAud=0}, true);
document.addEventListener('ended', function(e){if(e.target) e.target.__ypAud=0}, true);
})();""" % PLAY_MSG


def _install_scripts():
    from PySide6.QtWebEngineCore import QWebEngineScript
    col = _profile.scripts()
    for name in ("yp_guard", "yp_play"):
        for old in col.find(name):
            col.remove(old)
    ps = QWebEngineScript()
    ps.setName("yp_play")
    ps.setSourceCode(_PLAY_JS)
    ps.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    ps.setWorldId(APP_WORLD)
    ps.setRunsOnSubFrames(False)
    col.insert(ps)
    s = QWebEngineScript()
    s.setName("yp_guard")
    s.setSourceCode(guard_source())
    s.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    s.setWorldId(APP_WORLD)
    s.setRunsOnSubFrames(False)
    col.insert(s)


def apply_segments(page, vid: str = "") -> None:
    """SponsorBlock: shu videoning o'tkaziladigan qismlari sahifaga beriladi (fonda olinadi, keshlanadi)."""
    vid = vid or video_id(page.url().toString())
    if not vid or not _cfg["sponsorblock"] or not _cfg["categories"]:
        return
    from app import sponsorblock

    def done(segs):
        if not segs:
            return
        try:
            page.runJavaScript("window.__ypSeg=window.__ypSeg||{};window.__ypSeg[%s]=%s;"
                               % (json.dumps(vid), json.dumps(segs)), APP_WORLD)
        except RuntimeError:            # sahifa allaqachon yopilgan
            pass

    run_async(sponsorblock.segments, vid, list(_cfg["categories"]), on_done=done,
              on_error=lambda e: append_log(f"sponsorblock {vid}: {e}"))


def set_segments(page, vid: str, segs) -> None:
    """Testlar uchun: qismlarni to'g'ridan-to'g'ri berish."""
    page.runJavaScript("window.__ypSeg=window.__ypSeg||{};window.__ypSeg[%s]=%s;"
                       % (json.dumps(vid), json.dumps(segs)), APP_WORLD)


_page_cls = None
LOGIN_DEBOUNCE_S = 2.0      # bir bosishda bir necha so'rov (yo'naltirish, popup) - bitta login_requested


def _page_class():
    """QWebEnginePage: Google kirish sahifasiga o'tish to'xtatiladi va login_requested chiqariladi.

    Muhim: signal navigatsiya qayta chaqiruvi (acceptNavigationRequest) ICHIDA chiqarilmaydi - keyingi aylanishda
    (QTimer 0). Aks holda ulangan kod (bo'lim almashishi, kirish holati -> sahifani qayta yuklash) Chromium
    navigatsiyasi o'rtasida yangi navigatsiya boshlaydi va jarayon yiqiladi (YouTube'da "Obuna bo'lish" ->
    kirish sahifasi -> dastur yopilib qolardi).
    Yangi oyna/yorliq (target=_blank, window.open) so'ralsa - vaqtinchalik "popup" sahifa manzilni ushlaydi:
    kirish sahifasi bo'lsa login_requested, aks holda open_requested (shu oynaning o'zida ochiladi)."""
    global _page_cls
    if _page_cls is None:
        from PySide6.QtWebEngineCore import QWebEnginePage

        class Popup(QWebEnginePage):
            """Yangi oyna so'rovi: birinchi haqiqiy manzil ochuvchi sahifaga beriladi, o'zi o'chiriladi."""

            def __init__(self, profile, opener):
                super().__init__(profile, opener)
                self.opener = opener
                self.done = False
                QTimer.singleShot(15000, self, self._drop)      # hech narsa ochilmadi - tozalanadi

            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                try:
                    u = url.toString()
                    if not is_main_frame or self.done:
                        return False
                    if not u or u == "about:blank":
                        return True              # window.open() bo'sh - keyingi manzil kutiladi
                    self.done = True
                    if is_login_url(u):
                        self.opener.request_login()
                    else:
                        QTimer.singleShot(0, self.opener, lambda q=QUrl(url): self.opener.open_requested.emit(q))
                    QTimer.singleShot(0, self, self._drop)
                except Exception as e:  # noqa: BLE001 - Chromium qayta chaqiruvidan xato chiqmasin
                    append_log(f"web popup: {e!r}")
                return False

            def _drop(self):
                self.done = True
                self.deleteLater()

        class Page(QWebEnginePage):
            login_requested = Signal()
            open_requested = Signal(QUrl)     # popup manzili: shu sahifada ochish
            media_play = Signal()             # sahifada ovozli video/audio boshlandi (_PLAY_JS)

            def javaScriptConsoleMessage(self, level, message, line, source):
                if message == PLAY_MSG:
                    QTimer.singleShot(0, self, self.media_play.emit)
                    return
                super().javaScriptConsoleMessage(level, message, line, source)

            popups = False                    # BrowserPage: True (WebAudio yashirin sahifasida popup yo'q)
            _login_t = 0.0

            def request_login(self):
                now = time.monotonic()
                if now - self._login_t < LOGIN_DEBOUNCE_S:
                    return
                self._login_t = now
                QTimer.singleShot(0, self, self.login_requested.emit)

            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                try:
                    if is_main_frame and is_login_url(url.toString()):
                        self.request_login()
                        return False
                except Exception as e:  # noqa: BLE001
                    append_log(f"web nav: {e!r}")
                return super().acceptNavigationRequest(url, nav_type, is_main_frame)

            def createWindow(self, _type):
                if not self.popups:
                    return None
                return Popup(self.profile(), self)

        _page_cls = Page
    return _page_cls


# ====================================================================== "YouTube" bo'limi
# Video (oddiy, shorts) ovoz bilan o'ynayaptimi - shunda musiqa pauza qilinadi. Bosh sahifadagi oldindan
# ko'rishlar hisobga olinmaydi.
_VIDEO_JS = r"""(function(){
var p=location.pathname;
if(location.protocol!=='file:'&&!/^\/(watch|shorts\/|live\/|embed\/)/.test(p)) return '0';
var vs=document.querySelectorAll('video');
for(var i=0;i<vs.length;i++){var v=vs[i]; if(!v.paused&&!v.ended&&!v.muted&&v.volume>0) return '1'}
return '0'})()"""
# YouTube Music: qo'shiq istalgan sahifada (pastki pleer) o'ynaydi - yo'l tekshirilmaydi. JSON: o'ynayaptimi, id,
# nom/ijrochi/muqova (navigator.mediaSession yoki sahifadagi pleer paneli), vaqt - dasturning pastki pleeri uchun.
_MUSIC_JS = r"""(function(){
var on=false, id='', v=null;
var vs=document.querySelectorAll('video');
for(var i=0;i<vs.length;i++){if(!v||vs[i].currentTime>0) v=vs[i];
 if(!vs[i].paused&&!vs[i].ended&&!vs[i].muted&&vs[i].volume>0) {on=true; v=vs[i]}}
try{var p=document.getElementById('movie_player'); var d=p&&p.getVideoData&&p.getVideoData();
 if(d&&d.video_id) id=d.video_id}catch(e){}
var title='', artist='', art='';
try{var md=navigator.mediaSession&&navigator.mediaSession.metadata;
 if(md){title=md.title||''; artist=md.artist||'';
  if(md.artwork&&md.artwork.length) art=md.artwork[md.artwork.length-1].src||''}}catch(e){}
var bar=document.querySelector('ytmusic-player-bar');
if(bar&&!title){var tt=bar.querySelector('.title'); if(tt) title=(tt.textContent||'').trim();
 var by=bar.querySelector('.byline'); if(by) artist=(by.textContent||'').split('\u2022')[0].trim();
 var im=bar.querySelector('img'); if(im) art=im.src||''}
return JSON.stringify({on:on, id:id, title:title, artist:artist, art:art,
 t:v?(v.currentTime||0):0, d:v?(v.duration||0):0, paused:v?v.paused:true,
 has:!!(v&&(id||v.currentSrc||v.src))})})()"""

# YouTube Music sahifasini pastki pleerdan boshqarish (sahifaning o'z tugmalari/pleeri orqali)
_MUSIC_CMD_JS = r"""(function(cmd, val){
var v=document.querySelector('video'); var p=document.getElementById('movie_player');
var bar=document.querySelector('ytmusic-player-bar');
function click(sel){var b=bar&&bar.querySelector(sel); if(b){b.click(); return true} return false}
if(cmd==='play'){if(v) v.play()}
else if(cmd==='pause'){if(v) v.pause()}
else if(cmd==='stop'){if(v){v.pause(); v.currentTime=0}}
else if(cmd==='next'){if(!click('.next-button')&&p&&p.nextVideo) p.nextVideo()}
else if(cmd==='prev'){if(!click('.previous-button')&&p&&p.previousVideo) p.previousVideo()}
else if(cmd==='seek'){if(p&&p.seekTo) p.seekTo(val, true); else if(v) v.currentTime=val}
else if(cmd==='volume'){if(p&&p.setVolume) p.setVolume(Math.round(val*100)); if(v) v.volume=val}
return '1'})(%s, %s)"""


class BrowserPage(QWidget):
    """YouTube (va boshqa saytlar) dastur ichida: tepada boshqaruv paneli va "Yuklab olish"."""
    video_playing = Signal(bool)    # video ovoz bilan o'ynayapti (boshqa ovoz manbalari pauza qilinadi)
    media_started = Signal()        # sahifada ovozli video/audio boshlandi (darhol, "play" hodisasidan)
    music_state = Signal(dict)      # YouTube Music: hozirgi qo'shiq (nom, ijrochi, muqova, vaqt) - pastki pleer
    music_gone = Signal()           # YouTube Music sahifasida qo'shiq yo'q bo'ldi (boshqa sahifa, uxladi, yopildi)
    GONE_POLLS = 4                  # ketma-ket shuncha javobda qo'shiq yo'q - pastki pleer ajratiladi
    login_requested = Signal()      # Google kirish sahifasi ochilmoqchi bo'ldi

    POLL_MS = 1000
    REVEAL_PX = 6        # butun ekranda: sichqoncha yuqori chetga shuncha yaqin kelsa panel chiqadi
    HIDE_MS = 2000       # sichqoncha paneldan ketgach shuncha vaqtdan keyin yashirinadi

    def __init__(self, ctx, parent=None, home: str | None = None, music: bool = False):
        super().__init__(parent)
        self.ctx = ctx
        self.home = home or HOME_URL
        self.music = music          # YouTube Music bo'limi (music.youtube.com)
        self.music_vid = ""         # YouTube Music'da hozir o'ynayotgan qo'shiq (sahifa boshqa bo'lsa ham)
        self.view = None
        self._pending = self.home
        self._big = True            # o'rtadagi katta aylanuvchi belgi (ochilish/manzil kiritilganda)
        self._fs = False
        self._playing = False
        self._off = 0               # ketma-ket "o'ynamayapti" javoblari (bufer/reklama almashinuvida sakramasin)
        self._gone = 0              # YouTube Music: ketma-ket "qo'shiq yo'q" javoblari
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
        # panel alohida vidjetda: butun ekranda yashiriladi va sichqoncha tepaga borganda ustidan chiqadi
        self.bar_w = QWidget()
        self.bar_w.setObjectName("WebBar")
        self.bar_w.setLayout(bar)
        self.progress = QProgressBar()
        self.progress.setObjectName("WebProgress")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.setRange(0, 100)
        self.progress.hide()
        from .spinner import Spinner
        self.big_spin = Spinner(64, 4, self.body)
        self.lay = lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(8)
        lay.addWidget(self.bar_w)
        lay.addWidget(self.progress)
        lay.addWidget(self.body, 1)
        self.btn_back.clicked.connect(lambda: self.view and self.view.back())
        self.btn_fwd.clicked.connect(lambda: self.view and self.view.forward())
        self.btn_reload.clicked.connect(self.reload)
        self.btn_home.clicked.connect(lambda: self.open(self.home))
        self.fs_timer = QTimer(self)          # faqat butun ekranda: sichqoncha holatini kuzatish
        self.fs_timer.setInterval(150)
        self.fs_timer.timeout.connect(self._fs_mouse)
        self._fs_away = 0.0
        self.address.returnPressed.connect(lambda: self.open(to_url(self.address.text())))
        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_MS)    # musiqa o'ynasa - tezroq (_got_playing), pleerdagi vaqt silliq
        self.timer.timeout.connect(self._poll)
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
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.view = QWebEngineView(self.body)
        page = _page_class()(profile(), self.view)
        page.popups = True                  # yangi oyna/yorliq so'ralsa - shu oynaning o'zida (Page.createWindow)
        _settings(page)
        self.view.setPage(page)
        page.fullScreenRequested.connect(self._fullscreen)
        page.login_requested.connect(self.login_requested.emit)
        page.open_requested.connect(lambda q: self.open(q.toString()))
        page.media_play.connect(self._media_play)
        self.view.urlChanged.connect(self._url_changed)
        self.view.loadStarted.connect(self._load_started)
        self.view.loadProgress.connect(self._load_progress)
        self.view.loadFinished.connect(self._load_finished)
        self.stack.addWidget(self.view)
        self.stack.setCurrentWidget(self.view)
        self.view.setUrl(QUrl(self._pending))
        self.timer.start()
        return True

    def open(self, url: str):
        self._pending = url          # sahifa hali ochilmagan bo'lsa ham "Yuklab olish" shu manzil bilan ishlaydi
        self._big = True
        if self.ensure_loaded():
            self.view.setUrl(QUrl(url))
        self.address.setText(url)
        self._nav_state()

    def search(self, q: str):
        if media.find_urls(q):
            self.open(media.find_urls(q)[0])
        elif self.music:
            self.open("https://music.youtube.com/search?q=" + quote_plus(q))
        else:
            self.open(to_url(q))

    def url(self) -> str:
        if self.view is None or self._pending:
            return self._pending
        u = self.view.url().toString()
        # YouTube Music: sahifa (bosh sahifa, albom) boshqa bo'lsa ham - hozir o'ynayotgan qo'shiq yuklanadi
        if self.music and self.music_vid and not video_id(u) and "list=" not in u:
            return MUSIC_URL.format(id=self.music_vid)
        return u

    def reload(self):
        if self.view is not None:
            self._big = True
            self.view.reload()

    # ------------------------------------------------------------------ yuklanish ko'rsatkichi
    def _load_started(self):
        self.progress.setValue(0)
        self.progress.setVisible(not self._fs)
        if self._big:
            self._place_spin()
            self.big_spin.start(0)

    def _load_progress(self, p: int):
        self.progress.setValue(p)
        self.big_spin.set_percent(p)

    def _place_spin(self):
        s = self.big_spin
        s.move((self.body.width() - s.width()) // 2, (self.body.height() - s.height()) // 2)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_spin()
        if self._fs and self.bar_w.parent() is self and not self.bar_w.isHidden():
            self.bar_w.setGeometry(0, 0, self.width(), self.bar_w.sizeHint().height() + 12)

    @property
    def playing(self) -> bool:
        return self._playing

    def pause(self):
        """Sahifadagi video/audio to'xtatiladi (boshqa bo'limga o'tilganda yoki musiqa yoqilganda)."""
        if self.view is not None and not self.asleep():
            self.view.page().runJavaScript(
                "document.querySelectorAll('video,audio').forEach(function(m){try{m.pause()}catch(e){}});")

    def shutdown(self):
        self.timer.stop()
        if self.music:
            self.music_gone.emit()
        if self.view is not None:
            self.view.setUrl(QUrl("about:blank"))

    def asleep(self) -> bool:
        """Sahifa fonda o'chirilgan (Discarded/Frozen): unga JS yuborilmaydi."""
        if self.view is None:
            return False
        page = self.view.page()
        return page.lifecycleState() != type(page.lifecycleState()).Active

    def sleep(self):
        """Fonga o'tishda: video to'xtatiladi, kuzatuv to'xtaydi, sahifa "Discarded" (xotira bo'shaydi)."""
        self.timer.stop()
        if self._playing:
            self._playing = False
            self._off = 0
            self.video_playing.emit(False)
        if self.music:
            self.music_gone.emit()      # uxlagan sahifani pastki pleer boshqara olmaydi
        if self.view is None:
            return
        self.pause()
        page = self.view.page()
        LS = type(page.lifecycleState())
        if not page.isVisible():   # Qt faqat ko'rinmas sahifani Discarded qiladi (oyna yashirilgan bo'lishi kerak)
            page.setLifecycleState(LS.Discarded)

    def wake(self):
        if self.view is None:
            return
        page = self.view.page()
        LS = type(page.lifecycleState())
        if page.lifecycleState() != LS.Active:
            page.setLifecycleState(LS.Active)  # Discarded bo'lsa - sahifa o'zi qayta yuklanadi
        self.timer.start()

    # ------------------------------------------------------------------ ichki
    def _poll(self):
        if self.view is not None and not self.asleep():
            self.view.page().runJavaScript(_MUSIC_JS if self.music else _VIDEO_JS, 0, self._got_playing)

    def _media_play(self):
        if not self._playing:
            self._playing = True
            self._off = 0
            self.video_playing.emit(True)
        self.media_started.emit()

    def music_cmd(self, cmd: str, val: float = 0.0):
        """YouTube Music sahifasini boshqarish (pastki pleerdan): play/pause/stop/next/prev/seek/volume."""
        if self.view is None or self.asleep():
            return
        self.view.page().runJavaScript(_MUSIC_CMD_JS % (json.dumps(cmd), json.dumps(float(val))), 0)
        if cmd in ("pause", "stop") and self._playing:
            self._playing = False
            self._off = 0
            self.video_playing.emit(False)

    def _got_playing(self, raw):
        raw = raw if isinstance(raw, str) else ""
        if self.music:
            try:
                st = json.loads(raw) if raw else {}
            except ValueError:
                st = {}
            if not isinstance(st, dict):
                st = {}
            vid = str(st.get("id") or "")
            if vid and vid != self.music_vid:
                self.music_vid = vid
                self._nav_state()
            if st.get("has"):
                self._gone = 0
                self.music_state.emit(st)
            else:
                self._gone += 1
                if self._gone == self.GONE_POLLS:
                    self.music_gone.emit()
            raw = "1" if st.get("on") else "0"
            # o'ynayotganda pleerdagi vaqt silliq yangilansin, aks holda tejamkor
            want = self.POLL_MS // 2 if st.get("on") else self.POLL_MS
            if self.timer.interval() != want:
                self.timer.setInterval(want)
        on = raw == "1"
        if on:
            self._off = 0
            if not self._playing:
                self._playing = True
                self.video_playing.emit(True)
        elif self._playing:
            self._off += 1
            if self._off >= 2:
                self._playing = False
                self.video_playing.emit(False)

    def _url_changed(self, qurl):
        u = qurl.toString()
        self._pending = ""
        if not self.address.hasFocus():
            self.address.setText(u if u != "about:blank" else "")
        self._nav_state()
        if video_id(u):
            apply_segments(self.view.page(), video_id(u))

    def _load_finished(self, _ok):
        self.progress.hide()
        self.big_spin.stop()
        self._big = False
        self._nav_state()
        if self.view is not None and video_id(self.view.url().toString()):
            apply_segments(self.view.page())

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
            self.set_bar_overlay(True)
            win.showFullScreen()
        else:
            self._fs = False
            self.set_bar_overlay(False)
            self.ctx.set_immersive(False)
            win.showMaximized() if getattr(self, "_fs_max", False) else win.showNormal()

    # ------------------------------------------------------------------ butun ekran: panel yashirinadi
    def set_bar_overlay(self, on: bool):
        """Butun ekranda panel joy egallamaydi: yashirin, sichqoncha yuqori chetga borsa video ustida chiqadi."""
        if on:
            self.lay.setContentsMargins(0, 0, 0, 0)
            self.lay.removeWidget(self.bar_w)
            self.progress.hide()
            self.bar_w.setParent(self)
            self.bar_w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self._set_overlay_prop(True)
            self.bar_w.hide()
            self._fs_away = 0.0
            self.fs_timer.start()
        else:
            self.fs_timer.stop()
            self._set_overlay_prop(False)
            self.lay.setContentsMargins(16, 10, 16, 10)
            self.lay.insertWidget(0, self.bar_w)
            self.bar_w.show()

    def _set_overlay_prop(self, on: bool):
        self.bar_w.setProperty("overlay", on)
        self.bar_w.style().unpolish(self.bar_w)
        self.bar_w.style().polish(self.bar_w)

    def reveal_bar(self, on: bool):
        if on:
            self.bar_w.setGeometry(0, 0, self.width(), self.bar_w.sizeHint().height() + 12)
            self.bar_w.show()
            self.bar_w.raise_()
        else:
            self.bar_w.hide()

    @property
    def bar_overlay(self) -> bool:
        return self._fs and self.bar_w.parent() is self and self.lay.indexOf(self.bar_w) < 0

    def _fs_mouse(self, pos: QPoint | None = None, now: float | None = None):
        if not self._fs:
            return
        pos = self.mapFromGlobal(QCursor.pos()) if pos is None else pos
        now = time.monotonic() if now is None else now
        if pos.y() <= self.REVEAL_PX:
            self._fs_away = 0.0
            if self.bar_w.isHidden():
                self.reveal_bar(True)
        elif not self.bar_w.isHidden():
            if pos.y() <= self.bar_w.height():   # panel ustida - turadi
                self._fs_away = 0.0
            elif not self._fs_away:
                self._fs_away = now
            elif (now - self._fs_away) * 1000 >= self.HIDE_MS:
                self.reveal_bar(False)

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
var c=document.querySelector('yt-confirm-dialog-renderer #confirm-button, ytd-popup-container #confirm-button,'
 +' ytmusic-you-there-renderer button');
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

# oldindan yuklangan (keyingi) qo'shiq: ovozsiz, boshlanishi bilan pauza; tayyor bo'lsa '1'
_PRE_JS = """(function(){var v=document.querySelector('video'); if(!v) return '0'; v.muted=true;
var p=document.getElementById('movie_player'); var ad=!!(p&&p.classList&&p.classList.contains('ad-showing'));
if(ad) return '0'; if(!v.paused){v.pause()} return (v.paused&&v.readyState>=2)?'1':'0'})()"""

_RESUME_JS = "var v=document.querySelector('video'); if(v){v.currentTime=%s; v.muted=false; v.play()}"


class WebAudio(QObject):
    """Musiqa pleerining "dvigateli": ko'rinmaydigan YouTube sahifasi (Chrome'dagidek ijro) va nazoratchi.

    - Sahifa "ko'rinib turgan" deb belgilanadi: Chromium yashirin sahifani sekinlashtirmaydi/muzlatmaydi.
    - Manbalar: music.youtube.com, ishlamasa youtube.com.
    - O'yin qotsa (STALL_S), xato chiqsa yoki video topilmasa - o'sha joydan qayta yuklanadi (MAX_RETRY marta);
      sahifa ochilmasa (internet yo'q) - "Internet kutilmoqda" va NET_WAIT_S davomida qayta urinadi.
    - preload(): keyingi qo'shiq ikkinchi yashirin sahifada tayyorlanadi (oraliqda pauza bo'lmaydi).
    """
    state = Signal(dict)       # {t, d (soniya), paused, ended, ad, err} yoki {net: True} / {retry: True}
    ended = Signal()
    failed = Signal(str)

    POLL_MS = 500
    URLS = (MUSIC_URL, WATCH_URL)
    STALL_S = 8.0              # o'ynashi kerak, lekin vaqt siljimayapti
    START_S = 20.0             # sahifa ochilgandan keyin video boshlanishi uchun
    MAX_RETRY = 3
    RETRY_DELAYS = (3.0, 8.0, 15.0)   # YouTube "Nimadir xato ketdi" - tez qayta urinish yordam bermaydi
    BYPASS_S = 90.0                   # oxirgi urinishda reklama filtri shuncha vaqt o'chadi
    NET_WAIT_S = 180.0
    RESUME_S = 2.0             # o'zi pauza bo'lib qolsa (biz to'xtatmagan) - qayta yoqiladi

    def __init__(self, parent=None):
        super().__init__(parent)
        self.page = None
        self.spare = None          # keyingi qo'shiq sahifasi
        self.pre_vid = ""
        self.pre_ready = False
        self.vid = ""
        self.volume = 1.0
        self.want = False          # foydalanuvchi o'ynashini xohlayapti (pauza qilmagan)
        self._urls: list[str] = []
        self._src = 0
        self._gen = 0              # har yangi qo'shiq/to'xtatishda oshadi (eski kechiktirilgan ishlar bekor)
        self._busy = 0.0
        self._last: dict = {}
        self._ended_sent = False
        self._reset_watch()
        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(self._poll)

    def _reset_watch(self, seek: float = 0.0):
        now = time.monotonic()
        self._retries = 0
        self._net_since = 0.0
        self._load_t = now
        self._prog_t = now
        self._last_t = -1.0
        self._started = False
        self._paused_since = 0.0
        self._seek_to = seek
        self._from_t = seek

    def _new_page(self):
        page = _page_class()(profile(), self)
        _settings(page)
        page.setVisible(True)
        page.setAudioMuted(False)
        page.loadFinished.connect(lambda ok, p=page: self._loaded(p, ok))
        return page

    def _ensure(self):
        if self.page is None:
            self.page = self._new_page()
        return self.page

    def _urls_for(self, vid: str, url: str | None = None) -> list[str]:
        return [url] if url else [u.format(id=vid) for u in self.URLS]

    # ------------------------------------------------------------------ boshqaruv
    def load(self, vid: str, url: str | None = None, start: float = 0.0):
        self._gen += 1
        self.vid = vid
        self.want = True
        self._last = {}
        self._ended_sent = False
        self._busy = 0.0
        self._urls = self._urls_for(vid, url)
        self._src = 0
        self._reset_watch(start)
        if self.spare is not None and self.pre_vid == vid and not url:
            self.page, self.spare = self.spare, self.page       # oldindan tayyorlangani - darhol
            self._drop_spare()
            self._js(_RESUME_JS % f"{float(start):.2f}")
            self._seek_to = 0.0
        else:
            self._drop_spare()
            self._ensure().setUrl(QUrl(self._urls[0]))
        self.timer.start()

    def preload(self, vid: str):
        """Keyingi qo'shiqni oldindan ochib qo'yish (ovozsiz, pauzada)."""
        if not vid or vid == self.vid or vid == self.pre_vid or self.page is None:
            return
        if self.spare is None:
            self.spare = self._new_page()
        self.pre_vid, self.pre_ready = vid, False
        self.spare.setUrl(QUrl(self._urls_for(vid)[0]))

    def _drop_spare(self):
        self.pre_vid, self.pre_ready = "", False
        if self.spare is not None:
            self.spare.setUrl(QUrl("about:blank"))

    def _reopen(self, why: str):
        """Shu qo'shiq o'sha joyidan qayta ochiladi."""
        self._seek_to = max(0.0, self._last_t - 1) if self._last_t > 0 else self._seek_to
        now = time.monotonic()
        self._load_t = self._prog_t = now
        self._started = False
        self._paused_since = 0.0
        self._from_t = self._seek_to
        append_log(f"music player: {why} -> reload {self.vid} at {self._seek_to:.0f}s ({self._urls[self._src][:40]})")
        self._ensure().setUrl(QUrl(self._urls[self._src]))
        self.timer.start()

    def _recover(self, why: str, page_error: bool = False):
        """Qotish/xato: qayta urinish, bo'lmasa failed.
        YouTube sahifa xatosi (page_error) - darhol boshqa manba; qotish/video yo'q - 2-urinishdan.
        Oxirgi urinish reklama filtrisiz. Kutish RETRY_DELAYS bo'yicha uzayadi."""
        self._retries += 1
        if self._retries > self.MAX_RETRY:
            append_log(f"music player: gave up {self.vid} after {self.MAX_RETRY} retries: {why}")
            self.timer.stop()
            self.failed.emit(why)
            return
        if len(self._urls) > 1 and (page_error or self._retries >= 2):
            self._src = (self._src + 1) % len(self._urls)
        last = self._retries == self.MAX_RETRY
        if last and _cfg["adblock"]:
            bypass_adblock(self.BYPASS_S)
        delay = self.RETRY_DELAYS[min(self._retries, len(self.RETRY_DELAYS)) - 1]
        append_log(f"music player: retry {self._retries}/{self.MAX_RETRY} {self.vid} in {delay:.0f}s: {why} "
                   f"-> {self._urls[self._src][:30]}{' (adblock off)' if last and _cfg['adblock'] else ''}")
        self.state.emit({"retry": True})
        gen = self._gen
        self.timer.stop()
        QTimer.singleShot(int(delay * 1000), lambda: gen == self._gen and self._reopen(why))

    def _loaded(self, page, ok: bool):
        url = page.url().toString()
        if page is self.spare:
            if not ok and url != "about:blank":
                self.pre_vid = ""            # tayyorlab bo'lmadi - oddiy yo'l bilan ochiladi
            elif ok and self.pre_vid:
                apply_segments(page, self.pre_vid)
            return
        if page is not self.page or not self.vid or url == "about:blank":
            return
        if ok:
            self._net_since = 0.0
            apply_segments(page, self.vid)
            return
        # sahifa ochilmadi: odatda internet yo'q - kutiladi va qayta urinadi
        now = time.monotonic()
        if not self._net_since:
            self._net_since = now
            append_log(f"music player: page load failed {self.vid} (network?)")
        if now - self._net_since > self.NET_WAIT_S:
            self.timer.stop()
            self.failed.emit(t("web_load_failed"))
            return
        self.state.emit({"net": True})
        gen = self._gen
        self.timer.stop()
        QTimer.singleShot(4000, lambda: gen == self._gen and self.vid and self._reopen("network"))

    def _js(self, code: str):
        if self.page is not None:
            self.page.runJavaScript(code)

    def play(self):
        self.want = True
        self._prog_t = time.monotonic()
        self._paused_since = 0.0
        self._js("var v=document.querySelector('video'); if(v){v.play()}")
        self.timer.start()

    def pause(self):
        self.want = False
        self._js("var v=document.querySelector('video'); if(v){v.pause()}")

    def seek(self, sec: float):
        self._prog_t = time.monotonic()
        self._js(f"var v=document.querySelector('video'); if(v){{v.currentTime={float(sec):.2f}}}")

    def set_volume(self, v: float):
        self.volume = max(0.0, min(1.0, v))
        self._js(f"var v=document.querySelector('video'); if(v){{v.volume={self.volume:.2f}}}")

    def stop(self):
        """Sahifalar bo'shatiladi (xotira va tarmoq ishlatilmaydi)."""
        self._gen += 1
        self.timer.stop()
        self.vid = ""
        self.want = False
        self._last = {}
        if self.page is not None:
            self.page.setUrl(QUrl("about:blank"))
        self._drop_spare()

    def release(self):
        """stop() + sahifalar butunlay o'chiriladi (fonda: Chromium renderer xotirasi bo'shaydi)."""
        self.stop()
        for attr in ("page", "spare"):
            pg = getattr(self, attr)
            if pg is not None:
                setattr(self, attr, None)
                pg.deleteLater()

    @property
    def playing(self) -> bool:
        return bool(self._last) and not self._last.get("paused", True)

    # ------------------------------------------------------------------ kuzatish
    def _poll(self):
        if self.page is None:
            return
        if self.spare is not None and self.pre_vid:
            self.spare.runJavaScript(_PRE_JS, 0, self._got_pre)
        if self._busy and time.monotonic() - self._busy < 3:   # javob kutilmoqda (sahifa almashsa kelmasligi mumkin)
            return
        # YouTube o'zi boshqa videoga o'tib ketsa (avtoijro) - bizniki tugagan hisoblanadi
        cur = video_id(self.page.url().toString())
        if self.vid and cur and cur != self.vid:
            self.pause()
            self._finish()
            return
        self._busy = time.monotonic()
        gen = self._gen
        self.page.runJavaScript(_POLL_JS % f"{self.volume:.3f}", 0, lambda raw: gen == self._gen and self._got(raw))

    def _got_pre(self, raw):
        self.pre_ready = raw == "1"

    def _got(self, raw):
        # PySide6 runJavaScript JS obyektlarini Python'ga o'tkazmaydi ('' keladi) - JSON satr qilib olinadi
        self._busy = 0.0
        if not self.vid:
            return
        now = time.monotonic()
        if not raw:                          # video hali yo'q
            if self.want and now - self._load_t > self.START_S:
                self._recover("no video")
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
            self._recover(str(st["err"]), page_error=True)
            return
        if st.get("ended") and not st.get("ad"):
            self._finish()
            return
        self.check(st, now)

    def check(self, st: dict, now: float):
        """Nazoratchi (alohida - testlarda vaqtni berib sinash uchun)."""
        tm = float(st.get("t") or 0)
        if st.get("ad"):
            self._prog_t = now
            return
        if self._seek_to > 1 and float(st.get("d") or 0) > 0:
            self.seek(self._seek_to)
            self._seek_to = 0.0
            return
        if abs(tm - self._last_t) > 0.05:
            self._last_t = tm
            self._prog_t = now
            if tm > 0.5:
                self._started = True
            if self._retries and tm - self._from_t > 10:      # yana bemalol o'ynayapti
                self._retries = 0
        if not self.want:
            self._paused_since = 0.0
            return
        if st.get("paused"):
            # biz to'xtatmagan: YouTube o'zi to'xtatdi (boshqa sahifa ovozi, "davom etasizmi?") - qayta yoqiladi
            if not self._paused_since:
                self._paused_since = now
            elif now - self._paused_since > self.RESUME_S:
                self._paused_since = now
                self._js("var v=document.querySelector('video'); if(v){v.play()}")
        else:
            self._paused_since = 0.0
        limit = self.STALL_S if self._started else self.START_S
        if now - self._prog_t > limit:
            self._recover("stall" if self._started else "not started")

    def _finish(self):
        if not self._ended_sent:
            self._ended_sent = True
            self.want = False
            self.timer.stop()
            self.ended.emit()
