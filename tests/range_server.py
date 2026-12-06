"""Sinov uchun lokal HTTP server: Range (davom ettirish), tezlik cheklovi, to'xtatib-qayta yoqish va jurnal.

Har GET so'rovi jurnalga yoziladi: (yo'l, boshlanish bayti, yuborilgan baytlar). Shu orqali yuklash boshidan
emas, qolgan joyidan davom etganini baytlar bilan isbotlash mumkin.
"""
from __future__ import annotations

import http.server
import os
import re
import socket
import threading
import time


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _file(self):
        path = os.path.join(self.server.root, self.path.split("?")[0].lstrip("/"))
        return path if os.path.isfile(path) else None

    def do_HEAD(self):
        self._serve(head=True)

    def do_GET(self):
        self._serve(head=False)

    def _serve(self, head: bool):
        path = self._file()
        if path is None:
            self.send_error(404)
            return
        size = os.path.getsize(path)
        start = 0
        m = re.match(r"bytes=(\d+)-", self.headers.get("Range", ""))
        if m:
            start = int(m.group(1))
            if start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
        else:
            self.send_response(200)
        ctype = "audio/mp4" if path.endswith(".m4a") else "application/octet-stream"
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size - start))
        self.end_headers()
        if head:
            return
        entry = [self.path, start, 0]
        self.server.log.append(entry)
        rate = self.server.rate
        chunk = 8192
        with open(path, "rb") as f:
            f.seek(start)
            while True:
                if self.server.dead.is_set():
                    break
                data = f.read(chunk)
                if not data:
                    break
                try:
                    self.wfile.write(data)
                except (ConnectionError, OSError):
                    break
                entry[2] += len(data)
                if rate:
                    time.sleep(len(data) / rate)


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class RangeServer:
    def __init__(self, root: str, rate: int = 0):
        self.root = root
        self.rate = rate          # bayt/s, 0 = cheklovsiz
        self.port = 0
        self.log: list[list] = []
        self._srv = None
        self._dead = threading.Event()

    def start(self):
        self._dead = threading.Event()
        srv = _Server(("127.0.0.1", self.port), _Handler)
        srv.root, srv.rate, srv.log, srv.dead = self.root, self.rate, self.log, self._dead
        self.port = srv.server_address[1]
        self._srv = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return self

    def stop(self):
        """Internet uzilishi: ochiq ulanishlar ham uziladi, port yopiladi."""
        self._dead.set()
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()
            self._srv = None

    def url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.port}/{name}"

    def served(self, name: str) -> list[tuple[int, int]]:
        return [(s, n) for p, s, n in self.log if p.lstrip("/").startswith(name)]


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False
