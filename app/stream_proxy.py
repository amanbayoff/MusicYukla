"""Videoni/musiqani keshga yuklamasdan, darhol ijro etish uchun ichki oqim serveri (faqat 127.0.0.1).

QMediaPlayer googlevideo va boshqa saytlarga kerakli sarlavhalarni (User-Agent, Referer, Cookie) yubora olmaydi,
Windows'da https/HLS ochilmay qolardi va dastur butun videoni keshga yuklab, keyin ko'rsatardi. Endi pleer
http://127.0.0.1:<port>/s/<token>/... manzilini ochadi, bu server esa asl manzildan to'g'ri sarlavhalar bilan
bo'lak-bo'lak olib, darhol uzatadi:
- oddiy fayl (mp4/m4a/webm): pleerning Range so'rovlari uzatiladi (oldinga/orqaga o'tish ishlaydi); YouTube katta
  bo'laklarni sekinlashtiradi, shuning uchun asl manbadan CHUNK baytdan so'raladi;
- HLS (m3u8): ro'yxat o'qiladi va ichidagi barcha manzillar (segmentlar, ichki ro'yxatlar, kalitlar) shu serverga
  qayta yoziladi.
"""
from __future__ import annotations

import http.server
import os
import re
import socketserver
import threading
import uuid
from collections import OrderedDict
from urllib.parse import urljoin

CHUNK = 10 * 1024 * 1024          # asl manbadan bitta so'rovda olinadigan eng ko'p bayt (yt-dlp ham shunday)
MAX_ENTRIES = 20000               # eski tokenlar (segmentlar) unutiladi
TIMEOUT = 20
_PASS_HEADERS = ("Content-Type", "Last-Modified", "ETag")


