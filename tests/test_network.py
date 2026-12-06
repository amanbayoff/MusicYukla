"""3-band: internet uzilishi -> "Internet kutilmoqda", qaytgach o'zi davom; haqiqiy xato avvalgidek "xato"."""
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from app import downloader, media  # noqa: E402
from app.config import Settings  # noqa: E402
from app.errors import is_network  # noqa: E402
from app.models import ST_DONE, ST_ERR, ST_NET, ST_PAUSE, ST_RUN, Track  # noqa: E402
from range_server import RangeServer  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])


class DownloadError(Exception):
    pass


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(downloader, "NET_RETRY", (0.3, 0.5))


def test_network_vs_real_errors():
    net = [ConnectionResetError(10054, "reset"), socket.gaierror(11001, "getaddrinfo failed"), TimeoutError(),
           DownloadError("ERROR: [youtube] x: Unable to download webpage: <urlopen error [Errno 11001] "
                         "getaddrinfo failed> (caused by TransportError)"),
           DownloadError("ERROR: unable to download video data: <urlopen error [WinError 10061] No connection "
                         "could be made because the target machine actively refused it>"),
           urllib.error.URLError(ConnectionRefusedError(10061, "refused")),
           DownloadError("ERROR: Did not get any data blocks"),
           DownloadError("ERROR: [download] Got error: Read timed out. (read timeout=20.0)")]
    real = [DownloadError("ERROR: [youtube] x: Video unavailable. This video has been removed by the uploader"),
            DownloadError("ERROR: Unable to download webpage: HTTP Error 404: Not Found"),
            DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden"),
            DownloadError("ERROR: Unsupported URL: https://example.com/"),
            DownloadError("ERROR: [youtube] x: Private video. Sign in if you've been granted access"),
            RuntimeError("ffmpeg: Invalid data found when processing input")]
    for e in net:
        assert is_network(e), e
    for e in real:
        assert not is_network(e), e


class _Hist:
    def is_downloaded(self, tr):
        return False

    def add(self, *a):
        pass


def _mgr(tmp_path, proc, parallel=1):
    s = Settings(str(tmp_path / "s.json"))
    s.set("download_dir", str(tmp_path / "out"))
    s.set("parallel", parallel)
    return downloader.DownloadManager(s, _Hist(), processor=proc)


def _wait(cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        _app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_net_wait_does_not_consume_attempts_and_resumes(tmp_path, monkeypatch):
    online = threading.Event()
    calls = []
    monkeypatch.setattr(downloader, "NET_PROBE", lambda h, p: online.is_set())

    def proc(track, dest, **kw):
        calls.append(time.time())
        if not online.is_set():
            raise DownloadError("ERROR: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>")
        os.makedirs(dest, exist_ok=True)
        p = os.path.join(dest, "a.mp3")
        open(p, "wb").write(b"x")
        return p, True

    m = _mgr(tmp_path, proc)
    b = m.enqueue([Track(video_id="v", title="S", artists=["A"])], "X", False, False)
    it = b.items[0]
    assert _wait(lambda: it.status == ST_NET)
    time.sleep(1.5)                       # bir necha tekshiruv o'tadi: urinishlar sarflanmaydi
    assert it.status == ST_NET and len(calls) == 1
    online.set()
    assert _wait(lambda: it.status == ST_DONE)
    assert len(calls) == 2


def test_pause_during_net_wait_and_wake(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "NET_RETRY", (60.0, 60.0))
    online = threading.Event()
    probes = []
    monkeypatch.setattr(downloader, "NET_PROBE", lambda h, p: probes.append(1) or online.is_set())

    def proc(track, dest, **kw):
        if not online.is_set():
            raise ConnectionResetError(10054, "reset")
        os.makedirs(dest, exist_ok=True)
        p = os.path.join(dest, track.video_id + ".mp3")
        open(p, "wb").write(b"x")
        return p, True

    m = _mgr(tmp_path, proc, parallel=2)
    b = m.enqueue([Track(video_id=f"v{i}", title=f"S{i}", artists=["A"]) for i in range(2)], "X", False, False)
    assert _wait(lambda: all(it.status == ST_NET for it in b.items))
    m.pause_item(b.id, b.items[0].uid)
    assert _wait(lambda: b.items[0].status == ST_PAUSE, timeout=3)   # kutish paytida ⏸
    online.set()
    n = len(probes)
    m.wake()                              # uyqudan uyg'onish: 60 s kutmasdan darhol tekshiradi
    assert _wait(lambda: b.items[1].status == ST_DONE, timeout=5)
    assert len(probes) > n
    assert b.items[0].status == ST_PAUSE


def test_connection_ok_but_failing_becomes_error(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "NET_PROBE", lambda h, p: True)
    calls = []

    def proc(track, dest, **kw):
        calls.append(1)
        raise ConnectionResetError(10054, "reset")

    m = _mgr(tmp_path, proc)
    b = m.enqueue([Track(video_id="v", title="S", artists=["A"])], "X", False, False)
    assert _wait(lambda: b.finished, timeout=20)
    assert b.items[0].status == ST_ERR and len(calls) == 1 + downloader.NET_MAX_FALSE


def test_real_error_stays_error(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "NET_PROBE", lambda h, p: False)

    def proc(track, dest, **kw):
        raise DownloadError("ERROR: [youtube] v: Video unavailable")

    m = _mgr(tmp_path, proc)
    b = m.enqueue([Track(video_id="v", title="S", artists=["A"])], "X", False, False)
    assert _wait(lambda: b.finished)
    assert b.items[0].status == ST_ERR


# ------------------------------------------------------------------ haqiqiy: lokal server uziladi va qaytadi
def test_real_server_outage_and_recovery(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=40",
                    "-c:a", "aac", "-b:a", "128k", str(root / "song.m4a")], check=True)
    size = os.path.getsize(root / "song.m4a")
    srv = RangeServer(str(root), rate=100_000).start()
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    media.EXTRA_OPTS.update(proxy="", retries=1, fragment_retries=1, socket_timeout=3)
    try:
        m0 = media.Media(video_id="generic:song", base="generic:song", title="Qo'shiq", url=srv.url("song.m4a"),
                         kind="audio", extractor="generic", uploader="Bojalar")
        job = media.with_opts(m0, {"mode": "audio", "afmt": "mp3", "kbps": 128})
        m = _mgr(tmp_path, downloader.process_any)
        b = m.enqueue([job], "Net", False, False)
        it = b.items[0]
        assert _wait(lambda: it.status == ST_RUN and it.progress > 0.2, timeout=20)
        srv.stop()                                       # internet uzildi
        assert _wait(lambda: it.status == ST_NET, timeout=30), (it.status, it.message)
        time.sleep(1.0)
        assert it.status == ST_NET                       # xato emas, kutmoqda
        before = sum(n for _, _, n in srv.log)
        srv.start()                                      # internet qaytdi (o'sha port)
        assert _wait(lambda: it.status == ST_DONE, timeout=40), (it.status, it.message)
        after = srv.log[-1]
        assert after[1] > 0, srv.log                     # qolgan joyidan (Range) davom etdi
        assert sum(n for _, _, n in srv.log) - before <= size - after[1] + 64 * 1024
        assert os.path.getsize(it.path) > 100_000
    finally:
        srv.stop()
        for k in ("retries", "fragment_retries", "socket_timeout"):
            media.EXTRA_OPTS.pop(k, None)
