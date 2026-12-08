"""Ichki brauzer: manzil yordamchilari va musiqa pleerining "dvigateli" (WebAudio) YouTube'ga o'xshash lokal
sahifada: holat, to'xtatish/davom, o'tkazish, ovoz, reklamani o'tkazib yuborish, tugash va xato."""
import os
import shutil
import subprocess
import tempfile
import time

import pytest

from ui import web


def test_video_id_and_downloadable():
    assert web.video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10") == "dQw4w9WgXcQ"
    assert web.video_id("https://youtu.be/dQw4w9WgXcQ?si=x") == "dQw4w9WgXcQ"
    assert web.video_id("https://m.youtube.com/shorts/abcDEF12345") == "abcDEF12345"
    assert web.video_id("https://www.youtube.com/") == "" and web.video_id("https://example.com/watch?v=abcdefg") == ""
    assert web.downloadable("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert web.downloadable("https://www.youtube.com/playlist?list=PL1")
    assert not web.downloadable("https://www.youtube.com/") and not web.downloadable("about:blank")
    assert web.downloadable("https://www.tiktok.com/@a/video/1")


def test_to_url():
    assert web.to_url("") == web.HOME_URL
    assert web.to_url("https://vk.com/x") == "https://vk.com/x"
    assert web.to_url("tiktok.com/@a") == "https://tiktok.com/@a"
    assert web.to_url("Bojalar yangi") == "https://www.youtube.com/results?search_query=Bojalar+yangi"


_PAGE = """<html><body><div id="movie_player" class="html5-video-player">
<video id="v" src="a.webm" autoplay></video></div>
<div class="ytp-error" style="display:none">Video unavailable</div>
<button class="ytp-skip-ad-button" style="display:none" onclick="window.skipped=(window.skipped||0)+1">Skip</button>
</body></html>"""


def _wait(app, cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


@pytest.fixture(scope="module")
def page_dir():
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg yo'q")
    d = tempfile.mkdtemp()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=15:duration=4",
                    "-f", "lavfi", "-i", "sine=duration=4", "-c:v", "libvpx-vp9", "-deadline", "realtime",
                    "-c:a", "libopus", "-shortest", os.path.join(d, "a.webm")], check=True)
    with open(os.path.join(d, "p.html"), "w") as f:
        f.write(_PAGE)
    return d


