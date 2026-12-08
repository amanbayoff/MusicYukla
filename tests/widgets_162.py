"""1.6.2 vidjet testlari: alohida jarayonda (tests/test_162.py ishga tushiradi), chunki boshqa test fayllari
QCoreApplication yaratadi, vidjetlarga esa QApplication kerak."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from app import report  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    return QApplication.instance() or QApplication([])


def test_prepare_image_jpeg_under_limit(qapp):
    from PySide6.QtGui import QColor, QImage
    from ui.report_dialog import prepare_image
    img = QImage(3000, 2000, QImage.Format.Format_ARGB32)
    img.fill(QColor(200, 30, 30, 128))
    data = prepare_image(img)
    assert data[:2] == b"\xff\xd8" and len(data) <= report.MAX_IMAGE_BYTES
    assert prepare_image(QImage()) == b""


# ---------------------------------------------------------------- yon panel
class _S(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def test_sidebar_toggle_and_touchpad(qapp):
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    from ui.sidebar import WHEEL_PX, Sidebar
    root = QWidget()
    root.resize(800, 500)
    lay = QHBoxLayout(root)
    side = QWidget()
    lay.addWidget(side)
    lay.addWidget(QWidget(), 1)
    st = _S(sidebar_open=False)
    sb = Sidebar(side, root, st, 232)
    root.show()
    qapp.processEvents()
    assert not side.isVisible() and sb.edge.isVisible() and sb.edge.height() == root.height()
    sb.toggle()
    assert sb.open and st["sidebar_open"] is True and not sb.edge.isVisible()
    sb.set_open(False, animate=False)
    assert not side.isVisible() and side.width() == 0
    # touchpad: o'ngga surish ochadi (bir necha kichik qadam), vertikal aylantirish ta'sir qilmaydi
    assert not sb.wheel(0, 120, now=1.0)
    assert not sb.wheel(WHEEL_PX / 2, 0, now=1.0)
    assert sb.wheel(WHEEL_PX / 2, 0, now=1.1) and sb.open
    # uzoq tanaffusdan keyingi qadamlar qo'shilmaydi
    assert not sb.wheel(-WHEEL_PX / 2, 0, now=2.0)
    assert not sb.wheel(-WHEEL_PX / 2, 0, now=3.0) and sb.open
    assert sb.wheel(-WHEEL_PX, 0, now=3.1) and not sb.open
    # butun ekranda surish ishlamaydi
    sb.suspend(True)
    assert not sb.wheel(WHEEL_PX * 2, 0, now=5.0) and not sb.edge.isVisible()
    sb.suspend(False)
    assert sb.edge.isVisible()
    root.close()


# ---------------------------------------------------------------- aylanuvchi belgi
def test_spinner_timer_only_when_visible(qapp):
    from PySide6.QtWidgets import QWidget
    from ui.spinner import Spinner
    w = QWidget()
    s = Spinner(64, 4, w)
    w.show()
    assert not s.spinning
    s.start(42)
    qapp.processEvents()
    assert s.spinning and s.percent == 42
    s.stop()
    assert not s.spinning and not s.timer.isActive()
    w.close()


# ---------------------------------------------------------------- brauzer: butun ekran paneli, YouTube Music
class _Ctx:
    settings = _S()

    def toast(self, *a, **k):
        pass


def test_fullscreen_bar_reveal_and_hide(qapp):
    from PySide6.QtCore import QPoint
    from ui.web import BrowserPage
    p = BrowserPage(_Ctx())
    p.resize(900, 600)
    p.show()
    p._fs = True
    p.set_bar_overlay(True)
    assert p.bar_overlay and p.bar_w.isHidden()
    p._fs_mouse(QPoint(300, 300), now=0.0)
    assert p.bar_w.isHidden()
    p._fs_mouse(QPoint(300, 2), now=1.0)                    # yuqori chet -> chiqadi
    assert not p.bar_w.isHidden()
    p._fs_mouse(QPoint(300, 10), now=2.0)                   # panel ustida -> turadi
    p._fs_mouse(QPoint(300, 10), now=9.0)
    assert not p.bar_w.isHidden()
    p._fs_mouse(QPoint(300, 400), now=10.0)                 # pastga tushdi
    p._fs_mouse(QPoint(300, 400), now=11.0)
    assert not p.bar_w.isHidden()
    p._fs_mouse(QPoint(300, 400), now=10.0 + p.HIDE_MS / 1000)
    assert p.bar_w.isHidden()
    p._fs = False
    p.set_bar_overlay(False)
    assert not p.bar_overlay and p.lay.indexOf(p.bar_w) >= 0
    p.close()


def test_general_page_search_home_and_start(qapp, monkeypatch):
    """1.8.0 "Brauzer" yorlig'i: qidiruv tanlangan tizimda, bosh sahifa sozlamadan, xatcho'plar sahifasi."""
    from ui import web
    ctx = _Ctx()
    ctx.settings = _S(search_engine="duckduckgo", browser_home="")
    p = web.BrowserPage(ctx, general=True)
    monkeypatch.setattr(p, "_create_view", lambda: False)
    assert p.home == web.START_URL and p.btn_star.isVisibleTo(p) and p.btn_settings.isVisibleTo(p)
    assert p.ensure_loaded() and p._start_on and p.url() == "" and p.title() == web.t("browser_new_tab")
    p.search("Bojalar yor-yor")
    assert p.url() == "https://duckduckgo.com/?q=Bojalar+yor-yor" and not p._start_on
    p.address.setText("vk.com/video-1_2")
    p._address_entered()
    assert p.url() == "https://vk.com/video-1_2"
    p.open(web.START_URL)
    assert p._start_on and p.stack.currentWidget() is p.start
    ctx.settings["browser_home"] = "https://ok.ru/"
    assert p.home == "https://ok.ru/"
    yt = web.BrowserPage(_Ctx())
    assert yt.home == web.HOME_URL and not yt.btn_star.isVisibleTo(yt) and yt.start is None
    monkeypatch.setattr(yt, "_create_view", lambda: False)
    yt.search("Bojalar")
    assert yt.url() == "https://www.youtube.com/results?search_query=Bojalar"
