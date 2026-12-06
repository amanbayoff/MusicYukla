"""Yuklashlar tarixi (lokal JSON). videoId yoki normallashtirilgan kalit bo'yicha tekshiriladi."""
from __future__ import annotations

import json
import os
import threading
import time

from .paths import data_dir


class History:
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(data_dir(), "history.json")
        self._lock = threading.RLock()
        self.items: list[dict] = []
        self._ids: set[str] = set()
        self._keys: set[str] = set()
        self.load()

    def load(self):
        with self._lock:
            try:
                with open(self.path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                self.items = [x for x in data if isinstance(x, dict) and x.get("video_id")]
            except (OSError, ValueError):
                self.items = []
            self._reindex()

    def _reindex(self):
        self._ids = {x["video_id"] for x in self.items}
        self._keys = {x.get("key", "") for x in self.items if x.get("key")}
        self._bases = {x.get("base", "") for x in self.items if x.get("base")}

    def save(self):
        with self._lock:
            tmp = self.path + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.items, f, ensure_ascii=False, indent=1)
                os.replace(tmp, self.path)
            except OSError:
                pass

    def is_downloaded(self, track) -> bool:
        with self._lock:
            return track.video_id in self._ids or (bool(track.key) and track.key in self._keys)

    def add(self, track, path: str):
        with self._lock:
            self.items = [x for x in self.items if x["video_id"] != track.video_id]
            self.items.append({
                "video_id": track.video_id, "key": track.key, "title": track.file_title,
                "artist": track.artist_text, "path": path, "time": int(time.time()),
                "base": getattr(track, "base", ""),
            })
            self._reindex()
            self.save()

    def has_base(self, base: str) -> bool:
        """Video biror formatda yuklanganmi (ro'yxatda belgi uchun)."""
        with self._lock:
            return bool(base) and base in self._bases

    def recent(self, n: int = 300) -> list[dict]:
        with self._lock:
            return list(reversed(self.items[-n:]))

    def clear(self):
        with self._lock:
            self.items = []
            self._reindex()
            self.save()
