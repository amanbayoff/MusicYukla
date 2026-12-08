"""Vidjet testlari (moslashuvchan oyna, YouTube kirish so'rovi, hisob tugmalari, trend "Ko'proq", mini-pleer):
alohida jarayonda (tests/test_ui2.py ishga tushiradi), chunki boshqa test fayllari QCoreApplication yaratadi."""
import os
import sys
import tempfile
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    return QApplication.instance() or QApplication([])


def _wait(app, cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.01)
    return cond()


def _pump(app, sec):
    from PySide6.QtCore import QCoreApplication, QEvent
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        # deleteLater: hodisalar tsiklisiz (processEvents) o'z-o'zidan bajarilmaydi
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        time.sleep(0.01)


# ---------------------------------------------------------------- 2. YouTube: kirish sahifasi dasturni yiqitmasin
_LOGIN = "https://accounts.google.com/ServiceLogin?service=youtube&continue=x"
_PAGE = """<html><body>
<a id="nav" href="%(login)s">sign in</a>
<a id="blank" target="_blank" href="%(login)s">sign in (new tab)</a>
<a id="other" target="_blank" href="%(other)s">other (new tab)</a>
</body></html>"""


@pytest.fixture
def browser(qapp, tmp_path):
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QLabel, QStackedWidget
    from ui import web

    class Ctx:
        def toast(self, *a, **k):
            pass

    other = tmp_path / "other.html"
    other.write_text("<html><body>other</body></html>")
    page = tmp_path / "p.html"
    page.write_text(_PAGE % {"login": _LOGIN, "other": QUrl.fromLocalFile(str(other)).toString()})
    stack = QStackedWidget()
    bp = web.BrowserPage(Ctx())
    settings = QLabel("settings")
    stack.addWidget(bp)
    stack.addWidget(settings)
    stack.resize(900, 600)
    stack.show()
    hits = []

    def on_login():
        # MainWindow'dagi kabi og'ir ish: video pauza, bo'lim almashadi, kirish holati -> sahifa qayta yuklanadi.
        # Bu navigatsiya ichida sinxron chaqirilsa Chromium jarayonni yiqitardi (SIGTRAP).
        hits.append(1)
        bp.pause()
        stack.setCurrentWidget(settings)
        bp.reload()

    bp.login_requested.connect(on_login)
    url = QUrl.fromLocalFile(str(page)).toString()
    bp.open(url)
    assert _wait(qapp, lambda: bp.view.url().toString() == url and not bp._big, 20)
    yield qapp, bp, stack, hits, url, other
    bp.shutdown()
    stack.deleteLater()
    _pump(qapp, 0.3)          # sahifalar profil yopilishidan oldin o'chsin (aks holda chiqishda segfault)


def test_login_link_switches_without_crash(browser):
    app, bp, stack, hits, url, _ = browser
    bp.view.page().runJavaScript("document.getElementById('nav').click()")
    assert _wait(app, lambda: hits, 10)
    _pump(app, 1.0)
    assert hits == [1] and stack.currentIndex() == 1
    assert bp.view.url().toString() == url          # kirish sahifasi ochilmadi


def test_login_popup_and_window_open(browser):
    app, bp, stack, hits, url, _ = browser
    bp.view.page().runJavaScript("document.getElementById('blank').click()")
    assert _wait(app, lambda: hits, 10)
    _pump(app, 2.5)                                 # debounce o'tsin
    bp.view.page().runJavaScript("window.open(%r)" % _LOGIN)
    assert _wait(app, lambda: len(hits) == 2, 10)
    _pump(app, 2.5)
    # bo'sh window.open() keyin manzil berilsa ham ushlanadi
    bp.view.page().runJavaScript("var w=window.open(''); setTimeout(function(){w.location.href=%r}, 200)" % _LOGIN)
    assert _wait(app, lambda: len(hits) == 3, 10)
    _pump(app, 0.5)
    assert bp.view.url().toString() == url


def test_login_requests_debounced(browser):
    app, bp, stack, hits, url, _ = browser
    page = bp.view.page()
    page.request_login()
    page.request_login()
    page.request_login()
    assert _wait(app, lambda: hits, 5)
    _pump(app, 0.3)
    assert hits == [1]


def test_new_tab_link_opens_in_same_view(browser):
    from PySide6.QtCore import QUrl
    app, bp, stack, hits, url, other = browser
    bp.view.page().runJavaScript("document.getElementById('other').click()")
    target = QUrl.fromLocalFile(str(other)).toString()
    assert _wait(app, lambda: bp.view.url().toString() == target, 10)
    assert not hits


def test_hidden_player_page_has_no_popups(qapp, tmp_path):
    from ui import web
    page = web._page_class()(web.profile())
    assert page.popups is False
    from PySide6.QtWebEngineCore import QWebEnginePage
    assert page.createWindow(QWebEnginePage.WebWindowType.WebBrowserTab) is None
    page.deleteLater()
    _pump(qapp, 0.2)



