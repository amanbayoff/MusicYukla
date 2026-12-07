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
    assert _wait(app, lambda: ev["states"])
    a.page.runJavaScript("document.getElementById('movie_player').classList.add('ad-showing');"
                         "document.querySelector('.ytp-skip-ad-button').style.display='block';")
    assert _wait(app, lambda: ev["states"][-1]["ad"])
    skipped = []
    assert _wait(app, lambda: (a.page.runJavaScript("window.skipped||0", 0, skipped.append), skipped and skipped[-1])[1])
    a.page.runJavaScript("document.getElementById('movie_player').classList.remove('ad-showing');"
                         "document.querySelector('.ytp-error').style.display='block';")
    assert _wait(app, lambda: ev["failed"]) and ev["failed"][0] == "Video unavailable"


def test_webaudio_stop_frees_page(audio):
    app, a, ev = audio
    assert _wait(app, lambda: ev["states"])
    a.stop()
    assert _wait(app, lambda: a.page.url().toString() == "about:blank") and not a.timer.isActive() and a.vid == ""
