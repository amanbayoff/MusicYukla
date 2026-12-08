"""CHANGELOG.md (o'zbekcha) va CHANGELOG.ru.md (ruscha): "Nima yangi" oynasi uchun versiya bo'limlari."""
from __future__ import annotations

import os
import re

from .paths import bundle_dir

_HEAD = re.compile(r"^##\s+v?(\d+(?:\.\d+)+)\s*(?:[—-]\s*(.+))?$")


def ver_tuple(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return ()


def parse(text: str) -> list[dict]:
    """[{version, date, sections: [(sarlavha, [band, ...])]}] - fayldagi tartibda (yangisi birinchi)."""
    out: list[dict] = []
    cur = None
    sec = None
    for raw in text.splitlines():
        line = raw.rstrip()
        m = _HEAD.match(line)
        if m:
            cur = {"version": m.group(1), "date": (m.group(2) or "").strip(), "sections": []}
            out.append(cur)
            sec = None
            continue
        if line.startswith("## "):
            cur = None
            continue
        if cur is None:
            continue
        if line.startswith("### "):
            sec = (line[4:].strip(), [])
            cur["sections"].append(sec)
        elif line.lstrip().startswith("- "):
            if sec is None:
                sec = ("", [])
                cur["sections"].append(sec)
            sec[1].append(line.lstrip()[2:].strip())
        elif line.strip() and sec is not None and sec[1]:
            sec[1][-1] += " " + line.strip()       # 120 belgida bo'lingan davomi
    return out


def path(lang: str) -> str:
    name = "CHANGELOG.ru.md" if lang == "ru" else "CHANGELOG.md"
    return os.path.join(bundle_dir(), name)


def load(lang: str) -> list[dict]:
    """Til bo'yicha; ruscha bo'limi yo'q versiyalar o'zbekchadan olinadi."""
    def read(p):
        try:
            with open(p, encoding="utf-8-sig") as f:
                return parse(f.read())
        except OSError:
            return []
    uz = read(path("uz"))
    if lang != "ru":
        return uz
    ru = {e["version"]: e for e in read(path("ru"))}
    return [ru.get(e["version"], e) for e in uz] or list(ru.values())


def between(entries: list[dict], old: str, new: str) -> list[dict]:
    """old dan keyingi va new gacha (shu ham) versiyalar, yangisi birinchi."""
    lo, hi = ver_tuple(old), ver_tuple(new)
    return [e for e in entries if lo < ver_tuple(e["version"]) <= hi]


def to_html(entries: list[dict]) -> str:
    import html

    def inline(s: str) -> str:
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        return re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    parts = []
    for e in entries:
        parts.append(f"<h2>YuklaPro {html.escape(e['version'])}"
                     + (f" <span style='font-weight:normal;font-size:13px'>· {html.escape(e['date'])}</span>"
                        if e["date"] else "") + "</h2>")
        for title, items in e["sections"]:
            if title:
                parts.append(f"<h3>{html.escape(title)}</h3>")
            parts.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
    return "\n".join(parts)
