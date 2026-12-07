""""YouTube'ga kirish" holati (oyna qayta qurilsa ham saqlanadi): brauzer ochiladi -> kirish kutiladi -> kukilar
saqlanadi va yuklovchi shu faylni ishlatadi (app/browser_login.py)."""
from __future__ import annotations

import json
import os
import threading
import time

from PySide6.QtCore import QObject, Signal

from app import browser_login as bl
from app.i18n import t

from .async_util import run_async

IDLE, RUNNING, ERROR = "idle", "running", "error"


class YtLogin(QObject):
    changed = Signal()
    connected = Signal()

    def __init__(self, settings, browsers=None, login=None):
        super().__init__()
        self.settings = settings
        self._browsers = browsers
        self._login = login or bl.login
        self.state = IDLE
        self.phase = ""          # "" (brauzer ochilmoqda) | "wait" (kirish kutilmoqda)
        self.browser: dict | None = None
        self.error = ""
        self._cancel: threading.Event | None = None

    # ------------------------------------------------------------ ma'lumot
    def browsers(self) -> list[dict]:
        if self._browsers is None:
            try:
                self._browsers = bl.detect_browsers()
            except OSError:
                self._browsers = []
        return self._browsers

    def info(self) -> dict | None:
        """Ulangan hisob: {"browser", "name", "time"} - fayl hali joyida va yuklovchi uni ishlatayotgan bo'lsa."""
        try:
            data = json.loads(self.settings.get("yt_login") or "null")
        except ValueError:
            return None
        if not isinstance(data, dict) or not self.is_ours():
            return None
        return data

    def is_ours(self) -> bool:
        """Yuklovchi "YouTube'ga kirish" yozgan faylni ishlatyaptimi."""
        path = self.settings.get("cookies_file") or ""
        return (self.settings.get("cookies_browser") == "file" and bool(path)
                and os.path.normcase(path) == os.path.normcase(bl.cookies_path()) and os.path.isfile(path))

    # ------------------------------------------------------------ amallar
    def start(self, browser_id: str = ""):
        if self.state == RUNNING:
            return
        browsers = self.browsers()
        browser = next((b for b in browsers if b["id"] == browser_id), browsers[0] if browsers else None)
        if browser is None:
            self.error = t("yt_err_nobrowser")
            self._set(ERROR)
            return
        self.browser, self.phase, self.error = browser, "", ""
        self._cancel = threading.Event()
        self._set(RUNNING)
        run_async(self._login, browser, cancel=self._cancel, on_done=self._done, on_error=self._failed,
                  on_progress=self._progress)

    def cancel(self):
        if self._cancel is not None:
            self._cancel.set()

    def logout(self):
        self.cancel()
        bl.logout(self.settings)
        self._apply_downloader()
        self.state, self.error = IDLE, ""
        self.changed.emit()

    def _progress(self, phase):
        self.phase = str(phase)
        self.changed.emit()

    def _done(self, res):
        from app.cookies import clear_copies
        s = self.settings
        s.set("cookies_file", res["path"])
        s.set("cookies_browser", "file")
        s.set("yt_login", json.dumps({"browser": res["browser"], "name": res["name"], "time": time.time()}))
        clear_copies()
        self._apply_downloader()
        self._cancel = None
        self._set(IDLE)
        self.connected.emit()

    def _failed(self, e):
        self._cancel = None
        key = getattr(e, "key", "")
        if key == "cancelled":
            self._set(IDLE)
            return
        if key == "start":
            self.error = t("yt_err_start", e=(getattr(e, "detail", "") or str(e))[:150])
        elif key:
            self.error = t("yt_err_" + key)
        else:
            from app.errors import friendly
            self.error = friendly(e)
        self._set(ERROR)

    def _apply_downloader(self):
        from app import downloader
        downloader.COOKIES_BROWSER = self.settings.get("cookies_browser")
        downloader.COOKIES_FILE = self.settings.get("cookies_file")

    def _set(self, state):
        self.state = state
        self.changed.emit()

    # ------------------------------------------------------------ matn
    def text(self) -> str:
        if self.state == RUNNING:
            name = self.browser["name"] if self.browser else ""
            return t("yt_wait", b=name) if self.phase == "wait" else t("yt_opening", b=name)
        if self.state == ERROR:
            return t("yt_fail", e=self.error)
        info = self.info()
        if info:
            return t("yt_connected", b=info.get("name", ""),
                     d=time.strftime("%d.%m.%Y", time.localtime(float(info.get("time") or 0))))
        return t("yt_not_connected")
