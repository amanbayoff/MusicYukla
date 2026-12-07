"""Fayl yo'llari: ilova ma'lumotlari, ichki ffmpeg/deno, yangilangan yt-dlp."""
from __future__ import annotations

import os
import shutil
import sys

APP_NAME = "MusicYukla"
APP_VERSION = "1.1.2"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> str:
    """PyInstaller ichidagi papka yoki loyiha ildizi."""
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def data_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def cache_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    path = os.path.join(base, APP_NAME, "cache")
    os.makedirs(path, exist_ok=True)
    return path


def partial_dir() -> str:
    """Chala yuklashlar (.part va oraliq fayllar) shu yerda, har element uchun alohida papka."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    path = os.path.join(base, APP_NAME, "partial")
    os.makedirs(path, exist_ok=True)
    return path


def _exe(name: str) -> str:
    return name + ".exe" if os.name == "nt" else name


def find_tool(name: str) -> str | None:
    """ffmpeg / deno: avval .exe ichidan, keyin loyiha bin/ papkasidan, keyin PATH dan."""
    for folder in (os.path.join(bundle_dir(), "bin"), os.path.join(data_dir(), "bin")):
        cand = os.path.join(folder, _exe(name))
        if os.path.isfile(cand):
            return cand
    return shutil.which(name)


def ytdlp_update_zip() -> str:
    folder = os.path.join(data_dir(), "ytdlp")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "yt-dlp.zip")


def setup_ytdlp_path() -> str:
    """Yangilangan yt-dlp (zipapp) bo'lsa, uni ichki versiyadan oldin ulaydi.

    Agar yangi versiya import bo'lmasa (masalan .exe ichida yo'q modul kerak bo'lsa),
    u chetga olinadi va ichki versiya ishlatiladi. Qaytaradi: 'updated' yoki 'bundled'.
    """
    zpath = ytdlp_update_zip()
    if not os.path.isfile(zpath):
        return "bundled"
    sys.path.insert(0, zpath)
    try:
        import yt_dlp  # noqa: F401
        import yt_dlp.version  # noqa: F401
        return "updated"
    except Exception:
        sys.path.remove(zpath)
        for mod in [m for m in sys.modules if m == "yt_dlp" or m.startswith("yt_dlp.")]:
            del sys.modules[mod]
        try:
            os.replace(zpath, zpath + ".bad")
        except OSError:
            pass
        return "bundled"


def subprocess_flags() -> int:
    """Windows'da ffmpeg uchun qora oyna chiqmasin."""
    if os.name == "nt":
        return 0x08000000  # CREATE_NO_WINDOW
    return 0
