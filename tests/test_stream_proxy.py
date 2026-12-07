"""Ichki oqim serveri: Range uzatish, bo'laklab olish, sarlavhalar, HLS qayta yozish, Qt pleer orqali ijro."""
import http.server
import os
import re
import shutil
import socketserver
import subprocess
import threading
import time

import pytest
import requests

from app import stream_proxy


class _Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        srv = self.server
        srv.log.append((self.path, self.headers.get("Range"), self.headers.get("User-Agent")))
        if srv.need_ua and self.headers.get("User-Agent") != srv.need_ua:
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path = os.path.join(srv.root, self.path.split("?")[0].lstrip("/"))
        if not os.path.isfile(path):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = open(path, "rb").read()
        ctype = "application/vnd.apple.mpegurl" if path.endswith(".m3u8") else "video/mp4"
        m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if m and srv.ranges:
            a = int(m.group(1))
            b = min(int(m.group(2)) if m.group(2) else len(data) - 1, len(data) - 1)
            if a >= len(data):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{len(data)}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = data[a:b + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
        else:
            body = data
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


@pytest.fixture
def up(tmp_path):
    srv = _Srv(("127.0.0.1", 0), _Up)
    srv.root, srv.log, srv.need_ua, srv.ranges = str(tmp_path), [], "", True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.base = f"http://127.0.0.1:{srv.server_address[1]}"
    yield srv
    srv.shutdown()


@pytest.fixture
def proxy(monkeypatch):
    monkeypatch.setattr(stream_proxy, "CHUNK", 1000)
    return stream_proxy.StreamProxy()


def test_full_and_range_in_chunks(up, proxy, tmp_path):
    data = os.urandom(4500)
    (tmp_path / "v.mp4").write_bytes(data)
    up.need_ua = "YP-UA"
    loc = proxy.register(up.base + "/v.mp4?sig=1", {"User-Agent": "YP-UA"})
    assert loc.startswith("http://127.0.0.1:")
    r = requests.get(loc, timeout=5)
    assert r.status_code == 200 and r.content == data and r.headers["Content-Length"] == "4500"
    assert [x[1] for x in up.log] == ["bytes=0-999", "bytes=1000-1999", "bytes=2000-2999", "bytes=3000-3999",
                                      "bytes=4000-4499"]
    r = requests.get(loc, headers={"Range": "bytes=1500-"}, timeout=5)
    assert r.status_code == 206 and r.content == data[1500:]
    assert r.headers["Content-Range"] == "bytes 1500-4499/4500"
    r = requests.get(loc, headers={"Range": "bytes=10-19"}, timeout=5)
    assert r.status_code == 206 and r.content == data[10:20]
    r = requests.get(loc, headers={"Range": "bytes=9999-"}, timeout=5)
    assert r.status_code == 416


def test_upstream_without_range_support(up, proxy, tmp_path):
    data = os.urandom(3000)
    (tmp_path / "v.mp4").write_bytes(data)
    up.ranges = False
    loc = proxy.register(up.base + "/v.mp4", {})
    assert requests.get(loc, timeout=5).content == data
    r = requests.get(loc, headers={"Range": "bytes=2500-"}, timeout=5)
    assert r.status_code == 206 and r.content == data[2500:]


def test_errors(up, proxy):
    assert requests.get(proxy.register(up.base + "/yoq.mp4", {}), timeout=5).status_code == 404
    assert requests.get(f"http://127.0.0.1:{proxy.port}/s/abc/x", timeout=5).status_code == 404
    up.need_ua = "boshqa"
    (os.path.join(up.root, "a.mp4"))
    open(os.path.join(up.root, "a.mp4"), "wb").write(b"x" * 10)
    assert requests.get(proxy.register(up.base + "/a.mp4", {}), timeout=5).status_code == 403
    assert any("403" in e for e in proxy.errors)


def test_hls_rewrite(up, proxy, tmp_path):
    os.makedirs(tmp_path / "hls" / "v")
    (tmp_path / "hls" / "master.m3u8").write_text(
        "#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID=\"a\",URI=\"a/index.m3u8\"\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=1\nv/index.m3u8?x=1\n")
    (tmp_path / "hls" / "v" / "index.m3u8").write_text(
        f"#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"key.bin\"\n#EXTINF:2,\nseg/0\n#EXTINF:2,\n{up.base}/hls/v/s1.ts\n")
    (tmp_path / "hls" / "v" / "seg").mkdir()
    (tmp_path / "hls" / "v" / "seg" / "0").write_bytes(b"TS0")
    loc = proxy.register(up.base + "/hls/master.m3u8", {"User-Agent": "U"})
    assert loc.endswith("/index.m3u8")
    master = requests.get(loc, timeout=5).text
    assert up.base not in master and master.count(f"127.0.0.1:{proxy.port}") == 2
    sub = next(ln for ln in master.splitlines() if ln.startswith("http"))
    media = requests.get(sub, timeout=5).text
    lines = [ln for ln in media.splitlines() if ln.startswith("http")]
    assert len(lines) == 2 and lines[0].endswith(".ts") and "key.bin" not in media and up.base not in media
    assert requests.get(lines[0], timeout=5).content == b"TS0"
    assert ("/hls/v/seg/0", "bytes=0-999", "U") in up.log


def test_wrap():
    assert stream_proxy.wrap({"url": "/c/x.mp4"}) == "/c/x.mp4"
    loc = stream_proxy.wrap({"url": "https://example.com/a?b", "protocol": "m3u8_native", "headers": {"A": "1"}})
    assert loc.startswith("http://127.0.0.1:") and loc.endswith("index.m3u8")
    assert stream_proxy.wrap({"url": "https://example.com/a?b", "protocol": "m3u8_native",
                              "headers": {"A": "1"}}) == loc


def _qt_frames(url: str, seconds: float = 15) -> tuple[int, str]:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
    app = QGuiApplication.instance() or QGuiApplication([])
    sink, player = QVideoSink(), QMediaPlayer()
    frames = []
    sink.videoFrameChanged.connect(lambda f: frames.append(1))
    player.setVideoSink(sink)
    player.setSource(QUrl(url))
    player.play()
    end = time.time() + seconds
    while time.time() < end and len(frames) < 10 and not player.error().value:
        app.processEvents()
        time.sleep(0.01)
    player.stop()
    return len(frames), player.errorString()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg yo'q")
@pytest.mark.parametrize("kind", ["mp4", "hls"])
def test_qt_plays_through_proxy(up, tmp_path, kind):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    src = ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=4", "-f", "lavfi", "-i",
           "sine=duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    if kind == "mp4":
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *src, "-movflags", "+faststart",
                        str(tmp_path / "v.mp4")], check=True)
        url = up.base + "/v.mp4?sig=abc"
    else:
        (tmp_path / "h").mkdir()
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *src, "-f", "hls", "-hls_time", "1",
                        "-hls_list_size", "0", "-hls_segment_filename", str(tmp_path / "h" / "s%d"),
                        str(tmp_path / "h" / "p.m3u8")], check=True)
        url = up.base + "/h/p.m3u8"
    up.need_ua = "YP-UA"                                  # pleer o'zi bu sarlavhani yubormaydi
    loc = stream_proxy.get().register(url, {"User-Agent": "YP-UA"})
    n, err = _qt_frames(loc)
    assert n >= 10, err
