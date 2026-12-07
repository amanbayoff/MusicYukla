"""Windows bilan birga ishga tushish: HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (administrator shart emas).

Dastur kichraytirilgan holatda (--minimized) ochiladi. O'chirilganda (uninstall) installer.iss yozuvni o'chiradi.
"""
from __future__ import annotations

import os
import sys

VALUE_NAME = "YuklaPro"
LEGACY_VALUE = "MusicYukla"  # 1.3.x gacha shu nom bilan yozilgan
_DEFAULT_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def key_path() -> str:
    # testlar haqiqiy Run kalitiga tegmasligi uchun
    return os.environ.get("MUSICYUKLA_RUN_KEY") or _DEFAULT_KEY


def command() -> str:
    """Ro'yxatga yoziladigan buyruq: o'sha .exe (yoki dev rejimda pythonw + main.py), --minimized bilan."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")  # konsol oynasi chiqmasin
    if os.path.isfile(pyw):
        exe = pyw
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return f'"{exe}" "{main}" --minimized'


def supported() -> bool:
    return os.name == "nt"


def current() -> str | None:
    if not supported():
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path()) as k:
            val, _ = winreg.QueryValueEx(k, VALUE_NAME)
            return str(val)
    except OSError:
        return None


def is_enabled() -> bool:
    return current() is not None


def set_enabled(on: bool) -> bool:
    """Qaytaradi: muvaffaqiyatlimi."""
    if not supported():
        return False
    import winreg
    try:
        if on:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path(), 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, VALUE_NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path(), 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, VALUE_NAME)
            except FileNotFoundError:
                pass
        return True
    except OSError:
        return False


def _drop_legacy() -> None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path(), 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, LEGACY_VALUE)
    except OSError:
        pass


def sync(enabled: bool) -> None:
    """Sozlama bilan ro'yxatni moslaydi (dastur boshqa papkaga ko'chgan yoki yangilangan bo'lsa yo'l yangilanadi)."""
    if not supported():
        return
    _drop_legacy()
    cur = current()
    if enabled and cur != command():
        set_enabled(True)
    elif not enabled and cur is not None:
        set_enabled(False)
