"""SponsorBlock: videodagi homiylik, "obuna bo'ling", musiqasiz qismlar va h.k. vaqtlari (ochiq baza
sponsor.ajay.app). Maxfiylik uchun video id o'zi emas, SHA-256 xeshining 4 belgisi yuboriladi (k-anonimlik)."""
from __future__ import annotations

import hashlib
import json
import threading

API = "https://sponsor.ajay.app/api/skipSegments/{prefix}"
CATEGORIES = ("sponsor", "selfpromo", "interaction", "intro", "outro", "preview", "music_offtopic", "filler")
DEFAULT_CATEGORIES = ["sponsor", "selfpromo", "interaction", "music_offtopic"]
TIMEOUT = 8

_cache: dict[tuple[str, tuple[str, ...]], list[list[float]]] = {}
_lock = threading.Lock()


def _get(url: str, params: dict) -> tuple[int, str]:
    import requests
    r = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent": "YuklaPro"})
    return r.status_code, r.text


def segments(vid: str, categories, fetch=_get) -> list[list[float]]:
    """[[boshi, oxiri], ...] soniyada, saralangan. Topilmasa []. Tarmoq xatosi - istisno (keshlanmaydi)."""
    cats = tuple(c for c in CATEGORIES if c in set(categories or ()))
    if not vid or not cats:
        return []
    key = (vid, cats)
    with _lock:
        if key in _cache:
            return _cache[key]
    prefix = hashlib.sha256(vid.encode()).hexdigest()[:4]
    code, text = fetch(API.format(prefix=prefix), {"categories": json.dumps(list(cats)),
                                                   "actionTypes": json.dumps(["skip"])})
    out: list[list[float]] = []
    if code == 200:
        for v in json.loads(text or "[]"):
            if v.get("videoID") != vid:
                continue
            for s in v.get("segments") or []:
                seg = s.get("segment") or []
                if (s.get("category") in cats and s.get("actionType", "skip") == "skip" and len(seg) == 2
                        and float(seg[1]) - float(seg[0]) >= 1):
                    out.append([round(float(seg[0]), 2), round(float(seg[1]), 2)])
    elif code != 404:                       # 404 = bu videoda qism yo'q
        raise OSError(f"SponsorBlock HTTP {code}")
    out.sort()
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = out
    return out
