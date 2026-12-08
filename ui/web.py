"""Ichki brauzer (Qt WebEngine, ichida Chromium): "YouTube" va "Brauzer" bo'limlari, musiqa pleeri.

Dasturning o'z pleeri (QtMultimedia) YouTube oqimlarini Windows'da ocha olmasdi ("Не удалось воспроизвести медиа"),
endi video ham, musiqa ham YouTube'ning o'z sahifasida, xuddi Chrome'dagidek ijro etiladi.
- WebEngine faqat kerak bo'lganda yuklanadi (dastur ochilishi sekinlashmaydi).
- Bitta umumiy profil: kukilar `paths.web_dir()`, HTTP kesh `paths.web_cache_dir()` (hajmi cheklangan).
- Musiqa pleeri: ko'rinmaydigan sahifa (WebAudio), tugmalar uni JavaScript orqali boshqaradi; nazoratchi qotib
  qolishni, xatoni va internet uzilishini o'zi tuzatadi, keyingi qo'shiq oldindan tayyorlanadi.
- "Brauzer" bo'limi (ui/browser.py) shu profil va BrowserPage(general=True) dan foydalanadi: kirishlar umumiy,
  oddiy fayl yuklashlari (downloadRequested) ikkala bo'limda bir xil "Yuklashlar" ga tushadi.
- Internet uzilsa sahifa o'rnida o'z xabarimiz, internet qaytsa sahifa o'zi qayta ochiladi.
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
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLineEdit, QMenu, QProgressBar, QStackedLayout,
                               QVBoxLayout, QWidget)

from app import media
from app.errors import friendly
from app.i18n import t
from app.paths import append_log, web_cache_dir, web_dir

from .async_util import run_async
from .format_picker import preset_menu
from .widgets import button, label, refresh_icon

HOME_URL = "https://www.youtube.com/"
WATCH_URL = "https://www.youtube.com/watch?v={id}"
MUSIC_URL = "https://music.youtube.com/watch?v={id}"
START_URL = "yuklapro:start"   # "Brauzer" bo'limining xatcho'plar sahifasi (Qt vidjeti, WebEngine'da ochilmaydi)
EMBED_URL = "https://www.youtube.com/embed/{id}?autoplay=1&start={t}&rel=0"
SEARCH_URLS = {"google": "https://www.google.com/search?q=", "yandex": "https://yandex.ru/search/?text=",
               "duckduckgo": "https://duckduckgo.com/?q="}
MAX_TABS = 20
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
        # oddiy fayllar (pdf, zip, rasm...): profil umumiy - YouTube va "Brauzer" bo'limlarida bir xil
        p.downloadRequested.connect(_download_requested)
        _profile = p
        _install_scripts()
        if _login_file is not None:
            sync_login()
    return _profile


def profile_alive():
    return _profile


# ====================================================================== oddiy fayl yuklashlari
_download_handler = None


def set_download_handler(fn) -> None:
    """MainWindow: QWebEngineDownloadRequest qabul qilinadigan joy (papka, "Yuklashlar" ro'yxati)."""
    global _download_handler
    _download_handler = fn


def _download_requested(req):
    if _download_handler is None:
        req.cancel()
        return
    try:
        _download_handler(req)
    except Exception as e:  # noqa: BLE001 - Chromium qayta chaqiruvidan xato chiqmasin
        append_log(f"web download: {e!r}")
        req.cancel()


# ====================================================================== brauzer ma'lumotlarini tozalash
def clear_cookies() -> None:
    """Barcha kukilar (profil umumiy: YouTube hisobidan ham chiqiladi). Kirish belgisi ham o'chiriladi."""
    if _profile is None:
        profile()
    _profile.cookieStore().deleteAllCookies()
    try:
        os.remove(_marker())
    except OSError:
        pass
    append_log("web: cookies cleared by user")


def clear_cache() -> None:
    profile().clearHttpCache()


def clear_history() -> None:
    profile().clearAllVisitedLinks()


# ====================================================================== internet holati
_netinfo = None


def net_info():
    """QNetworkInformation (internet bor/yo'q hodisalari) - bo'lmasa None."""
    global _netinfo
    if _netinfo is None:
        _netinfo = False
        try:
            from PySide6.QtNetwork import QNetworkInformation as N
            if N.instance() is None:
                N.loadDefaultBackend()
            ni = N.instance()
            if ni is not None and ni.supports(N.Feature.Reachability):
                _netinfo = ni
        except Exception as e:  # noqa: BLE001
            append_log(f"web: network information unavailable: {e!r}")
    return _netinfo or None


def is_online_state(r) -> bool:
    from PySide6.QtNetwork import QNetworkInformation as N
    return r in (N.Reachability.Online, N.Reachability.Unknown)


def _settings(page):
    from PySide6.QtWebEngineCore import QWebEngineSettings as S
    st = page.settings()
    st.setAttribute(S.WebAttribute.PlaybackRequiresUserGesture, False)
    st.setAttribute(S.WebAttribute.FullScreenSupportEnabled, True)
    st.setAttribute(S.WebAttribute.PluginsEnabled, False)
    st.setAttribute(S.WebAttribute.PdfViewerEnabled, False)


def _is_yt(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == h or host.endswith("." + h) for h in _YT_HOSTS)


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


def to_url(text: str, engine: str | None = None) -> str:
    """Manzil satri: havola bo'lsa o'sha, aks holda qidiruv (YouTube bo'limida - YouTube'da, "Brauzer" bo'limida -
    tanlangan qidiruv tizimida: engine = google | yandex | duckduckgo)."""
    s = text.strip()
    if not s:
        return HOME_URL
    if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        return s
    if " " not in s and re.match(r"^[\w-]+(\.[\w-]+)+(:\d+)?(/.*)?$", s):
        return "https://" + s
    if engine:
        return SEARCH_URLS.get(engine, SEARCH_URLS["google"]) + quote_plus(s)
    return "https://www.youtube.com/results?search_query=" + quote_plus(s)


# ====================================================================== "Yuklab olish" tugmasi: sahifa yuklanadimi
# Ma'lum saytlarning video/rasm sahifalari (tez tekshiruv). Boshqa saytlar - yt-dlp'ning o'z ro'yxati (Generic'dan
# tashqari) bilan fonda tekshiriladi va natija eslab qolinadi.
_MEDIA_RE = re.compile(r"""^https?://(?:[\w-]+\.)*(?:
    ok\.ru/(?:video|live|videoembed)/\d
  | (?:vk\.com|vkvideo\.ru|vk\.ru)/(?:video|clip)-?\d
  | (?:vk\.com|vk\.ru)/.*[?&]z=(?:video|clip)-?\d
  | instagram\.com/(?:[\w.]+/)?(?:p|reel|reels|tv)/[\w-]
  | tiktok\.com/@[^/]+/(?:video|photo)/\d
  | (?:vm|vt)\.tiktok\.com/\w
  | pinterest\.[a-z.]+/pin/
  | pin\.it/\w
  | (?:twitter|x)\.com/[^/]+/status/\d
  | facebook\.com/(?:watch|reel|[^/]+/videos)/?
  | rutube\.ru/(?:video|shorts)/\w
  | dailymotion\.com/video/\w
  | vimeo\.com/\d
  | likee\.video/@
  | soundcloud\.com/[^/]+/[^/?#]
)""", re.X | re.I)
_ie_cache: dict[str, bool] = {}
_ie_pending: set[str] = set()
_ie_classes = None


def _ie_key(url: str) -> str:
    return url.split("#")[0]


def page_downloadable(url: str):
    """Sahifadan video yuklab bo'ladimi: True / False / None (hali noma'lum - fonda tekshirilmoqda)."""
    if not url.startswith(("http://", "https://")):
        return False
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    if any(host == h or host.endswith("." + h) for h in _YT_HOSTS):
        return downloadable(url)
    if _MEDIA_RE.match(url):
        return True
    return _ie_cache.get(_ie_key(url))


def extractor_matches(url: str) -> bool:
    """yt-dlp'da shu havolaga mos (umumiy "Generic" emas) ekstraktor bormi. Og'ir (birinchi marta barcha
    ekstraktorlar yuklanadi) - fonda chaqiriladi."""
    global _ie_classes
    if _ie_classes is None:
        from yt_dlp.extractor import gen_extractor_classes
        _ie_classes = [ie for ie in gen_extractor_classes() if not ie.ie_key().lower().startswith("generic")]
    for ie in _ie_classes:
        try:
            if ie.suitable(url):
                return True
        except Exception:  # noqa: BLE001 - buzuq ekstraktor butun tekshiruvni to'xtatmasin
            continue
    return False


def check_downloadable(url: str, done) -> None:
    """page_downloadable() None bergan havolani fonda tekshirish; tugagach done(url, natija)."""
    key = _ie_key(url)
    if key in _ie_pending or key in _ie_cache:
        return
    _ie_pending.add(key)

    def ok(res):
        _ie_pending.discard(key)
        if len(_ie_cache) > 500:
            _ie_cache.clear()
        _ie_cache[key] = bool(res)
        done(url, bool(res))

    def fail(e):
        _ie_pending.discard(key)
        _ie_cache[key] = False
        append_log(f"web: extractor check failed {url[:80]}: {e!r}")
        done(url, False)

    run_async(extractor_matches, url, on_done=ok, on_error=fail)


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
# Reklama/kuzatuv domenlari (domen va uning barcha subdomenlari). Kichik va ehtiyotkor ro'yxat: saytlarning asosiy
# kontenti (YouTube, VK - userapi.com/vkuservideo, OK - mycdn.me) bu yerda yo'q.
_AD_HOSTS = frozenset((
    # Google
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "adservice.google.com",
    "imasdk.googleapis.com", "googletagservices.com", "google-analytics.com", "adservice.google.ru",
    # Yandex
    "an.yandex.ru", "yabs.yandex.ru", "mc.yandex.ru", "adfox.ru", "ads.adfox.ru", "adfox.yandex.ru",
    "yandexadexchange.net",
    # Mail.ru / VK / OK
    "top-fwz1.mail.ru", "ad.mail.ru", "rs.mail.ru", "ads.vk.com", "ad.vk.com", "r.mradx.net",
    # boshqa keng tarqalgan reklama tarmoqlari
    "amazon-adsystem.com", "adnxs.com", "criteo.com", "criteo.net", "taboola.com", "outbrain.com",
    "scorecardresearch.com", "moatads.com", "pubmatic.com", "rubiconproject.com", "openx.net", "adsrvr.org",
    "adriver.ru", "betweendigital.com", "admitad.com", "smartadserver.com", "popads.net", "propellerads.com",
    "adform.net", "mgid.com", "yieldmo.com", "quantserve.com",
))
_AD_PATHS = ("/pagead/", "/api/stats/ads", "/get_midroll_info", "/youtubei/v1/player/ad_break")


def is_ad_host(host: str) -> bool:
    """Domen yoki uning biror ota-domeni ro'yxatda (a.b.ads.vk.com -> b.ads.vk.com -> ads.vk.com ...)."""
    h = (host or "").lower().rstrip(".")
    while h:
        if h in _AD_HOSTS:
            return True
        i = h.find(".")
        if i < 0:
            return False
        h = h[i + 1:]
    return False


def is_ad_request(host: str, path: str) -> bool:
    host = (host or "").lower()
    if is_ad_host(host):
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


# Havola bosildi (oddiy chap bosish, shu oynada): xabar - internet uzilgandan keyin YouTube kabi SPA saytlar bosishga
# javob bermay "qotib" qolsa, BrowserPage manzilni o'zi to'liq ochadi.
NAV_MSG = "__yp_nav__"
_NAV_JS = r"""(function(){
if(window.__ypNav) return; window.__ypNav=1;
document.addEventListener('click', function(e){
 if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey) return;
 var a=(e.target&&e.target.closest)?e.target.closest('a[href]'):null; if(!a) return;
 if(a.target&&a.target!=='_self') return;
 var h=a.href||''; if(!/^https?:/.test(h)||h===location.href) return;
 try{console.log('%s'+h)}catch(x){}
}, true);
})();""" % NAV_MSG


def _install_scripts():
    from PySide6.QtWebEngineCore import QWebEngineScript
    col = _profile.scripts()
    for name in ("yp_guard", "yp_play", "yp_nav"):
        for old in col.find(name):
            col.remove(old)
    for name, src in (("yp_play", _PLAY_JS), ("yp_nav", _NAV_JS), ("yp_guard", guard_source())):
        sc = QWebEngineScript()
        sc.setName(name)
        sc.setSourceCode(src)
        sc.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        sc.setWorldId(APP_WORLD)
        sc.setRunsOnSubFrames(False)
        col.insert(sc)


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
            nav_clicked = Signal(str)         # havola bosildi (_NAV_JS)

            def javaScriptConsoleMessage(self, level, message, line, source):
                if message == PLAY_MSG:
                    QTimer.singleShot(0, self, self.media_play.emit)
                    return
                if message.startswith(NAV_MSG):
                    href = message[len(NAV_MSG):]
                    QTimer.singleShot(0, self, lambda h=href: self.nav_clicked.emit(h))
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
// YouTube'da faqat video sahifalari (bosh sahifadagi oldindan ko'rishlar hisobga olinmaydi); boshqa saytlar - har qanday
if(/(^|\.)youtube\.com$/.test(location.hostname)&&!/^\/(watch|shorts\/|live\/|embed\/)/.test(p)) return '0';
var vs=document.querySelectorAll('video');
for(var i=0;i<vs.length;i++){var v=vs[i]; if(!v.paused&&!v.ended&&!v.muted&&v.volume>0) return '1'}
return '0'})()"""


class BrowserPage(QWidget):
    """Ichki brauzer sahifasi: tepada boshqaruv paneli va "Yuklab olish".

    general=False - "YouTube" bo'limi (youtube.com, yangi oyna so'rovlari shu sahifada ochiladi).
    general=True - "Brauzer" bo'limining bitta yorlig'i (ui/browser.py): qidiruv tizimi sozlamadan, xatcho'plar (☆) va
    xatcho'plar sahifasi (START_URL), yangi oyna so'rovlari yangi yorliqda (new_tab_requested).
    Internet uzilsa sahifa o'rnida o'z xabarimiz ("Qayta urinish"), internet qaytsa o'zi qayta ochiladi."""
    video_playing = Signal(bool)    # video ovoz bilan o'ynayapti (boshqa ovoz manbalari pauza qilinadi)
    media_started = Signal()        # sahifada ovozli video/audio boshlandi (darhol, "play" hodisasidan)
    login_requested = Signal()      # Google kirish sahifasi ochilmoqchi bo'ldi
    new_tab_requested = Signal(str)  # general: yangi oyna/yorliq so'raldi
    title_changed = Signal(str)     # yorliq nomi uchun
    icon_changed = Signal(object)   # yorliq belgisi (QIcon)
    fullscreen_changed = Signal(bool)  # video butun ekranga chiqdi/qaytdi ("Brauzer": yorliqlar paneli yashiriladi)

    POLL_MS = 1000
    REVEAL_PX = 6        # butun ekranda: sichqoncha yuqori chetga shuncha yaqin kelsa panel chiqadi
    HIDE_MS = 2000       # sichqoncha paneldan ketgach shuncha vaqtdan keyin yashirinadi
    NET_POLL_MS = 5000   # xato xabari ko'rinib turganda internet shuncha vaqtda bir tekshiriladi
    NAV_STUCK_MS = 8000  # internet uzilgandan keyin havola bosilib, shuncha vaqtda sahifa o'zgarmasa - to'liq ochiladi
    OFFLINE_MIN_S = 5.0  # tizim shuncha vaqtdan qisqa "internet yo'q" desa (tarmoq almashishi) - sahifa yangilanmaydi
    # tarmoq xatolari (Chromium net error): sahifa o'rnida "Internet yo'q" xabari
    _NET_INTERNAL_ERRS = (-7, -15, -21)       # TIMED_OUT, SOCKET_NOT_CONNECTED, NETWORK_CHANGED

    def __init__(self, ctx, parent=None, home: str | None = None, general: bool = False):
        super().__init__(parent)
        self.ctx = ctx
        self.general = general
        self._home = home
        self.view = None
        self._pending = self.home
        self._big = True            # o'rtadagi katta aylanuvchi belgi (ochilish/manzil kiritilganda)
        self._fs = False
        self._playing = False
        self._off = 0               # ketma-ket "o'ynamayapti" javoblari (bufer/reklama almashinuvida sakramasin)
        self._start_on = False      # general: xatcho'plar sahifasi ko'rinib turibdi
        self._err_url = ""          # xato xabari: qaysi manzil ochilmadi
        self._err_kind = ""         # "net" | "crash" | ""
        self._net_busy = False
        self._offline_seen = False  # oxirgi muvaffaqiyatli yuklanishdan beri internet uzilgan
        self._offline_t = 0.0       # tizim "internet yo'q" degan payt (QNetworkInformation)
        self._nav_target = ""
        self._nav_seq = 0
        self._closing = False
        self.pip = None             # ochiq PiP oynasi (ui/pip.py)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)
        self.btn_back = button("", "Icon", "left", t("web_back"))
        self.btn_fwd = button("", "Icon", "right", t("web_forward"))
        self.btn_reload = button("", "Icon", "reload", t("web_reload"))
        self.btn_home = button("", "Icon", "home", t("browser_home") if general else t("web_home"))
        self.address = QLineEdit()
        self.address.setPlaceholderText(t("browser_address_ph") if general else t("web_address_ph"))
        self.address.setClearButtonEnabled(True)
        self.btn_star = button("", "Icon", "star", t("bm_add"))
        self.btn_star.setVisible(general)
        self.btn_pip = button("", "Icon", "pip", t("pip_open"))
        self.btn_pip.hide()                 # faqat YouTube videosi o'ynayotganda
        self.btn_dl = button(t("web_download"), "Primary", "download")
        self.dl_menu = QMenu(self)
        preset_menu(self.dl_menu, self._download)
        self.dl_menu.addSeparator()
        self.dl_menu.addAction(t("web_more_options"), self._to_links)
        self.btn_dl.setMenu(self.dl_menu)
        self.btn_settings = button("", "Icon", "settings", t("browser_settings"))
        self.btn_settings.setVisible(general)
        for w in (self.btn_back, self.btn_fwd, self.btn_reload, self.btn_home):
            bar.addWidget(w)
        bar.addWidget(self.address, 1)
        for w in (self.btn_star, self.btn_pip, self.btn_dl, self.btn_settings):
            bar.addWidget(w)
        self.msg = label(t("loading"), "Muted", wrap=True)
        self.body = QWidget()
        self.stack = QStackedLayout(self.body)
        self.stack.addWidget(self.msg)
        self.err_w = self._build_error()
        self.stack.addWidget(self.err_w)
        self.start = None
        if general:
            from .start_page import StartPage
            self.start = StartPage(ctx, self.open)
            self.stack.addWidget(self.start)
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
        m = (0, 6, 0, 0) if general else (16, 10, 16, 10)     # "Brauzer": chetlarini yorliqlar paneli beradi
        lay.setContentsMargins(*m)
        self._margins = m
        lay.setSpacing(8)
        lay.addWidget(self.bar_w)
        lay.addWidget(self.progress)
        lay.addWidget(self.body, 1)
        self.btn_back.clicked.connect(lambda: self.view and self.view.back())
        self.btn_fwd.clicked.connect(lambda: self.view and self.view.forward())
        self.btn_reload.clicked.connect(self.reload)
        self.btn_home.clicked.connect(lambda: self.open(self.home))
        self.btn_star.clicked.connect(self._toggle_bookmark)
        self.btn_pip.clicked.connect(self.open_pip)
        self.btn_settings.clicked.connect(lambda: hasattr(ctx, "open_browser_settings") and ctx.open_browser_settings())
        self.fs_timer = QTimer(self)          # faqat butun ekranda: sichqoncha holatini kuzatish
        self.fs_timer.setInterval(150)
        self.fs_timer.timeout.connect(self._fs_mouse)
        self._fs_away = 0.0
        self.address.returnPressed.connect(self._address_entered)
        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(self._poll)
        self.net_timer = QTimer(self)
        self.net_timer.setInterval(self.NET_POLL_MS)
        self.net_timer.timeout.connect(self._net_poll)
        self._nav_state()

    @property
    def home(self) -> str:
        if self._home:
            return self._home
        if self.general:
            return (self.ctx.settings.get("browser_home") or "").strip() or START_URL
        return HOME_URL

    def _build_error(self) -> QWidget:
        """Sahifa ochilmadi / yiqildi: sahifa o'rnida o'z xabarimiz (dastur uslubida) va "Qayta urinish"."""
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.addStretch(1)
        card = QFrame()
        card.setObjectName("Card")
        card.setMaximumWidth(520)
        v = QVBoxLayout(card)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(10)
        self.err_title = label("", "H2", wrap=True)
        self.err_text = label("", "Muted", wrap=True)
        self.err_state = label("", "Small", wrap=True)
        self.btn_err_retry = button(t("retry"), "Primary", "reload")
        self.btn_err_retry.clicked.connect(self.retry)
        for x in (self.err_title, self.err_text, self.err_state):
            v.addWidget(x)
        row = QHBoxLayout()
        row.addWidget(self.btn_err_retry)
        row.addStretch(1)
        v.addLayout(row)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(card, 1)
        h.addStretch(1)
        outer.addLayout(h)
        outer.addStretch(2)
        return w

    # ------------------------------------------------------------------ API
    def ensure_loaded(self):
        """Birinchi ochilganda: WebEngine shu payt yuklanadi (dastur ochilishini sekinlashtirmaydi).
        "Brauzer"ning xatcho'plar sahifasi WebEngine'siz ko'rsatiladi."""
        if self.view is None and self.general and self._pending in ("", START_URL):
            self._show_start()
            return True
        return self._create_view()

    def _create_view(self) -> bool:
        if self.view is not None:
            return True
        ok, err = available()
        if not ok:
            self.msg.setText(t("web_unavailable", e=err))
            return False
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.view = QWebEngineView(self.body)
        page = _page_class()(profile(), self.view)
        page.popups = True                  # yangi oyna/yorliq so'ralsa - Page.createWindow -> open_requested
        _settings(page)
        self.view.setPage(page)
        page.fullScreenRequested.connect(self._fullscreen)
        page.login_requested.connect(self.login_requested.emit)
        page.open_requested.connect(self._open_requested)
        page.media_play.connect(self._media_play)
        page.nav_clicked.connect(self._nav_clicked)
        page.loadingChanged.connect(self._loading_changed)
        page.renderProcessTerminated.connect(self._render_died)
        self.view.urlChanged.connect(self._url_changed)
        self.view.loadStarted.connect(self._load_started)
        self.view.loadProgress.connect(self._load_progress)
        self.view.loadFinished.connect(self._load_finished)
        self.view.titleChanged.connect(lambda s: not self._start_on and self.title_changed.emit(s))
        self.view.iconChanged.connect(lambda ic: self.icon_changed.emit(ic))
        ni = net_info()
        if ni is not None:
            ni.reachabilityChanged.connect(self._reachability)
        self.stack.addWidget(self.view)
        if not self._start_on:
            self.stack.setCurrentWidget(self.view)
        url = self._pending if self._pending not in ("", START_URL) else "about:blank"
        self.view.setUrl(QUrl(url))
        self.timer.start()
        return True

    def open(self, url: str):
        url = url or self.home
        if self.general and url == START_URL:
            self._show_start()
            return
        self._hide_error()
        self._start_on = False
        self._pending = url          # sahifa hali ochilmagan bo'lsa ham "Yuklab olish" shu manzil bilan ishlaydi
        self._big = True
        if self.view is None:
            self._create_view()
        else:
            self.view.setUrl(QUrl(url))
        self.stack.setCurrentWidget(self.view if self.view is not None else self.msg)
        self.address.setText(url)
        self._nav_state()

    def _address_entered(self):
        text = self.address.text()
        if self.general:
            self.open(to_url(text, self.ctx.settings.get("search_engine")) if text.strip() else self.home)
        else:
            self.open(to_url(text))

    def search(self, q: str):
        if media.find_urls(q):
            self.open(media.find_urls(q)[0])
        elif self.general:
            self.open(to_url(q, self.ctx.settings.get("search_engine")))
        else:
            self.open(to_url(q))

    def url(self) -> str:
        if self._start_on:
            return ""
        if self.view is None or self._pending:
            return self._pending if self._pending != START_URL else ""
        return self.view.url().toString()

    def title(self) -> str:
        if self._start_on or self.view is None:
            return t("browser_new_tab")
        return self.view.title() or self.url()

    def reload(self):
        if self._err_kind:
            self.retry()
        elif self._start_on:
            if self.start is not None:
                self.start.refresh()
        elif self.view is not None:
            self._big = True
            self.view.reload()

    def _open_requested(self, q):
        url = q.toString()
        if self.general:
            self.new_tab_requested.emit(url)
        else:
            self.open(url)

    # ------------------------------------------------------------------ xatcho'plar sahifasi (general)
    def _show_start(self):
        if self.start is None:
            return
        self._hide_error()
        self._start_on = True
        self._pending = ""
        if self.view is not None:
            self.pause()
            if self.view.url().toString() not in ("", "about:blank"):
                self.view.setUrl(QUrl("about:blank"))     # orqaga tugmasi oldingi sahifaga qaytaradi
        self.start.refresh()
        self.stack.setCurrentWidget(self.start)
        self.address.clear()
        self.big_spin.stop()
        self.progress.hide()
        self.title_changed.emit(t("browser_new_tab"))
        self._nav_state()

    def _toggle_bookmark(self):
        from app import bookmarks
        u = self.url()
        if not u:
            return
        on = bookmarks.toggle(self.ctx.settings, u, self.view.title() if self.view is not None else "")
        self.ctx.toast(t("bm_added") if on else t("bm_removed"))
        self._nav_state()

    # ------------------------------------------------------------------ yuklanish ko'rsatkichi
    def _load_started(self):
        self._nav_target = ""
        self.progress.setValue(0)
        self.progress.setVisible(not self._fs and not self._start_on)
        if self._big and not self._start_on:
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

    @property
    def fullscreen(self) -> bool:
        return self._fs

    def pause(self, pip: bool = True):
        """Sahifadagi video/audio to'xtatiladi (boshqa bo'limga o'tilganda yoki musiqa yoqilganda).
        pip - shu sahifadan ochilgan PiP oynasi ham."""
        if self.view is not None and not self.asleep():
            self.view.page().runJavaScript(
                "document.querySelectorAll('video,audio').forEach(function(m){try{m.pause()}catch(e){}});")
        if pip and self.pip is not None and self.pip.isVisible():
            self.pip.pause()

    def shutdown(self):
        self._closing = True
        self.timer.stop()
        self.net_timer.stop()
        if self.pip is not None:
            self.pip.shutdown()
            self.pip = None
        if self.view is not None:
            self.view.setUrl(QUrl("about:blank"))

    def asleep(self) -> bool:
        """Sahifa fonda o'chirilgan (Discarded/Frozen): unga JS yuborilmaydi."""
        if self.view is None:
            return False
        page = self.view.page()
        return page.lifecycleState() != type(page.lifecycleState()).Active

    def sleep(self, state: str = "Discarded"):
        """Fonga o'tishda: video to'xtatiladi, kuzatuv to'xtaydi, sahifa "Discarded" (xotira bo'shaydi).
        state="Frozen" - yengilroq (fondagi yorliqlar: JS to'xtaydi, xotira saqlanadi)."""
        self.timer.stop()
        self.net_timer.stop()
        if self._playing:
            self._playing = False
            self._off = 0
            self.video_playing.emit(False)
            self._sync_pip_btn()
        if self.view is None:
            return
        self.pause(pip=False)       # PiP alohida oyna - u o'ynayveradi
        page = self.view.page()
        LS = type(page.lifecycleState())
        if not page.isVisible():   # Qt faqat ko'rinmas sahifani Discarded qiladi (oyna yashirilgan bo'lishi kerak)
            try:
                page.setLifecycleState(getattr(LS, state))
            except Exception as e:  # noqa: BLE001 - noto'g'ri o'tish (masalan Discarded -> Frozen)
                append_log(f"web sleep {state}: {e!r}")

    def wake(self):
        if self.view is None:
            return
        page = self.view.page()
        LS = type(page.lifecycleState())
        if page.lifecycleState() != LS.Active:
            page.setLifecycleState(LS.Active)  # Discarded bo'lsa - sahifa o'zi qayta yuklanadi
        self.timer.start()
        if self._err_kind == "net":
            self.net_timer.start()

    # ------------------------------------------------------------------ internet uzilishi / sahifa yiqilishi
    def _loading_changed(self, info):
        from PySide6.QtWebEngineCore import QWebEngineLoadingInfo as L
        st = info.status()
        if st == L.LoadStatus.LoadSucceededStatus:
            if not info.isErrorPage() and info.url().toString() != "about:blank":
                self._offline_seen = False
                self._hide_error()          # sahifa baribir ochildi (orqaga/oldinga, sayt o'zi qayta urindi)
            return
        if st != L.LoadStatus.LoadFailedStatus:
            return
        dom, code = info.errorDomain(), info.errorCode()
        net = dom in (L.ErrorDomain.ConnectionErrorDomain, L.ErrorDomain.DnsErrorDomain) or (
            dom == L.ErrorDomain.InternalErrorDomain and code in self._NET_INTERNAL_ERRS)
        u = info.url().toString()
        append_log(f"web: load failed ({dom.name} {code} {info.errorString()}) {u[:100]}")
        if net and not self._start_on:
            self._offline_seen = True
            self._show_error("net", u)

    def _render_died(self, status, code):
        from PySide6.QtWebEngineCore import QWebEnginePage
        if self._closing or self.asleep() or status == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            return
        append_log(f"web: render process terminated ({status.name}, {code}) {self.url()[:100]}")
        self._show_error("crash", self.view.url().toString() if self.view is not None else self.url())

    def _show_error(self, kind: str, url: str):
        self._err_kind = kind
        if url and url != "about:blank":
            self._err_url = url
        net = kind == "net"
        self.err_title.setText(t("web_err_net_title") if net else t("web_err_crash_title"))
        self.err_text.setText(t("web_err_net_text") if net else t("web_err_crash_text"))
        self.err_state.setText(t("web_err_waiting") if net else "")
        self.err_state.setVisible(net)
        self.stack.setCurrentWidget(self.err_w)
        self.big_spin.stop()
        self.progress.hide()
        if self._playing:
            self._playing = False
            self.video_playing.emit(False)
            self._sync_pip_btn()
        if net:
            self.net_timer.start()
        else:
            self.net_timer.stop()

    def _hide_error(self):
        if not self._err_kind:
            return
        self._err_kind = ""
        self.net_timer.stop()
        if self.view is not None and not self._start_on:
            self.stack.setCurrentWidget(self.view)

    def retry(self):
        """"Qayta urinish" (yoki internet qaytdi): ochilmagan manzil qaytadan ochiladi."""
        url = self._err_url or self.url()
        self._hide_error()
        if url:
            self.open(url)

    def _net_poll(self):
        if self._net_busy or self._err_kind != "net":
            return
        from app.downloader import net_available
        try:
            host = urlparse(self._err_url).hostname or "www.google.com"
        except ValueError:
            host = "www.google.com"
        self._net_busy = True
        run_async(net_available, host, 443, 3.0, on_done=self._net_result,
                  on_error=lambda _e: setattr(self, "_net_busy", False))

    def _net_result(self, ok):
        self._net_busy = False
        if ok and self._err_kind == "net":
            append_log(f"web: network is back -> reload {self._err_url[:100]}")
            self.retry()

    def _reachability(self, r):
        """Tizim "internet bor/yo'q" deydi (QNetworkInformation). Uzilsa - belgilab qo'yiladi; qaytsa: xato xabari
        bo'lsa qayta ochiladi, sahifa video o'ynatmayotgan bo'lsa (SPA "qotgan" bo'lishi mumkin) - to'liq yangilanadi."""
        if self._closing or self.view is None:
            return
        if not is_online_state(r):
            self._offline_seen = True
            self._offline_t = time.monotonic()
            return
        long_off = bool(self._offline_t) and time.monotonic() - self._offline_t >= self.OFFLINE_MIN_S
        self._offline_t = 0.0
        if self._err_kind == "net":
            self.retry()
        elif (long_off and self._offline_seen and not self._playing and not self._start_on and not self.asleep()
              and _is_yt(self.url())):
            # faqat YouTube (SPA "qotib" qoladi); boshqa saytlarda to'liq yangilash yozilgan formani o'chirib yuborardi
            append_log(f"web: network is back -> refresh {self.url()[:100]}")
            self.reload_keep_time()

    def reload_keep_time(self):
        """Sahifani to'liq qayta ochish; YouTube videosida joriy vaqt saqlanadi (&t=)."""
        if self.view is None:
            return
        u = self.view.url().toString()
        vid = video_id(u)
        if not vid or self.asleep():
            self._big = True
            self.view.reload()
            return

        def got(sec):
            try:
                sec = int(float(sec or 0))
            except (TypeError, ValueError):
                sec = 0
            target = WATCH_URL.format(id=vid) + (f"&t={sec}s" if sec > 2 else "")
            if "list=" in u:
                m = re.search(r"[?&]list=([\w-]+)", u)
                if m:
                    target += "&list=" + m.group(1)
            self.open(target)

        self.view.page().runJavaScript(
            "(function(){var v=document.querySelector('video'); return v?String(v.currentTime||0):'0'})()", 0, got)

    def _nav_clicked(self, href: str):
        """Havola bosildi: internet uzilgan bo'lsa, sahifa NAV_STUCK_MS ichida o'zgarmasa - to'liq ochiladi."""
        if not self._offline_seen:
            return
        self._nav_target = href
        self._nav_seq += 1
        seq = self._nav_seq
        QTimer.singleShot(self.NAV_STUCK_MS, self, lambda: self._nav_check(seq))

    def _nav_check(self, seq: int):
        if seq != self._nav_seq or not self._nav_target or self.view is None or self._closing:
            return
        target, self._nav_target = self._nav_target, ""
        if self.view.url().toString() == target or self._err_kind:
            return
        append_log(f"web: navigation stuck after network loss -> open {target[:100]}")
        self.open(target)

    # ------------------------------------------------------------------ ichki
    def _poll(self):
        if self.view is not None and not self.asleep() and not self._start_on:
            self.view.page().runJavaScript(_VIDEO_JS, 0, self._got_playing)

    def _media_play(self):
        if not self._playing:
            self._playing = True
            self._off = 0
            self.video_playing.emit(True)
            self._sync_pip_btn()
        self.media_started.emit()

    def _got_playing(self, raw):
        raw = raw if isinstance(raw, str) else ""
        on = raw == "1"
        if on:
            self._off = 0
            if not self._playing:
                self._playing = True
                self.video_playing.emit(True)
                self._sync_pip_btn()
        elif self._playing:
            self._off += 1
            if self._off >= 2:
                self._playing = False
                self.video_playing.emit(False)
                self._sync_pip_btn()

    def _url_changed(self, qurl):
        u = qurl.toString()
        self._nav_target = ""
        self._pending = ""
        if u != "about:blank" and self._start_on:
            self._start_on = False                  # orqaga/oldinga: xatcho'plar sahifasidan haqiqiy sahifaga
            if not self._err_kind:
                self.stack.setCurrentWidget(self.view)
        if not self.address.hasFocus():
            self.address.setText("" if u == "about:blank" or self._start_on else u)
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
        self.btn_reload.setEnabled(bool(v) or self._start_on)
        u = self.url()
        ok = page_downloadable(u)
        if ok is None:
            ok = False
            check_downloadable(u, lambda url, _res: self._recheck(url))
        self.btn_dl.setEnabled(bool(ok))
        self.btn_dl.setToolTip("" if ok else t("web_dl_disabled_tip"))
        if self.general:
            from app import bookmarks
            on = bookmarks.is_bookmarked(self.ctx.settings, u)
            self.btn_star.setEnabled(u.startswith(("http://", "https://")))
            self.btn_star.setProperty("icon_name", "star_on" if on else "star")
            self.btn_star.setToolTip(t("bm_remove") if on else t("bm_add"))
            refresh_icon(self.btn_star)
        self._sync_pip_btn()

    def _recheck(self, url: str):
        try:
            if self.url() == url:
                self._nav_state()
        except RuntimeError:        # vidjet yopilgan
            pass

    def _sync_pip_btn(self):
        on = self._playing and bool(video_id(self.url())) and not self._fs
        if self.btn_pip.isVisibleTo(self.bar_w) != on:
            self.btn_pip.setVisible(on)

    # ------------------------------------------------------------------ tasvir ichida tasvir (PiP)
    def open_pip(self):
        """YouTube videosi kichik, doim ustida turadigan oynada (ui/pip.py) davom etadi; sahifadagisi pauza."""
        vid = video_id(self.url())
        if not vid or self.view is None:
            return

        def got(sec):
            try:
                sec = float(sec or 0)
            except (TypeError, ValueError):
                sec = 0.0
            self.pause(pip=False)
            from .pip import PipWindow
            if self.pip is None:
                self.pip = PipWindow()
                self.pip.closed.connect(self._pip_closed)
                self.pip.media_started.connect(self.media_started.emit)
            self.pip.open_video(vid, sec, self.title(), self.window().screen())

        self.view.page().runJavaScript(
            "(function(){var v=document.querySelector('video'); return v?String(v.currentTime||0):'0'})()", 0, got)

    def _pip_closed(self, vid: str, sec: float, back: bool):
        """PiP yopildi: sahifadagi video PiP'dagi joyiga o'tkaziladi; "Qaytish" bosilgan bo'lsa - davom etadi."""
        if self.view is None or self.asleep() or video_id(self.url()) != vid:
            return
        js = "var v=document.querySelector('video'); if(v){v.currentTime=%.2f;%s}" % (
            float(sec), " v.play();" if back else "")
        self.view.page().runJavaScript(js)
        if back and hasattr(self.ctx, "bring_to_front"):
            self.ctx.bring_to_front()

    def _fullscreen(self, req):
        req.accept()
        win = self.window()
        if req.toggleOn():
            self._fs_max = win.isMaximized()
            self._fs = True
            self.ctx.set_immersive(True)
            self.set_bar_overlay(True)
            self.fullscreen_changed.emit(True)
            win.showFullScreen()
        else:
            self._fs = False
            self.set_bar_overlay(False)
            self.fullscreen_changed.emit(False)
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
            self.lay.setContentsMargins(*self._margins)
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
        if not url or page_downloadable(url) is False:
            self.ctx.toast(t("web_dl_no_video"), error=True)
            return
        vid = video_id(url)
        if vid and "list=" not in url:
            url = WATCH_URL.format(id=vid)      # ortiqcha parametrlarsiz (t=, pp= ...)
        self.ctx.toast(t("web_analyzing"))
        try:
            site = (urlparse(url).hostname or "").removeprefix("www.")
        except ValueError:
            site = ""

        def done(res):
            items = res.get("items") or []
            if not items:
                self.ctx.toast(t("web_dl_no_video"), error=True)
                return
            jobs = [media.with_opts(m, opts) for m in items]
            name = res.get("title") if res.get("playlist") else (jobs[0].uploader or site or "YouTube")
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
    - O'yin qotsa (STALL_S), xato chiqsa (YouTube "Something went wrong") yoki video topilmasa - o'sha joydan qayta
      ochiladi, bir qo'shiq uchun jami MAX_RETRY urinish: 1) qisqa kutib qayta yuklash (sahifa xatosida - boshqa
      manba), 2) boshqa manba, 3) yangi (toza) sahifa va reklama filtrisiz. Bo'lmasa - failed (pleer keyingi
      qo'shiqqa o'tadi). Cheksiz qayta yuklash yo'q.
    - Sahifa ochilmasa: internet tekshiriladi - yo'q bo'lsa "Internet kutilmoqda" (NET_WAIT_S gacha, oraliq uzayib
      boradi), internet bor bo'lsa - bu ham urinish hisoblanadi.
    - preload(): keyingi qo'shiq ikkinchi yashirin sahifada tayyorlanadi (oraliqda pauza bo'lmaydi).
    """
    state = Signal(dict)       # {t, d (soniya), paused, ended, ad, err} yoki {net: True} / {retry: True}
    ended = Signal()
    failed = Signal(str)

    POLL_MS = 500
    URLS = (MUSIC_URL, WATCH_URL)
    STALL_S = 8.0              # o'ynashi kerak, lekin vaqt siljimayapti
    START_S = 20.0             # sahifa ochilgandan keyin video boshlanishi uchun
    MAX_RETRY = 3                     # bir qo'shiq uchun jami urinishlar (o'ynab turgandan keyin ham qayta boshlanmaydi)
    RETRY_DELAYS = (2.0, 5.0, 8.0)    # YouTube "Nimadir xato ketdi" - darhol qayta urinish yordam bermaydi
    NET_DELAYS = (4.0, 8.0, 15.0, 30.0)   # internet kutilganda qayta urinish oraliqlari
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
        self._net_tries = 0
        self._why = ""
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
        page.loadingChanged.connect(lambda info, p=page: self._loading(p, info))
        page.loadFinished.connect(lambda ok, p=page: self._loaded(p, ok))
        return page

    @staticmethod
    def _loading(page, info):
        """Bekor qilingan yuklanish (yangi manzil ochildi, ERR_ABORTED) - xato emas: _loaded uni o'tkazib yuboradi."""
        from PySide6.QtWebEngineCore import QWebEngineLoadingInfo as L
        if info.status() == L.LoadStatus.LoadFailedStatus:
            page.yp_aborted = info.errorCode() == -3
            if not page.yp_aborted:
                append_log(f"music player: page error {info.errorCode()} {info.errorString()} "
                           f"{info.url().toString()[:60]}")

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

    def _reopen(self, why: str, fresh: bool = False):
        """Shu qo'shiq o'sha joyidan qayta ochiladi. fresh - eski sahifa tashlanib, yangisi yaratiladi
        (YouTube sahifasining o'zi "buzilib" qolgan bo'lsa)."""
        self._seek_to = max(0.0, self._last_t - 1) if self._last_t > 0 else self._seek_to
        now = time.monotonic()
        self._load_t = self._prog_t = now
        self._started = False
        self._paused_since = 0.0
        self._from_t = self._seek_to
        if fresh and self.page is not None:
            old, self.page = self.page, None
            old.setUrl(QUrl("about:blank"))
            old.deleteLater()
        append_log(f"music player: {why} -> reload {self.vid} at {self._seek_to:.0f}s"
                   f"{' (fresh page)' if fresh else ''} ({self._urls[self._src][:40]})")
        self._ensure().setUrl(QUrl(self._urls[self._src]))
        self.timer.start()

    def _recover(self, why: str, page_error: bool = False):
        """Qotish/xato: qayta urinish, bo'lmasa failed (pleer keyingi qo'shiqqa o'tadi).
        Bir qo'shiq uchun jami MAX_RETRY urinish (o'ynab turib yana buzilsa ham hisob davom etadi - cheksiz
        qayta yuklash yo'q). 1-urinish: shu manba (sahifa xatosida - boshqa), 2-: boshqa manba,
        oxirgisi: yangi sahifa va reklama filtrisiz. Kutish RETRY_DELAYS bo'yicha uzayadi."""
        self._retries += 1
        self._gen += 1             # eski kechiktirilgan ishlar va javoblar bekor
        self.timer.stop()
        pos = f"{self._last_t:.0f}s" if self._last_t > 0 else "start"
        if self._retries > self.MAX_RETRY:
            append_log(f"music player: gave up {self.vid} after {self.MAX_RETRY} attempts (last: {why}, at {pos}, "
                       f"src {self._urls[self._src][:40] if self._urls else '-'})")
            self.want = False
            self.failed.emit(t("player_gave_up", e=why))
            return
        if len(self._urls) > 1 and (page_error or self._retries >= 2):
            self._src = (self._src + 1) % len(self._urls)
        last = self._retries == self.MAX_RETRY
        if last and _cfg["adblock"]:
            bypass_adblock(self.BYPASS_S)
        delay = self.RETRY_DELAYS[min(self._retries, len(self.RETRY_DELAYS)) - 1]
        append_log(f"music player: attempt {self._retries}/{self.MAX_RETRY} {self.vid} in {delay:.0f}s: "
                   f"reason={why!r} page_error={page_error} at {pos} -> {self._urls[self._src][:40]}"
                   f"{' (fresh page)' if last else ''}{' (adblock off)' if last and _cfg['adblock'] else ''}")
        self._why = why
        self.state.emit({"retry": True})
        gen = self._gen
        QTimer.singleShot(int(delay * 1000), lambda: gen == self._gen and self._reopen(why, fresh=last))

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
        if not ok and getattr(page, "yp_aborted", False):
            page.yp_aborted = False
            return
        if ok:
            self._net_since = 0.0
            self._net_tries = 0
            apply_segments(page, self.vid)
            return
        # sahifa ochilmadi: internet bormi? Yo'q - kutiladi; bor - YouTube sahifasi muammosi (urinish hisoblanadi)
        self._gen += 1
        gen = self._gen
        self.timer.stop()
        self.state.emit({"net": True})
        from app.downloader import net_available
        run_async(net_available, "www.youtube.com", 443, 4.0,
                  on_done=lambda online: gen == self._gen and self._load_failed(bool(online), url),
                  on_error=lambda _e: gen == self._gen and self._load_failed(False, url))

    def _load_failed(self, online: bool, url: str):
        if not self.vid:
            return
        if online:
            self._net_since = 0.0
            self._recover("page load failed (internet ok)", page_error=True)
            return
        now = time.monotonic()
        if not self._net_since:
            self._net_since = now
        if now - self._net_since > self.NET_WAIT_S:
            append_log(f"music player: gave up {self.vid}: no internet for {self.NET_WAIT_S:.0f}s")
            self.want = False
            self.failed.emit(t("web_load_failed"))
            return
        delay = self.NET_DELAYS[min(self._net_tries, len(self.NET_DELAYS) - 1)]
        self._net_tries += 1
        append_log(f"music player: page load failed {self.vid} (no internet, waited {now - self._net_since:.0f}s)"
                   f" -> retry in {delay:.0f}s ({url[:40]})")
        self.state.emit({"net": True})
        gen = self._gen
        QTimer.singleShot(int(delay * 1000), lambda: gen == self._gen and self.vid and self._reopen("network"))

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
