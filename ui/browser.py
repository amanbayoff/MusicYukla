""""Brauzer" bo'limi: oddiy brauzer yorliqlar bilan (YouTube bo'limi bilan bir xil profil - kirishlar umumiy).

Har yorliq - web.BrowserPage(general=True): manzil/qidiruv satri, ☆ xatcho'p, "Yuklab olish", PiP. Yangi oyna
so'ralsa (target=_blank, window.open) - yangi yorliq. Fondagi (joriy bo'lmagan) yorliqlar bir muddatdan keyin
uxlatiladi (Frozen, keyin Discarded - xotira bo'shaydi), tanlanganda uyg'onadi. Ko'pi bilan web.MAX_TABS yorliq.
MainWindow uchun bo'lim BrowserPage bilan bir xil interfeysga ega (pause/sleep/wake/shutdown/reload, signallar).
"""
from __future__ import annotations

import time

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QTabBar, QVBoxLayout, QWidget

from app.i18n import t

from .web import MAX_TABS, START_URL, BrowserPage
from .widgets import button

FREEZE_S = 60          # fondagi yorliq shuncha vaqtdan keyin "Frozen" (JS to'xtaydi)
DISCARD_S = 300        # ... shuncha vaqtdan keyin "Discarded" (xotira bo'shaydi, tanlanganda qayta yuklanadi)
CHECK_MS = 30_000
TITLE_LEN = 28


