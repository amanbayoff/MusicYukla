"""Yuklash tezligi, qolgan vaqt va hajm: hisoblash va ko'rsatish uchun formatlash."""
from __future__ import annotations

import time

from .i18n import t


class RateMeter:
    """Yuklangan baytlar bo'yicha silliqlangan tezlik (B/s) va qolgan vaqt (s).
    Qayta urinishda baytlar kamaysa, o'lchov boshidan boshlanadi."""

    ALPHA = 0.3      # eksponensial silliqlash
    MIN_DT = 0.4     # bundan tez kelgan namunalar jamlanadi

    def __init__(self):
        self.reset()

    def reset(self):
        self.done = 0
        self.total = 0
        self.speed = 0.0
        self._t = None
        self._d = 0

    def update(self, done: int, total: int, now: float | None = None):
        now = time.monotonic() if now is None else now
        done, total = max(0, int(done)), max(0, int(total))
        if self._t is None or done < self._d:
            self._t, self._d = now, done
            self.speed = 0.0
        else:
            dt = now - self._t
            if dt >= self.MIN_DT:
                inst = (done - self._d) / dt
                self.speed = inst if self.speed <= 0 else self.ALPHA * inst + (1 - self.ALPHA) * self.speed
                self._t, self._d = now, done
        self.done, self.total = done, max(total, done)
        if self.total and self.done >= self.total:
            self.speed = 0.0

    @property
    def eta(self) -> float:
        """Qolgan soniyalar; noma'lum bo'lsa -1."""
        if self.speed <= 0 or not self.total or self.done >= self.total:
            return -1
        return (self.total - self.done) / self.speed


def report_bytes(progress, done, total):
    """progress chaqiriluvchisiga .bytes(done, total) biriktirilgan bo'lsa - baytlarni uzatadi."""
    f = getattr(progress, "bytes", None)
    if f is not None:
        f(int(done or 0), int(total or 0))


def fmt_size(n: float) -> str:
    units = t("size_units").split(",")
    n = float(n or 0)
    i = 0
    while n >= 1024 and i < len(units) - 1:
        n /= 1024
        i += 1
    if i == 0:
        return f"{int(n)} {units[0]}"
    return f"{n:.1f} {units[i]}" if n < 100 else f"{n:.0f} {units[i]}"


def fmt_speed(bps: float) -> str:
    return t("speed_fmt", v=fmt_size(bps))


def fmt_eta(sec: float) -> str:
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    v = f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
    return t("eta_fmt", v=v)
