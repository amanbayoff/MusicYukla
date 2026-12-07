"""Relizda: REPORTS_TOKEN muhit o'zgaruvchisidan app/_report_token.py ni yozadi (git'ga kirmaydi).

Token faqat YuklaPro-reports repoga "Contents: Read and write" ruxsatli fine-grained token bo'lishi kerak.
.exe ichida ochiq matn bo'lib turmasligi uchun tasodifiy kalit bilan XOR qilinadi (to'liq himoya emas).
"""
from __future__ import annotations

import os
import secrets
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.report import encode_token  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "_report_token.py")


def main() -> int:
    tok = (os.environ.get("REPORTS_TOKEN") or "").strip()
    if not tok:
        print("::warning::REPORTS_TOKEN secret yo'q: 'Muammo haqida xabar' xabarlari navbatda turadi")
        if os.path.exists(OUT):
            os.remove(OUT)
        return 0
    key = secrets.token_hex(16)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(f'# avtomatik yaratilgan (tools/make_report_token.py), git\'ga kirmaydi\nTOKEN = "{encode_token(tok, key)}"\n'
                f'KEY = "{key}"\n')
    print("app/_report_token.py yozildi")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
