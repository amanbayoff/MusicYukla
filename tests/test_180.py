"""1.8.0: xatcho'plar, reklama domenlari, "Yuklab olish" tugmasi (sahifa yuklanadimi), manzil satri va qidiruv
tizimlari, tezlik chegarasi ishlayotgan yuklashlarga, run_async o'chirilgan vidjetga, sozlamalar, matnlar."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from app import bookmarks, downloader  # noqa: E402
from app.config import Settings  # noqa: E402
from ui import web  # noqa: E402


class _S(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


# ---------------------------------------------------------------- xatcho'plar
def test_bookmarks_defaults_toggle_move_remove():
    s = _S()
    assert [b["url"] for b in bookmarks.load(s)] == [b["url"] for b in bookmarks.DEFAULTS]
    assert bookmarks.is_bookmarked(s, "https://youtube.com")          # www. va oxirgi "/" farq qilmaydi
    assert not bookmarks.is_bookmarked(s, "") and not bookmarks.is_bookmarked(s, "https://example.com/")
    assert bookmarks.toggle(s, "https://example.com/a?x=1", "  Misol  ") is True
    assert s["bookmarks_set"] and bookmarks.load(s)[-1] == {"title": "Misol", "url": "https://example.com/a?x=1"}
    assert bookmarks.is_bookmarked(s, "https://www.example.com/a/?x=1")
    assert not bookmarks.is_bookmarked(s, "https://example.com/a?x=2")
    assert bookmarks.toggle(s, "https://example.com/a?x=1") is False
    assert not bookmarks.is_bookmarked(s, "https://example.com/a?x=1")
    assert bookmarks.toggle(s, "about:blank") is False and bookmarks.toggle(s, "file:///c:/x") is False
    bookmarks.toggle(s, "https://nameless.example/")                  # nomsiz - domen nomi
    assert bookmarks.load(s)[-1]["title"] == "nameless.example"
    first = bookmarks.load(s)[0]["url"]
    assert bookmarks.move(s, 0, -1) == 0                               # chegaradan tashqari - o'zgarmaydi
    assert bookmarks.move(s, 0, 1) == 1 and bookmarks.load(s)[1]["url"] == first
    n = len(bookmarks.load(s))
    bookmarks.remove(s, 1)
    bookmarks.remove(s, 99)
    assert len(bookmarks.load(s)) == n - 1 and not bookmarks.is_bookmarked(s, first)
    bookmarks.save(s, [])
    assert bookmarks.load(s) == []                                    # foydalanuvchi hammasini o'chirdi - bo'sh


def test_bookmarks_load_skips_bad_and_limits(tmp_path):
    s = _S(bookmarks_set=True, bookmarks=[{"url": "javascript:alert(1)"}, "x", {"title": "", "url": "http://a.uz/"},
                                          {"title": "T" * 200, "url": "https://b.uz/"}])
    items = bookmarks.load(s)
    assert [x["url"] for x in items] == ["http://a.uz/", "https://b.uz/"]
    assert items[0]["title"] == "http://a.uz/" and len(items[1]["title"]) == 80
    bookmarks.save(s, [{"title": str(i), "url": f"https://x{i}.uz/"} for i in range(bookmarks.MAX + 5)])
    assert len(bookmarks.load(s)) == bookmarks.MAX
    st = Settings(str(tmp_path / "settings.json"))                     # haqiqiy sozlamalarda saqlanadi
    assert bookmarks.toggle(st, "https://ok.ru/video/1", "Video")
    assert bookmarks.is_bookmarked(Settings(str(tmp_path / "settings.json")), "https://ok.ru/video/1")


def test_settings_browser_defaults_and_bad_engine(tmp_path):
    p = tmp_path / "settings.json"
    s = Settings(str(p))
    assert s.get("search_engine") == "google" and s.get("browser_home") == "" and s.get("bookmarks") == []
    s.set("search_engine", "bing")
    assert Settings(str(p)).get("search_engine") == "google"


# ---------------------------------------------------------------- reklama domenlari
def test_is_ad_host_and_request():
    for h in ("doubleclick.net", "x.y.doubleclick.net", "AN.Yandex.RU", "mc.yandex.ru.", "ads.vk.com", "a.ads.vk.com",
              "top-fwz1.mail.ru", "cdn.taboola.com", "adfox.ru"):
        assert web.is_ad_host(h), h
    for h in ("", "yandex.ru", "vk.com", "userapi.com", "mycdn.me", "www.youtube.com", "notdoubleclick.net",
              "doubleclick.net.example.com", "mail.ru", "ok.ru", "googlevideo.com"):
        assert not web.is_ad_host(h), h
    assert web.is_ad_request("pagead2.googlesyndication.com", "/x")
    assert web.is_ad_request("www.youtube.com", "/pagead/conversion") and web.is_ad_request("www.youtube.com", "/api/stats/ads")
    assert not web.is_ad_request("www.youtube.com", "/watch") and not web.is_ad_request("vk.com", "/pagead/")


# ---------------------------------------------------------------- manzil satri
def test_to_url_engines_and_hosts():
    assert web.to_url("salom dunyo", "google") == "https://www.google.com/search?q=salom+dunyo"
    assert web.to_url("salom", "yandex") == "https://yandex.ru/search/?text=salom"
    assert web.to_url("salom", "duckduckgo") == "https://duckduckgo.com/?q=salom"
    assert web.to_url("salom", "noma'lum") == "https://www.google.com/search?q=salom"
    assert web.to_url("salom") == "https://www.youtube.com/results?search_query=salom"   # YouTube bo'limi
    assert web.to_url("ok.ru/video/12", "google") == "https://ok.ru/video/12"
    assert web.to_url("localhost.uz:8080/a", "google") == "https://localhost.uz:8080/a"
    assert web.to_url("ftp://x.uz", "google") == "ftp://x.uz"
    assert web.to_url("a.b c", "google").startswith("https://www.google.com/search?q=")


# ---------------------------------------------------------------- "Yuklab olish": sahifa yuklanadimi
def test_page_downloadable_known_patterns():
    pd = web.page_downloadable
    assert pd("") is False and pd("about:blank") is False and pd("yuklapro:start") is False
    assert pd("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is True
    assert pd("https://www.youtube.com/") is False and pd("https://m.youtube.com/feed/subscriptions") is False
    assert pd("https://www.youtube.com/playlist?list=PL1") is True
    for u in ("https://ok.ru/video/123", "https://m.ok.ru/live/5", "https://vk.com/video-1_2", "https://vkvideo.ru/clip-1_2",
              "https://vk.com/feed?z=video-1_2", "https://www.instagram.com/reel/AbC/", "https://www.instagram.com/p/x1",
              "https://www.tiktok.com/@a.b/video/1", "https://vt.tiktok.com/ZSabc/", "https://pin.it/abc",
              "https://ru.pinterest.com/pin/123/", "https://x.com/u/status/1", "https://www.facebook.com/watch/?v=1",
              "https://rutube.ru/video/abc/", "https://vimeo.com/123", "https://soundcloud.com/a/b"):
        assert pd(u) is True, u
    web._ie_cache.pop("https://example.com/about", None)
    assert pd("https://example.com/about") is None                     # noma'lum - fonda tekshiriladi
    assert pd("https://ok.ru/") is None and pd("https://www.instagram.com/") is None


def test_extractor_matches_and_background_check():
    assert web.extractor_matches("https://www.bilibili.com/video/BV1xx411c7mD")
    assert not web.extractor_matches("https://example.com/about")
    from PySide6.QtCore import QCoreApplication
    app = QCoreApplication.instance() or QCoreApplication([])
    url = "https://example.org/page#top"
    web._ie_cache.pop("https://example.org/page", None)
    got = []
    web.check_downloadable(url, lambda u, ok: got.append((u, ok)))
    web.check_downloadable(url, lambda u, ok: got.append(("dup", ok)))   # bir vaqtda ikkinchisi yo'q
    end = time.time() + 30
    while not got and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert got == [(url, False)] and web.page_downloadable("https://example.org/page#x") is False
    web.check_downloadable(url, lambda u, ok: got.append(("cached", ok)))   # natija eslab qolingan
    app.processEvents()
    assert len(got) == 1


# ---------------------------------------------------------------- tezlik chegarasi ishlayotgan yuklashlarga
@pytest.fixture
def _rate():
    old = downloader.RATE_LIMIT
    yield
    downloader.RATE_LIMIT = old
    downloader._live_opts.clear()


def test_rate_limit_applies_live(_rate):
    downloader.set_rate_limit(0, 1)
    a, b = {"x": 1}, {}
    with downloader.rate_tracked(a) as got, downloader.rate_tracked(b):
        assert got is a and len(downloader._live_opts) == 2
        downloader.set_rate_limit(1024, 2)
        assert a["ratelimit"] == b["ratelimit"] == 512 * 1024
        downloader.set_rate_limit(0, 2)
        assert "ratelimit" not in a and "ratelimit" not in b
        downloader.set_rate_limit(300, 1)
    assert downloader._live_opts == [] and a["ratelimit"] == 300 * 1024
    downloader.set_rate_limit(100, 1)
    assert a["ratelimit"] == 300 * 1024                                 # tugagan yuklashga endi tegilmaydi


def test_rate_tracked_removes_on_error_and_by_identity(_rate):
    a, b = {}, {}                                    # teng (==) lug'atlar: o'chirish aynan o'zini (is) olib tashlaydi
    with downloader.rate_tracked(a):
        with pytest.raises(RuntimeError):
            with downloader.rate_tracked(b):
                raise RuntimeError("x")
        assert len(downloader._live_opts) == 1 and downloader._live_opts[0] is a
    assert downloader._live_opts == []


def test_ytdlp_downloader_reads_live_params(_rate):
    """yt-dlp FileDownloader YoutubeDL.params lug'atining o'zini ishlatadi - o'zgartirish ishlayotgan yuklashga yetadi."""
    import yt_dlp
    from yt_dlp.downloader.http import HttpFD
    opts = {"quiet": True}
    with downloader.rate_tracked(opts), yt_dlp.YoutubeDL(opts) as ydl:
        fd = HttpFD(ydl, ydl.params)
        assert ydl.params is opts and fd.params is opts
        downloader.set_rate_limit(64, 1)
        assert fd.params.get("ratelimit") == 64 * 1024


