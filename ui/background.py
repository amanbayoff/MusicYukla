"""Fonda ishlash: oyna yopilganda dastur trayda qoladi (musiqa va yuklashlar davom etadi) va xotirani tejaydi.

Fonga o'tishda:
- YouTube bo'limi to'xtatiladi va Chromium sahifasi "Discarded" holatiga o'tadi (eng ko'p xotira shu yerda);
- rasm keshi (xotiradagi muqovalar) bo'shatiladi, Python gc;
- Windows: jarayon ustuvorligi BELOW_NORMAL, ishchi to'plam (working set) qisqartiriladi;
- pleer IDLE_MS davomida o'ynamasa, uning yashirin sahifasi ham yopiladi (▶ bosilsa o'sha joydan ochiladi).
Oyna qaytib ochilsa hammasi tiklanadi.
Yengil rejim (enter(light=True) - mini-pleer ochilganda): xuddi shunday, faqat pleer hech qachon bo'shatilmaydi
(mini-pleer uni boshqarib turadi).
"""
from __future__ import annotations

import gc
import os
import sys

from PySide6.QtCore import QObject, QTimer

IDLE_MS = 60_000      # fonda pleer shuncha vaqt o'ynamasa - uning sahifasi ham yopiladi
TRIM_MS = 15_000      # fonga o'tgandan keyin xotirani qayta qisqartirish (Chromium bo'shatib ulgursin)


def set_low_priority(on: bool) -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        cls = 0x00004000 if on else 0x00000020   # BELOW_NORMAL / NORMAL_PRIORITY_CLASS
        return bool(k32.SetPriorityClass(k32.GetCurrentProcess(), cls))
    except (OSError, AttributeError):
        return False


def trim_memory() -> bool:
    """Bo'sh xotirani tizimga qaytarish (Windows: EmptyWorkingSet, Linux: malloc_trim)."""
    gc.collect()
    try:
        import ctypes
        if os.name == "nt":
            k32 = ctypes.windll.kernel32
            psapi = ctypes.windll.psapi
            fn = getattr(k32, "K32EmptyWorkingSet", None) or psapi.EmptyWorkingSet
            return bool(fn(k32.GetCurrentProcess()))
        if sys.platform.startswith("linux"):
            return bool(ctypes.CDLL("libc.so.6").malloc_trim(0))
    except (OSError, AttributeError):
        pass
    return False


def free_ui_caches() -> None:
    from PySide6.QtGui import QPixmapCache
    QPixmapCache.clear()
    try:
        from .images import ImageLoader
        if ImageLoader._inst is not None:
            ImageLoader._inst.trim()
    except ImportError:
        pass


class BackgroundMode(QObject):
    """MainWindow uchun: enter() - fonga, leave() - oynaga qaytish."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.active = False
        self.light = False           # mini-pleer rejimi: pleer bo'shatilmaydi
        self.player_released = False
        self.trims = 0
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.setInterval(IDLE_MS)
        self.idle.timeout.connect(self._idle)
        self.trim_timer = QTimer(self)
        self.trim_timer.setSingleShot(True)
        self.trim_timer.setInterval(TRIM_MS)
        self.trim_timer.timeout.connect(self._trim)
        win.player.playing_changed.connect(lambda *_: self._player_changed())
        win.player.state_changed.connect(self._player_changed)

    def enter(self, light: bool = False):
        if self.active:
            if self.light and not light:       # mini-pleerdan to'liq fon rejimiga (masalan oyna yopildi)
                self.light = False
                self._player_changed()
            return
        self.active = True
        self.light = light
        w = self.win
        w.player.save_state()
        for page in w.web_pages():
            try:
                page.sleep()
            except Exception:  # noqa: BLE001 - fon rejimi hech qachon dasturni yiqitmasin
                pass
        free_ui_caches()
        set_low_priority(True)
        self._trim()
        self.trim_timer.start()
        self._player_changed()

    def leave(self):
        if not self.active:
            return
        self.active = False
        self.light = False
        self.idle.stop()
        self.trim_timer.stop()
        set_low_priority(False)
        for page in self.win.web_pages():
            try:
                page.wake()
            except Exception:  # noqa: BLE001
                pass
        self.player_released = False

    def _trim(self):
        self.trims += 1
        trim_memory()

    def _player_changed(self, *_):
        if not self.active or self.light:
            return
        if self.win.player.is_playing:
            self.idle.stop()
            self.player_released = False
        elif not self.idle.isActive() and not self.player_released:
            self.idle.start()

    def _idle(self):
        """Fonda musiqa o'ynamayapti: pleer sahifasi yopiladi (▶ - o'sha joydan qayta ochiladi)."""
        if self.active and not self.light and not self.win.player.is_playing:
            self.win.player.release()
            self.player_released = True
            free_ui_caches()
            self._trim()