class _Entry:
    __slots__ = ("url", "headers", "kind")

    def __init__(self, url: str, headers: dict, kind: str):
        self.url, self.headers, self.kind = url, headers, kind


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class StreamProxy:
    def __init__(self):
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, _Entry] = OrderedDict()
        self._by_url: dict[tuple, str] = {}
        self._srv = _Server(("127.0.0.1", 0), _Handler)
        self._srv.proxy = self
        self.port = self._srv.server_address[1]
        threading.Thread(target=self._srv.serve_forever, name="stream-proxy", daemon=True).start()
        import requests   # ishga tushishni sekinlashtirmasin; birinchi ijrogacha yt-dlp uni yuklagan bo'ladi
        self.session = requests.Session()
        self.errors: list[str] = []          # oxirgi xatolar (diagnostika, testlar)

    # ------------------------------------------------------------------ API
    def register(self, url: str, headers: dict | None = None, hls: bool | None = None, name: str = "") -> str:
        """Asl manzil uchun lokal manzil qaytaradi. hls=None - URL bo'yicha taxmin (javob turi ham tekshiriladi)."""
        headers = {str(k): str(v) for k, v in (headers or {}).items() if v is not None}
        if hls is None:
            hls = ".m3u8" in url.split("?")[0] or "/manifest/hls" in url
        kind = "hls" if hls else "file"
        key = (url, tuple(sorted(headers.items())))
        with self._lock:
            token = self._by_url.get(key)
            if token is None or token not in self._entries:
                token = uuid.uuid4().hex[:16]
                self._entries[token] = _Entry(url, headers, kind)
                self._by_url[key] = token
                while len(self._entries) > MAX_ENTRIES:
                    old, e = self._entries.popitem(last=False)
                    self._by_url.pop((e.url, tuple(sorted(e.headers.items()))), None)
        if not name:
            name = "index.m3u8" if hls else "media"
        return f"http://127.0.0.1:{self.port}/s/{token}/{name}"

    def entry(self, token: str) -> _Entry | None:
        with self._lock:
            return self._entries.get(token)

    def note(self, msg: str):
        self.errors = (self.errors + [msg])[-20:]

    # ------------------------------------------------------------------ HLS
    def rewrite_playlist(self, text: str, base: str, headers: dict) -> str:
        fmp4 = "#EXT-X-MAP" in text
        is_master = "#EXT-X-STREAM-INF" in text
        out = []
        n = 0

        def local(uri: str, playlist: bool) -> str:
            nonlocal n
            absu = urljoin(base, uri.strip())
            if playlist:
                return self.register(absu, headers, hls=True, name="index.m3u8")
            n += 1
            ext = os.path.splitext(absu.split("?")[0])[1].lower()
            if ext not in (".ts", ".m4s", ".mp4", ".aac", ".m4a", ".key", ".vtt"):
                ext = ".m4s" if fmp4 else ".ts"
            return self.register(absu, headers, hls=False, name=f"seg{n}{ext}")

        for line in text.splitlines():
            s = line.strip()
            if not s:
                out.append(line)
            elif s.startswith("#"):
                def attr(m, tag=s):
                    pl = tag.startswith("#EXT-X-MEDIA") or tag.startswith("#EXT-X-I-FRAME-STREAM-INF")
                    return f'URI="{local(m.group(1), pl)}"'
                out.append(re.sub(r'URI="([^"]+)"', attr, line))
            else:
                out.append(local(s, is_master or ".m3u8" in s.split("?")[0]))
        return "\n".join(out) + "\n"


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "YuklaPro"

    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self._serve(head=True)

    def do_GET(self):
        self._serve(head=False)

    def _serve(self, head: bool):
        proxy: StreamProxy = self.server.proxy
        m = re.match(r"^/s/([0-9a-f]+)(/|$)", self.path)
        e = proxy.entry(m.group(1)) if m else None
        if e is None:
            self._empty(404)
            return
        try:
            if e.kind == "hls":
                self._playlist(proxy, e, head)
            else:
                self._file(proxy, e, head)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass                                         # pleer o'zi uzdi (o'tkazish, to'xtatish)
        except Exception as ex:                          # tarmoq/asl server xatosi
            proxy.note(f"{type(ex).__name__}: {ex}")
            try:
                self._empty(502)
            except OSError:
                pass

    def _empty(self, code: int, extra: dict | None = None):
        self.send_response(code)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _playlist(self, proxy: StreamProxy, e: _Entry, head: bool):
        r = proxy.session.get(e.url, headers=e.headers, timeout=TIMEOUT)
        if r.status_code >= 400:
            proxy.note(f"HTTP {r.status_code}: playlist")
            self._empty(r.status_code)
            return
        body = proxy.rewrite_playlist(r.text, r.url or e.url, e.headers).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.apple.mpegurl")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _file(self, proxy: StreamProxy, e: _Entry, head: bool):
        start, end = 0, None
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "") or "")
        ranged = bool(m and m.group(1))
        if ranged:
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else None
        # birinchi bo'lak: umumiy hajm va turini bilib olish
        first_end = start + CHUNK - 1 if end is None else min(end, start + CHUNK - 1)
        r = proxy.session.get(e.url, headers={**e.headers, "Range": f"bytes={start}-{first_end}"},
                              timeout=TIMEOUT, stream=True)
        ctype = r.headers.get("Content-Type", "")
        if r.status_code < 400 and "mpegurl" in ctype.lower() and start == 0:
            r.close()                                    # aslida HLS ro'yxati ekan
            e.kind = "hls"
            self._playlist(proxy, e, head)
            return
        if r.status_code == 416:
            r.close()
            self._empty(416, {"Content-Range": r.headers.get("Content-Range", "bytes */0")})
            return
        if r.status_code >= 400:
            proxy.note(f"HTTP {r.status_code}")
            r.close()
            self._empty(r.status_code)
            return
        total = None
        cr = r.headers.get("Content-Range", "")
        mm = re.match(r"bytes (\d+)-(\d+)/(\d+|\*)", cr)
        if r.status_code == 206 and mm and mm.group(3) != "*":
            total = int(mm.group(3))
        elif r.status_code == 200:                       # Range qo'llab-quvvatlanmaydi: butun fayl keladi
            cl = r.headers.get("Content-Length")
            total = int(cl) if cl and cl.isdigit() else None
        last = (min(end, total - 1) if end is not None else total - 1) if total is not None else end
        if total is not None and start >= total:
            r.close()
            self._empty(416, {"Content-Range": f"bytes */{total}"})
            return
        self.send_response(206 if ranged else 200)
        for h in _PASS_HEADERS:
            if r.headers.get(h):
                self.send_header(h, r.headers[h])
        self.send_header("Accept-Ranges", "bytes")
        if last is not None:
            if ranged:
                self.send_header("Content-Range", f"bytes {start}-{last}/{total if total is not None else '*'}")
            self.send_header("Content-Length", str(last - start + 1))
        else:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if head:
            r.close()
            return
        pos = start
        skip = start if r.status_code == 200 else 0      # Range'siz javob: kerakli joygacha o'tkazamiz
        while True:
            for chunk in r.iter_content(65536):
                if skip:
                    if len(chunk) <= skip:
                        skip -= len(chunk)
                        continue
                    chunk, skip = chunk[skip:], 0
                if last is not None and pos + len(chunk) > last + 1:
                    chunk = chunk[:last + 1 - pos]
                if chunk:
                    self.wfile.write(chunk)
                    pos += len(chunk)
                if last is not None and pos > last:
                    break
            r.close()
            if last is None or pos > last or r.status_code == 200:
                break
            nxt = min(last, pos + CHUNK - 1)
            r = proxy.session.get(e.url, headers={**e.headers, "Range": f"bytes={pos}-{nxt}"},
                                  timeout=TIMEOUT, stream=True)
            if r.status_code != 206:
                proxy.note(f"HTTP {r.status_code} @ {pos}")
                r.close()
                break


_proxy: StreamProxy | None = None
_plock = threading.Lock()


def recent_errors() -> list[str]:
    return list(_proxy.errors[-3:]) if _proxy is not None else []


def get() -> StreamProxy:
    global _proxy
    with _plock:
        if _proxy is None:
            _proxy = StreamProxy()
        return _proxy


def wrap(info: dict) -> str:
    """stream_video/stream_info natijasidan pleer ochadigan lokal manzil."""
    url = info.get("url") or ""
    if not url or not url.startswith(("http://", "https://")):
        return url
    proto = info.get("protocol") or ""
    hls = True if proto.startswith("m3u8") else None
    return get().register(url, info.get("headers") or {}, hls=hls)