class BrowserSection(QWidget):
    video_playing = Signal(bool)
    media_started = Signal()
    login_requested = Signal()
    MARGINS = (16, 8, 16, 10)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.tabs: list[BrowserPage] = []
        self._seen: dict[int, float] = {}       # id(yorliq) -> oxirgi marta joriy bo'lgan vaqt
        self._asleep_bg = False                 # butun bo'lim fonda uxlatilgan (BackgroundMode)
        self.bar = QTabBar()
        self.bar.setObjectName("BrowserTabs")
        self.bar.setTabsClosable(True)
        self.bar.setMovable(True)
        self.bar.setExpanding(False)
        self.bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.bar.setDocumentMode(True)
        self.bar.setUsesScrollButtons(True)
        self.bar.setIconSize(QSize(16, 16))
        self.btn_new = button("", "Icon", "plus", t("browser_new_tab"))
        self.top_w = QWidget()
        top = QHBoxLayout(self.top_w)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(4)
        top.addWidget(self.bar, 0)
        top.addWidget(self.btn_new)
        top.addStretch(1)
        self.stack = QStackedWidget()
        self.lay = lay = QVBoxLayout(self)
        lay.setContentsMargins(*self.MARGINS)
        lay.setSpacing(0)
        lay.addWidget(self.top_w)
        lay.addWidget(self.stack, 1)
        self.btn_new.clicked.connect(lambda: self.add_tab(START_URL))
        self.bar.currentChanged.connect(self._switched)
        self.bar.tabCloseRequested.connect(self.close_tab)
        self.sleeper = QTimer(self)
        self.sleeper.setInterval(CHECK_MS)
        self.sleeper.timeout.connect(self._sleep_idle)

    # ------------------------------------------------------------------ yorliqlar
    def current(self) -> BrowserPage | None:
        w = self.stack.currentWidget()
        return w if isinstance(w, BrowserPage) else None

    def add_tab(self, url: str = START_URL, switch: bool = True) -> BrowserPage | None:
        if len(self.tabs) >= MAX_TABS:
            self.ctx.toast(t("browser_tabs_limit", n=MAX_TABS), error=True)
            cur = self.current()
            if cur is not None and url != START_URL:
                cur.open(url)
            return cur
        page = BrowserPage(self.ctx, general=True)
        page._pending = url or START_URL
        page.video_playing.connect(lambda on, p=page: self._tab_playing(p, on))
        page.media_started.connect(lambda p=page: self._tab_started(p))
        page.login_requested.connect(self.login_requested.emit)
        page.new_tab_requested.connect(lambda u: self.add_tab(u))
        page.title_changed.connect(lambda s, p=page: self._set_title(p, s))
        page.icon_changed.connect(lambda ic, p=page: self._set_icon(p, ic))
        page.fullscreen_changed.connect(self._fullscreen)
        self.tabs.append(page)
        self.stack.addWidget(page)
        i = self.bar.addTab(t("browser_new_tab"))
        self.bar.setTabData(i, id(page))
        if switch or len(self.tabs) == 1:
            self.bar.setCurrentIndex(i)
            if self.stack.currentWidget() is not page:     # birinchi yorliq: currentChanged tabData'dan oldin keladi
                self._switched(i)
        if not self.sleeper.isActive():
            self.sleeper.start()
        return page

    def _index(self, page) -> int:
        for i in range(self.bar.count()):
            if self.bar.tabData(i) == id(page):
                return i
        return -1

    def _page_at(self, i: int) -> BrowserPage | None:
        key = self.bar.tabData(i)
        return next((p for p in self.tabs if id(p) == key), None)

    def close_tab(self, i: int):
        page = self._page_at(i)
        if page is None:
            return
        if len(self.tabs) == 1:                 # oxirgi yorliq: yopilmaydi, bosh sahifaga qaytadi
            page.open(page.home)
            return
        page.shutdown()
        self.tabs.remove(page)
        self._seen.pop(id(page), None)
        self.bar.removeTab(i)
        self.stack.removeWidget(page)
        page.deleteLater()

    def _switched(self, i: int):
        page = self._page_at(i)
        if page is None:
            return
        prev = self.current()
        if prev is not None and prev is not page:
            self._seen[id(prev)] = time.monotonic()
        self.stack.setCurrentWidget(page)
        page.wake()
        page.ensure_loaded()
        self._seen[id(page)] = time.monotonic()

    def _fullscreen(self, on: bool):
        """Video butun ekranda: yorliqlar paneli va chetlar yashiriladi."""
        self.top_w.setVisible(not on)
        self.lay.setContentsMargins(*((0, 0, 0, 0) if on else self.MARGINS))

    def _set_title(self, page, title: str):
        i = self._index(page)
        if i < 0:
            return
        title = (title or "").strip() or t("browser_new_tab")
        self.bar.setTabText(i, title if len(title) <= TITLE_LEN else title[:TITLE_LEN - 1] + "…")
        self.bar.setTabToolTip(i, title)

    def _set_icon(self, page, ic):
        i = self._index(page)
        if i >= 0:
            self.bar.setTabIcon(i, ic)

    def _tab_playing(self, page, on: bool):
        self.video_playing.emit(on)

    def _tab_started(self, page):
        for p in self.tabs:                       # bir vaqtda bitta yorliq ovoz chiqaradi
            if p is not page and p.playing:
                p.pause()
        self.media_started.emit()

    def _sleep_idle(self):
        """Fondagi yorliqlar: FREEZE_S dan keyin Frozen, DISCARD_S dan keyin Discarded (ovoz chiqarayotgani - yo'q)."""
        if self._asleep_bg:
            return
        cur = self.current()
        now = time.monotonic()
        for p in self.tabs:
            if p is cur or p.view is None:
                continue
            page = p.view.page()
            if page.recentlyAudible():
                self._seen[id(p)] = now
                continue
            LS = type(page.lifecycleState())
            idle = now - self._seen.setdefault(id(p), now)
            st = page.lifecycleState()
            if idle >= DISCARD_S and st != LS.Discarded:
                p.sleep("Discarded")
            elif idle >= FREEZE_S and st == LS.Active:
                p.sleep("Frozen")

    # ------------------------------------------------------------------ MainWindow uchun (BrowserPage kabi)
    def ensure_loaded(self):
        if not self.tabs:
            self.add_tab(START_URL)
        cur = self.current()
        return cur.ensure_loaded() if cur is not None else False

    def open(self, url: str, new_tab: bool = False):
        cur = self.current()
        if cur is None or new_tab:
            self.add_tab(url)
        else:
            cur.open(url)

    def search(self, q: str):
        if not self.tabs:
            self.add_tab(START_URL)
        self.current().search(q)

    def url(self) -> str:
        cur = self.current()
        return cur.url() if cur is not None else ""

    @property
    def view(self):
        cur = self.current()
        return cur.view if cur is not None else None

    @property
    def playing(self) -> bool:
        return any(p.playing for p in self.tabs)

    @property
    def fullscreen(self) -> bool:
        cur = self.current()
        return bool(cur is not None and cur._fs)

    def pause(self, pip: bool = True):
        for p in self.tabs:
            if p.view is not None:
                p.pause(pip=pip)

    def reload(self):
        cur = self.current()
        if cur is not None:
            cur.reload()

    def sleep(self):
        """Fon rejimi: hamma yorliqlar uxlaydi."""
        self._asleep_bg = True
        self.sleeper.stop()
        for p in self.tabs:
            p.sleep()

    def wake(self):
        """Fon rejimidan qaytish: faqat joriy yorliq uyg'onadi (qolganlari tanlanganda)."""
        self._asleep_bg = False
        now = time.monotonic()
        for p in self.tabs:
            self._seen[id(p)] = now
        cur = self.current()
        if cur is not None:
            cur.wake()
        if self.tabs:
            self.sleeper.start()

    def shutdown(self):
        self.sleeper.stop()
        for p in self.tabs:
            p.shutdown()

    def tab_count(self) -> int:
        return len(self.tabs)
