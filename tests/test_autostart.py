"""5-band: Windows bilan birga ishga tushish (HKCU Run). Haqiqiy Run kalitiga tegilmaydi: sinov kaliti ishlatiladi."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import autostart  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "nt", reason="faqat Windows")
TEST_KEY = r"Software\MusicYuklaTest\Run"


@pytest.fixture(autouse=True)
def test_key(monkeypatch):
    import winreg
    monkeypatch.setenv("MUSICYUKLA_RUN_KEY", TEST_KEY)
    yield
    for k in (TEST_KEY, r"Software\MusicYuklaTest"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
        except OSError:
            pass


def test_enable_disable_roundtrip():
    assert not autostart.is_enabled()
    assert autostart.set_enabled(True)
    val = autostart.current()
    assert val == autostart.command() and val.endswith("--minimized") and "main.py" in val
    assert autostart.set_enabled(False)
    assert not autostart.is_enabled()
    assert autostart.set_enabled(False)  # yo'q yozuvni o'chirish xato emas


def test_sync_updates_moved_path():
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, TEST_KEY) as k:
        winreg.SetValueEx(k, autostart.VALUE_NAME, 0, winreg.REG_SZ, r'"C:\eski\MusicYukla.exe" --minimized')
    autostart.sync(True)
    assert autostart.current() == autostart.command()   # yangi joyga yangilandi
    autostart.sync(False)
    assert not autostart.is_enabled()


def test_never_touches_real_run_key():
    assert autostart.key_path() == TEST_KEY


def test_frozen_command(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\MusicYukla\MusicYukla.exe")
    assert autostart.command() == r'"C:\Program Files\MusicYukla\MusicYukla.exe" --minimized'