# ---------------------------------------------------------------- run_async: o'chirilgan vidjet
def test_run_async_skips_deleted_owner():
    import shiboken6
    from PySide6.QtCore import QCoreApplication, QObject
    from ui import async_util
    app = QCoreApplication.instance() or QCoreApplication([])

    class Owner(QObject):
        def __init__(self):
            super().__init__()
            self.got = []

        def done(self, v):
            self.got.append(v)

    alive, dead = Owner(), Owner()
    async_util.run_async(lambda: 7, on_done=alive.done)
    async_util.run_async(lambda: 8, on_done=dead.done)
    shiboken6.delete(dead)
    end = time.time() + 10
    while async_util._active and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert alive.got == [7] and not async_util._active


def test_safe_wrapper_swallows_only_deleted_errors():
    from ui import async_util

    def gone(_v):
        raise RuntimeError("Internal C++ object (QLabel) already deleted.")

    def other(_v):
        raise RuntimeError("boshqa xato")

    assert async_util._safe(gone)(1) is None
    with pytest.raises(RuntimeError):
        async_util._safe(other)(1)
    assert async_util._safe(lambda v: v + 1)(1) == 2


# ---------------------------------------------------------------- matnlar
def test_i18n_180_keys_and_ytm_removed():
    from app.i18n import STRINGS
    for k in ("nav_browser", "browser_search_ph", "browser_tabs_limit", "bm_add", "bm_remove", "pip_open",
              "web_err_net_title", "web_err_crash_title", "web_dl_disabled_tip", "web_file_started", "web_files",
              "s_browser_home", "s_search_engine", "browser_clear_cookies_q", "player_gave_up", "player_skip_next",
              "engine_google", "engine_yandex", "engine_duckduckgo"):
        assert STRINGS[k]["uz"] and STRINGS[k]["ru"], k
    for k in ("nav_ytmusic", "ytm_search_ph", "player_ytm"):
        assert k not in STRINGS
    from app.config import SEARCH_ENGINES
    assert set(web.SEARCH_URLS) == set(SEARCH_ENGINES)