@pytest.fixture
def audio(page_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    a = web.WebAudio()
    a.POLL_MS = 200
    a.timer.setInterval(200)
    ev = {"states": [], "ended": 0, "failed": []}
    a.state.connect(ev["states"].append)
    a.ended.connect(lambda: ev.__setitem__("ended", ev["ended"] + 1))
    a.failed.connect(ev["failed"].append)
    a.load("abcdefghijk", QUrl.fromLocalFile(os.path.join(page_dir, "p.html")).toString())
    yield app, a, ev
    a.stop()


def test_webaudio_controls(audio):
    app, a, ev = audio
    assert _wait(app, lambda: ev["states"] and ev["states"][-1]["t"] > 0.5), ev["states"][-3:]
    st = ev["states"][-1]
    assert 3.5 < st["d"] < 4.5 and not st["paused"] and not st["ad"] and a.playing
    a.pause()
    assert _wait(app, lambda: ev["states"][-1]["paused"])
    a.set_volume(0.3)
    a.seek(2.5)
    a.play()
    assert _wait(app, lambda: not ev["states"][-1]["paused"] and ev["states"][-1]["t"] >= 2.5)
    vol = []
    a.page.runJavaScript("document.getElementById('v').volume", 0, vol.append)
    assert _wait(app, lambda: vol) and abs(vol[0] - 0.3) < 0.01
    assert _wait(app, lambda: ev["ended"] == 1, 10)
    app.processEvents()
    assert ev["ended"] == 1 and not ev["failed"]


def test_webaudio_ad_skip_and_error(audio):
    app, a, ev = audio
    a.MAX_RETRY = 0                      # qayta urinishsiz: xato darhol bildiriladi
    assert _wait(app, lambda: ev["states"])
    a.page.runJavaScript("document.getElementById('movie_player').classList.add('ad-showing');"
                         "document.querySelector('.ytp-skip-ad-button').style.display='block';")
    assert _wait(app, lambda: ev["states"][-1].get("ad"))
    skipped = []
    assert _wait(app, lambda: (a.page.runJavaScript("window.skipped||0", 0, skipped.append), skipped and skipped[-1])[1])
    a.page.runJavaScript("document.getElementById('movie_player').classList.remove('ad-showing');"
                         "document.querySelector('.ytp-error').style.display='block';")
    assert _wait(app, lambda: ev["failed"]) and ev["failed"][0] == "Video unavailable"


def test_webaudio_error_reloads_and_continues(audio):
    """Xato chiqsa - sahifa qayta ochiladi va o'yin davom etadi (failed yo'q)."""
    app, a, ev = audio
    assert _wait(app, lambda: ev["states"] and ev["states"][-1].get("t", 0) > 0.3)
    a.page.runJavaScript("document.querySelector('.ytp-error').style.display='block';")
    assert _wait(app, lambda: any(s.get("retry") for s in ev["states"]))
    n = len(ev["states"])
    assert _wait(app, lambda: any(s.get("t", 0) > 0.3 and not s.get("err") for s in ev["states"][n:]))
    assert not ev["failed"]


def test_webaudio_stop_frees_page(audio):
    app, a, ev = audio
    assert _wait(app, lambda: ev["states"])
    a.stop()
    assert _wait(app, lambda: a.page.url().toString() == "about:blank") and not a.timer.isActive() and a.vid == ""


def test_watchdog_stall_resume_and_seek():
    """Nazoratchi: o'zi pauza bo'lsa qayta yoqadi, vaqt siljimasa qayta yuklaydi, tiklashda joyiga o'tadi."""
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.instance() or QGuiApplication([])
    a = web.WebAudio()
    js, rec = [], []
    a._js = js.append
    a._recover = rec.append
    a.vid, a.want = "abcdefghijk", True
    a._reset_watch(seek=42)
    st = {"t": 0, "d": 200, "paused": False, "ended": False, "ad": False}
    a.check(st, 100.0)
    assert any("currentTime=42" in c for c in js)            # tiklangan joyga o'tdi
    a.check(dict(st, t=42.0), 101.0)
    a.check(dict(st, t=43.0), 102.0)
    assert a._started and not rec
    a.check(dict(st, t=43.0), 102.0 + a.STALL_S + 0.1)       # vaqt siljimadi
    assert rec == ["stall"]
    # biz to'xtatmagan pauza -> qayta play()
    js.clear()
    a._prog_t = 200.0
    a.check(dict(st, t=50.0, paused=True), 200.0)
    a.check(dict(st, t=50.0, paused=True), 200.0 + a.RESUME_S + 0.1)
    assert any("play()" in c for c in js)
    # foydalanuvchi pauza qilgan - tegilmaydi
    js.clear()
    rec.clear()
    a.want = False
    a.check(dict(st, t=50.0, paused=True), 500.0)
    a.check(dict(st, t=50.0, paused=True), 600.0)
    assert not js and not rec
    # reklama vaqtida qotish hisoblanmaydi
    a.want = True
    a.check(dict(st, t=50.0, ad=True), 700.0)
    a.check(dict(st, t=50.0, ad=True), 720.0)
    assert not rec


def test_webaudio_fallback_source(page_dir, tmp_path, monkeypatch):
    """Birinchi manbada video yo'q (music.youtube.com ochilmadi) - zaxira manbaga o'tadi."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    empty = os.path.join(page_dir, "empty.html")
    with open(empty, "w") as f:
        f.write("<html><body>no video</body></html>")
    a = web.WebAudio()
    a.URLS = (QUrl.fromLocalFile(empty).toString() + "?v={id}",
              QUrl.fromLocalFile(os.path.join(page_dir, "p.html")).toString() + "?v={id}")
    a.START_S = 1.0
    a.timer.setInterval(200)
    states, failed = [], []
    a.state.connect(states.append)
    a.failed.connect(failed.append)
    a.load("abcdefghijk")
    assert _wait(app, lambda: any(s.get("t", 0) > 0.3 for s in states), 25), states[-3:]
    assert a._src == 1 and "p.html" in a.page.url().toString() and not failed
    a.stop()


def test_webaudio_preload_swap(page_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    a = web.WebAudio()
    a.URLS = (QUrl.fromLocalFile(os.path.join(page_dir, "p.html")).toString() + "?v={id}",)
    a.timer.setInterval(200)
    states = []
    a.state.connect(states.append)
    a.load("aaaaaaaaaaa")
    assert _wait(app, lambda: states and states[-1].get("t", 0) > 0.2)
    first = a.page
    a.preload("bbbbbbbbbbb")
    assert _wait(app, lambda: a.pre_ready)
    spare = a.spare
    res = []
    assert _wait(app, lambda: (spare.runJavaScript("var v=document.querySelector('video'); (v.paused&&v.muted)?'1':'0'",
                                                   0, res.append), res and res[-1] == "1")[1])  # ovozsiz, pauzada
    a.load("bbbbbbbbbbb")
    assert a.page is spare and a.spare is first and a.pre_vid == ""
    n = len(states)
    assert _wait(app, lambda: any(not s.get("paused", True) for s in states[n:]))
    a.stop()


def test_guard_adblock_and_sponsorblock(page_dir, tmp_path, monkeypatch):
    """Profil skripti: SponsorBlock qismi o'tkaziladi; reklama ovozsiz va oxiriga o'tkaziladi."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    web.configure(True, False, [])
    try:
        a = web.WebAudio()
        a.timer.setInterval(200)
        states = []
        a.state.connect(states.append)
        a.load("abcdefghijk", QUrl.fromLocalFile(os.path.join(page_dir, "p.html")).toString() + "?v=abcdefghijk")
        assert _wait(app, lambda: states and states[-1].get("t", 0) > 0.1)
        web.set_segments(a.page, "abcdefghijk", [[0.8, 3.0]])
        assert _wait(app, lambda: states[-1].get("t", 0) >= 0.8)
        t0 = time.time()
        assert _wait(app, lambda: states[-1].get("t", 0) >= 2.9, 5)
        assert time.time() - t0 < 1.5                          # oddiy o'ynasa ~2.1 s ketardi
        a.pause()
        a.page.runJavaScript("document.getElementById('movie_player').classList.add('ad-showing');"
                             "document.getElementById('v').currentTime=0.5;")
        res = []
        assert _wait(app, lambda: (a.page.runJavaScript(
            "(function(){var v=document.getElementById('v'); return (v.muted?'m':'')+(v.currentTime>3.5?'e':'')})()",
            0, res.append), res and res[-1] == "me")[1]), res[-3:]
        a.page.runJavaScript("document.getElementById('movie_player').classList.remove('ad-showing');")
        assert _wait(app, lambda: (a.page.runJavaScript("document.getElementById('v').muted?'m':''", 0,
                                                        res.append), res[-1] == "")[1])
        a.stop()
    finally:
        web.configure(False, False, [])


def test_ad_and_login_urls():
    assert web.is_ad_request("googleads.g.doubleclick.net", "/pagead/id")
    assert web.is_ad_request("www.youtube.com", "/pagead/viewthroughconversion/1")
    assert web.is_ad_request("www.youtube.com", "/api/stats/ads")
    assert not web.is_ad_request("www.youtube.com", "/watch")
    assert not web.is_ad_request("rr1---sn-abc.googlevideo.com", "/videoplayback")
    assert web.is_login_url("https://accounts.google.com/ServiceLogin?service=youtube")
    assert web.is_login_url("https://accounts.google.com/v3/signin/identifier?x=1")
    assert not web.is_login_url("https://accounts.google.com/RotateCookiesPage")
    assert not web.is_login_url("https://www.youtube.com/signin")
    # Google'ning yashirin (passive) tekshiruvi - darhol saytga qaytadi, to'xtatilmaydi
    assert not web.is_login_url("https://accounts.google.com/ServiceLogin?passive=true&continue=https://www.youtube.com/")
    assert not web.is_login_url("https://accounts.google.com/ServiceLogin?service=youtube&passive=1209600&continue=x")
    assert web.is_login_url("https://accounts.google.com/ServiceLogin?passive=false&continue=x")
    assert web.is_login_url("https://accounts.google.com/signup/v2?flowName=x")


def test_play_script_ignores_previews_and_muted():
    from ui import web
    js = web._PLAY_JS
    assert web.PLAY_MSG in js
    # oldindan ko'rish konteynerlari va youtube.com'da tomosha sahifasidan boshqa yo'llar hisobga olinmaydi
    for sel in ("ytd-video-preview", "#inline-preview-player"):
        assert sel in js
    assert "watch|shorts" in js and "m.muted" in js and "__ypAud" in js


def test_login_navigation_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    page = web._page_class()(web.profile())
    hits = []
    page.login_requested.connect(lambda: hits.append(1))
    page.setUrl(QUrl("https://accounts.google.com/ServiceLogin?service=youtube"))
    assert _wait(app, lambda: hits, 10)
    page.deleteLater()


def test_login_cookie_sync(tmp_path, monkeypatch):
    from app import browser_login as bl
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    web.profile()
    monkeypatch.setattr(web, "web_dir", lambda: str(tmp_path / "web"))
    path = str(tmp_path / "c.txt")
    bl.write_netscape([
        {"name": "SAPISID", "value": "abc", "domain": ".youtube.com", "path": "/", "expires": 2000000000,
         "secure": True, "httpOnly": False},
        {"name": "SID", "value": "x", "domain": ".google.com", "path": "/", "expires": 2000000000, "secure": True,
         "httpOnly": True},
        {"name": "other", "value": "y", "domain": ".example.com", "path": "/", "expires": 0}], path)
    got = bl.read_netscape(path)
    assert [c["name"] for c in got] == ["SAPISID", "SID"] and got[1]["httpOnly"] and got[0]["secure"]
    added = []
    web.profile().cookieStore().cookieAdded.connect(lambda c: added.append(bytes(c.name()).decode()))
    assert web.set_login_file(path) is True
    page = web._page_class()(web.profile())           # tarmoq konteksti sahifa bilan boshlanadi (ilovadagidek)
    from PySide6.QtCore import QUrl
    page.setUrl(QUrl("about:blank"))
    assert _wait(app, lambda: {"SAPISID", "SID"} <= set(added), 10), added
    assert web.set_login_file(path) is False                     # fayl o'zgarmagan - qayta qo'yilmaydi
    assert os.path.isfile(tmp_path / "web" / "login_sync.txt")
    assert web.set_login_file("") is True                        # chiqildi - profil kukilari tozalanadi
    assert not os.path.exists(tmp_path / "web" / "login_sync.txt")
    assert web.set_login_file("") is False
    page.deleteLater()
