"""10-band: kukilar - cookies.txt fayli, tekshiruv, Brave/Chrome shifrlangan kukilar uchun aniq xato."""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from app import cookies, downloader  # noqa: E402
from app.errors import friendly, is_network  # noqa: E402
from app.i18n import t  # noqa: E402

HEADER = "# Netscape HTTP Cookie File\n"


def _line(domain, name, value="x", exp=4102444800):
    return f"{domain}\tTRUE\t/\tTRUE\t{exp}\t{name}\t{value}\n"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(downloader, "COOKIES_BROWSER", "")
    monkeypatch.setattr(downloader, "COOKIES_FILE", "")


def _file(tmp_path, *lines, name="cookies.txt"):
    p = tmp_path / name
    p.write_text(HEADER + "".join(lines), encoding="utf-8")
    return str(p)


def test_status_logged_in_file(tmp_path):
    p = _file(tmp_path, _line(".youtube.com", "SAPISID"), _line(".youtube.com", "PREF"),
              _line(".google.com", "NID"))
    st = cookies.status("file", p)
    assert st == {"ok": True, "count": 2, "login": True, "error": ""}


def test_status_not_logged_in_and_no_youtube(tmp_path):
    assert cookies.status("file", _file(tmp_path, _line(".youtube.com", "PREF")))["login"] is False
    st = cookies.status("file", _file(tmp_path, _line(".google.com", "NID"), name="g.txt"))
    assert st["ok"] is False and st["count"] == 0 and not st["error"]


def test_status_missing_and_bad_file(tmp_path):
    assert cookies.status("file", str(tmp_path / "yoq.txt"))["error"] == "file_missing"
    bad = tmp_path / "bad.txt"
    bad.write_text('[{"name": "SID", "value": "x"}]', encoding="utf-8")   # JSON eksport, Netscape emas
    assert cookies.status("file", str(bad))["error"] == "file_bad"
    assert cookies.status("", "")["error"] == "none"


def test_status_encrypted_browser(monkeypatch):
    import yt_dlp.cookies as yc

    def boom(*a, **k):
        raise yc.DownloadError("Failed to decrypt with DPAPI. See https://github.com/yt-dlp/yt-dlp/issues/10927")

    monkeypatch.setattr(yc, "extract_cookies_from_browser", boom)
    assert cookies.status("brave")["error"] == "encrypted"


def test_ytdlp_opts_use_per_thread_copy(tmp_path):
    p = _file(tmp_path, _line(".youtube.com", "SAPISID"))
    downloader.COOKIES_BROWSER, downloader.COOKIES_FILE = "file", p
    a = downloader.ytdlp_base_opts()["cookiefile"]
    paths = []
    th = threading.Thread(target=lambda: paths.append(downloader.ytdlp_base_opts()["cookiefile"]))
    th.start()
    th.join()
    assert a != p and paths[0] != a                      # har oqimda alohida nusxa, asl fayl yozilmaydi
    assert open(a, encoding="utf-8").read() == open(p, encoding="utf-8").read()
    assert "cookiesfrombrowser" not in downloader.ytdlp_base_opts()


def test_ytdlp_opts_missing_file_and_browser(tmp_path):
    downloader.COOKIES_BROWSER, downloader.COOKIES_FILE = "file", str(tmp_path / "yoq.txt")
    o = downloader.ytdlp_base_opts()
    assert "cookiefile" not in o and "cookiesfrombrowser" not in o
    downloader.COOKIES_BROWSER = "firefox"
    assert downloader.ytdlp_base_opts()["cookiesfrombrowser"] == ("firefox",)


def test_copy_refreshes_when_source_changes(tmp_path):
    p = _file(tmp_path, _line(".youtube.com", "PREF"))
    c = cookies.thread_copy(p)
    os.utime(c, (1, 1))                                  # nusxa eski
    with open(p, "a", encoding="utf-8") as f:
        f.write(_line(".youtube.com", "SAPISID"))
    assert "SAPISID" in open(cookies.thread_copy(p), encoding="utf-8").read()


def test_friendly_message_for_unreadable_browser_cookies():
    for msg in ("ERROR: Failed to decrypt with DPAPI. See https://github.com/yt-dlp/yt-dlp/issues/10927",
                "ERROR: Could not copy Chrome cookie database. See https://github.com/yt-dlp/yt-dlp/issues/7271"):
        e = RuntimeError(msg)
        assert friendly(e) == t("err_cookies_read")
        assert not is_network(e)                         # "Internet kutilmoqda" ga tushmasin, darhol xato
