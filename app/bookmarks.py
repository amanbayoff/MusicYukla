""""Brauzer" bo'limining xatcho'plari (sozlamalarda saqlanadi): qo'shish/olib tashlash, tartibini o'zgartirish.

Foydalanuvchi hali o'zgartirmagan bo'lsa (bookmarks_set False) - standart ro'yxat (YouTube, OK, VK, Instagram, TikTok).
"""
from __future__ import annotations

from urllib.parse import urlparse

DEFAULTS = (
    {"title": "YouTube", "url": "https://www.youtube.com/"},
    {"title": "OK", "url": "https://ok.ru/"},
    {"title": "VK", "url": "https://vk.com/"},
    {"title": "Instagram", "url": "https://www.instagram.com/"},
    {"title": "TikTok", "url": "https://www.tiktok.com/"},
)
MAX = 60


def _norm(url: str) -> str:
    """Taqqoslash uchun: oxirgi "/" va "www." farq qilmaydi."""
    u = (url or "").strip()
    try:
        p = urlparse(u)
    except ValueError:
        return u.rstrip("/").lower()
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"{host}{p.path.rstrip('/')}{'?' + p.query if p.query else ''}"


def load(settings) -> list[dict]:
    if not settings.get("bookmarks_set"):
        return [dict(x) for x in DEFAULTS]
    out = []
    for x in settings.get("bookmarks") or []:
        if isinstance(x, dict) and str(x.get("url") or "").startswith(("http://", "https://")):
            out.append({"title": str(x.get("title") or x["url"])[:80], "url": str(x["url"])})
    return out


def save(settings, items: list[dict]) -> None:
    settings.set("bookmarks", [{"title": x["title"], "url": x["url"]} for x in items[:MAX]])
    settings.set("bookmarks_set", True)


def index(settings, url: str) -> int:
    key = _norm(url)
    for i, x in enumerate(load(settings)):
        if _norm(x["url"]) == key:
            return i
    return -1


def is_bookmarked(settings, url: str) -> bool:
    return bool(url) and index(settings, url) >= 0


def toggle(settings, url: str, title: str = "") -> bool:
    """Bor bo'lsa olib tashlanadi, yo'q bo'lsa oxiriga qo'shiladi. Qaytaradi: endi xatcho'pdami."""
    if not url.startswith(("http://", "https://")):
        return False
    items = load(settings)
    i = index(settings, url)
    if i >= 0:
        items.pop(i)
        save(settings, items)
        return False
    items.append({"title": (title or urlparse(url).hostname or url).strip()[:80], "url": url})
    save(settings, items)
    return True


def remove(settings, i: int) -> None:
    items = load(settings)
    if 0 <= i < len(items):
        items.pop(i)
        save(settings, items)


def move(settings, i: int, step: int) -> int:
    """Xatcho'pni chapga (-1) yoki o'ngga (+1) surish. Qaytaradi: yangi o'rni."""
    items = load(settings)
    j = i + step
    if not (0 <= i < len(items) and 0 <= j < len(items)):
        return i
    items[i], items[j] = items[j], items[i]
    save(settings, items)
    return j
