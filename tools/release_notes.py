"""CHANGELOG.md dan GitHub Release tavsifini yasaydi.

  python tools/release_notes.py 1.2.0              -> tavsif (stdout); versiya bo'limi yo'q bo'lsa chiqish kodi 1
  python tools/release_notes.py 1.2.0 --out f.md   -> faylga (UTF-8)
  python tools/release_notes.py --versions         -> CHANGELOG dagi versiyalar ro'yxati
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HEAD = re.compile(r"^##\s+v?(\d+(?:\.\d+)+)\b.*$")

HEADER = """## MusicYukla {ver}

**Qaysi faylni yuklab olish kerak:**
- `MusicYukla-Setup-{ver}.exe` — o'rnatuvchi (tavsiya etiladi). Oldingi versiya ustidan o'rnatsa bo'ladi — sozlamalar va tarix saqlanadi.
- `MusicYukla-Portable.exe` — o'rnatishsiz bitta fayl (flesh-diskda olib yurish uchun), sekinroq ochiladi.
- `SHA256SUMS.txt` — fayllar to'liq yuklanganini tekshirish uchun.

Windows 10/11, 64-bit.
"""


def sections(text: str) -> dict[str, str]:
    """{versiya: bo'lim matni (sarlavhasiz)}"""
    out: dict[str, str] = {}
    cur, buf = None, []
    for line in text.splitlines():
        m = _HEAD.match(line)
        if m or line.startswith("## "):
            if cur:
                out[cur] = "\n".join(buf).strip()
            cur, buf = (m.group(1) if m else None), []
        elif cur:
            buf.append(line)
    if cur:
        out[cur] = "\n".join(buf).strip()
    return out


def notes(ver: str, text: str) -> str | None:
    body = sections(text).get(ver)
    if not body:
        return None
    # faylda qatorlar 120 belgida bo'lingan; GitHub har yangi qatorni <br> qiladi -> davomini bir qatorga qo'shamiz
    body = re.sub(r"\n[ \t]+(?=\S)", " ", body)
    return HEADER.format(ver=ver) + "\n" + body + "\n"


def main(argv: list[str]) -> int:
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8-sig") as f:
        text = f.read()
    if argv[1:] == ["--versions"]:
        print("\n".join(sections(text)))
        return 0
    args = argv[1:]
    out = None
    if len(args) == 3 and args[1] == "--out":
        out = args[2]
        args = args[:1]
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    res = notes(args[0].lstrip("v"), text)
    if res is None:
        print(f"CHANGELOG.md da {args[0]} bo'limi yo'q", file=sys.stderr)
        return 1
    if out:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(res)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(res)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
