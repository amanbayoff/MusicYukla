"""Haqiqiy ffmpeg + mutagen zanjiri (yt-dlp yuklash qismi soxta audio bilan almashtirilgan)."""
import os
import subprocess
import sys
import tempfile
import threading
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402

from app import downloader  # noqa: E402
from app.models import Track  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])


def _fake_fetch(video_id, workdir, cancel=None, progress=None):
    path = os.path.join(workdir, video_id + ".webm")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-c:a", "libopus", path], check=True)
    if progress:
        progress(1.0)
    return path, {"thumbnail": ""}


class _Resp:
    def __init__(self, data, code=200):
        self.content, self.status_code = data, code


def _jpeg(w, h):
    img = QImage(w, h, QImage.Format.Format_RGB888)
    img.fill(QColor("black"))
    # 16:9 qism qizil (hqdefault kabi qora chiziqlar bilan)
    band = int(w * 9 / 16)
    for y in range((h - band) // 2, (h + band) // 2):
        for x in range(w):
            img.setPixelColor(x, y, QColor("red"))
    path = tempfile.mktemp(suffix=".jpg")
    img.save(path, "JPEG", 95)
    return open(path, "rb").read()


@pytest.fixture
def patched(monkeypatch):
    monkeypatch.setattr(downloader, "fetch_audio", _fake_fetch)
    jpg = _jpeg(480, 360)
    import requests  # downloader uni funksiya ichida import qiladi
    monkeypatch.setattr(requests, "get",
                        lambda url, timeout=0: _Resp(jpg) if "hqdefault" in url else _Resp(b"", 404))
    return jpg


def test_process_track_real_ffmpeg(patched, tmp_path):
    tr = Track(video_id="abc", title="Xamdam Sobirov - PESHTA (Official Video)", artists=["Xamdam Sobirov"],
               album="", thumb="", cover="https://i.ytimg.com/vi/abc/hqdefault.jpg", is_video=True)
    path, fresh = downloader.process_track(tr, str(tmp_path), kbps=320, number=1, total=12, width=2,
                                           cancel=threading.Event())
    assert fresh and os.path.basename(path) == "01 - Xamdam Sobirov - PESHTA.mp3"
    from mutagen.id3 import ID3
    from mutagen.mp3 import MP3
    audio = MP3(path)
    assert audio.info.bitrate == 320000
    tags = ID3(path)
    assert tags.version[:2] == (2, 3)
    assert str(tags["TIT2"]) == "PESHTA" and str(tags["TPE1"]) == "Xamdam Sobirov"
    assert str(tags["TRCK"]) == "1/12"
    apic = tags.getall("APIC")[0]
    img = QImage.fromData(apic.data)
    assert img.width() == img.height() == 270  # kvadrat, qora chiziqlarsiz
    c = img.pixelColor(5, 5)
    assert c.red() > 200 and c.green() < 60, "qora chiziq qirqilmagan"
    # ikkinchi marta: fayl bor -> qayta yuklanmaydi
    path2, fresh2 = downloader.process_track(tr, str(tmp_path), kbps=320, number=1, total=12, width=2)
    assert path2 == path and not fresh2


def test_translit_and_v1(patched, tmp_path):
    tr = Track(video_id="x1", title="Ёр-ёр (Remix)", artists=["Божалар"], album="Альбом",
               cover="https://i.ytimg.com/vi/x1/hqdefault.jpg")
    path, _ = downloader.process_track(tr, str(tmp_path), kbps=192, translit=True)
    assert os.path.basename(path) == "Bojalar - Yor-yor (Remix).mp3"
    from mutagen.id3 import ID3
    t = ID3(path)
    assert str(t["TPE1"]) == "Bojalar" and str(t["TALB"]) == "Albom"
    with open(path, "rb") as f:
        f.seek(-128, 2)
        assert f.read(3) == b"TAG"  # ID3v1 ham yozilgan


def test_cancel(patched, tmp_path):
    ev = threading.Event()
    ev.set()
    tr = Track(video_id="c1", title="X", artists=["A"])
    with pytest.raises(downloader.Cancelled):
        downloader.process_track(tr, str(tmp_path), cancel=ev)


def test_zip_utf8(tmp_path):
    files = []
    for n in ("01 - Божалар - Ёр.mp3", "02 - O'zbek - Qo'shiq.mp3"):
        p = tmp_path / n
        p.write_bytes(b"x" * 100)
        files.append(str(p))
    z = downloader.make_zip(files, str(tmp_path / "Божалар.zip"))
    names = zipfile.ZipFile(z).namelist()
    assert names == ["01 - Божалар - Ёр.mp3", "02 - O'zbek - Qo'shiq.mp3"]
    assert downloader.unique_path(z).endswith("Божалар (2).zip")