def test_play_event_ignores_previews_muted_and_volume(browser, tmp_path):
    """Bitta ovoz manbai: faqat haqiqiy ovozli ijro xabar beradi; sichqoncha ustidagi oldindan ko'rish
    (ytd-video-preview / #inline-preview-player), ovozsiz video va ovoz balandligini surish - yo'q."""
    import shutil
    import subprocess
    from PySide6.QtCore import QUrl
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg yo'q")
    app, bp, stack, hits, url, _ = browser
    vid = tmp_path / "a.webm"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=6",
                    "-f", "lavfi", "-i", "sine=duration=6", "-c:v", "libvpx-vp9", "-deadline", "realtime",
                    "-c:a", "libopus", "-shortest", str(vid)], check=True)
    page = tmp_path / "media.html"
    page.write_text('<html><body><video id="a" src="a.webm" loop></video>'
                    '<div id="inline-preview-player"><video id="p" src="a.webm" loop></video></div>'
                    '<ytd-video-preview><video id="q" src="a.webm" loop></video></ytd-video-preview>'
                    '<video id="m" src="a.webm" loop muted></video></body></html>')
    u = QUrl.fromLocalFile(str(page)).toString()
    bp.open(u)
    assert _wait(app, lambda: bp.view.url().toString() == u and not bp._big, 20)
    got = []
    bp.media_started.connect(lambda: got.append(1))
    js = bp.view.page().runJavaScript
    js("['p','q'].forEach(function(i){var v=document.getElementById(i); v.muted=false; v.volume=1; v.play()});"
       "document.getElementById('m').play();")
    _pump(app, 1.5)
    assert got == []                                  # oldindan ko'rish va ovozsiz video - musiqa to'xtamaydi
    js("var a=document.getElementById('a'); a.muted=false; a.volume=1; a.play();")
    assert _wait(app, lambda: got, 10)
    _pump(app, 0.5)
    js("var a=document.getElementById('a'); a.volume=0.5; a.volume=0.4;")
    _pump(app, 1.0)
    assert got == [1]                                 # ovoz balandligini surish - qayta xabar yo'q
    js("var a=document.getElementById('a'); a.pause();")
    _pump(app, 0.5)
    js("var a=document.getElementById('a'); a.play();")
    assert _wait(app, lambda: len(got) == 2, 10)      # pauzadan keyin qayta yoqildi - yana xabar
    js("document.querySelectorAll('video').forEach(function(v){v.pause()})")


# ---------------------------------------------------------------- yon panel: tor ustun (faqat belgilar)
class _S(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def test_sidebar_rail(qapp):
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    from ui.sidebar import Sidebar
    root = QWidget()
    root.resize(800, 500)
    lay = QHBoxLayout(root)
    side = QWidget()
    lay.addWidget(side)
    lay.addWidget(QWidget(), 1)
    st = _S(sidebar_open=False)          # oldingi ochilishda yig'ilgan edi - tor ustun bilan ochiladi
    sb = Sidebar(side, root, st, 232, rail=72)
    modes = []
    sb.changed.connect(modes.append)
    root.show()
    qapp.processEvents()
    assert side.isVisible() and side.width() == 72 and not sb.edge.isVisible()
    sb.toggle()
    assert _wait(qapp, lambda: side.width() == 232, 3) and st["sidebar_open"] is True and modes == [True]
    sb.toggle()
    assert _wait(qapp, lambda: side.width() == 72, 3) and st["sidebar_open"] is False
    _pump(qapp, 0.3)
    assert side.isVisible() and side.width() == 72      # animatsiya tugagach ham yashirilmaydi
    sb.set_widths(300, 90)                              # masshtab o'zgardi
    assert side.width() == 90 and sb.current_width() == 90
    assert sb.wheel(200, 0, now=1.0) and sb.open
    root.close()


# ---------------------------------------------------------------- ElideLabel: havola (Sozlamalar -> Tozalash yo'llari)
def test_elide_label_link_keeps_html_valid(qapp):
    from ui.widgets import ElideLabel
    lb = ElideLabel("", "Small")
    lb.setToolTip("ochish")
    long_path = "C:\\Users\\" + "juda_uzun_papka\\" * 20 + "<fayl>&.txt"
    lb.set_link("file:///C:/x%20y", long_path, "#abcdef")
    lb.resize(200, 20)
    lb._elide()
    from PySide6.QtWidgets import QLabel
    shown = QLabel.text(lb)
    assert shown.startswith('<a href="file:///C:/x%20y" style="color: #abcdef;">') and shown.endswith("</a>")
    assert "&lt;" in shown or "…" in shown             # matn HTML sifatida ekranlangan, qisqargan
    assert lb.text() == long_path and lb.is_elided()
    assert long_path in lb.toolTip() and "ochish" in lb.toolTip()     # to'liq yo'l + doimiy maslahat
    lb.resize(5000, 20)
    lb._elide()
    assert not lb.is_elided() and lb.toolTip() == "ochish"
    lb.setText("oddiy")                                 # oddiy matnga qaytish - HTML qolmaydi
    assert QLabel.text(lb) == "oddiy"
