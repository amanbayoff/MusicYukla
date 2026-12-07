"""Bitta nusxa: dastur fonda (trayda) ishlayotganda qayta ochilsa, yangi nusxa o'rniga mavjud oyna ko'rsatiladi."""
from __future__ import annotations

import getpass
import hashlib

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def server_name(suffix: str = "") -> str:
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = "user"
    return "YuklaPro-" + hashlib.sha1((user + suffix).encode()).hexdigest()[:12]


def notify_running(name: str, timeout_ms: int = 1500) -> bool:
    """Ishlayotgan nusxa bo'lsa, unga "show" yuboradi va True qaytaradi (u javob bersa)."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(b"show\n")
    sock.flush()
    ok = sock.waitForReadyRead(timeout_ms) and bytes(sock.readAll().data()).startswith(b"ok")
    sock.disconnectFromServer()
    return ok


class SingleInstance(QObject):
    show_requested = Signal()

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._conn)

    def listen(self) -> bool:
        if self.server.listen(self.name):
            return True
        QLocalServer.removeServer(self.name)   # avvalgi yiqilgan nusxadan qolgan nom (Linux/Mac)
        return self.server.listen(self.name)

    def close(self):
        """Qayta ishga tushirishdan oldin: yangi nusxa bizga ulanmasin."""
        self.server.close()

    def _conn(self):
        while self.server.hasPendingConnections():
            s = self.server.nextPendingConnection()
            s.readyRead.connect(lambda s=s: self._read(s))
            s.disconnected.connect(s.deleteLater)

    def _read(self, s: QLocalSocket):
        data = bytes(s.readAll().data())
        if b"show" in data:
            s.write(b"ok\n")
            s.flush()
            self.show_requested.emit()
