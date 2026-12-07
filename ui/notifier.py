"""Windows bildirishnomasi (QSystemTrayIcon orqali; Windows 10/11 da tizim bildirishnomasi bo'lib chiqadi)."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon

from app.paths import asset


class Notifier(QObject):
    clicked = Signal()      # bildirishnoma bosildi -> "Yuklashlar"
    opened = Signal()       # tray belgisi bosildi -> oyna (fondan qaytish)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tray: QSystemTrayIcon | None = None
        self.sent: list[tuple[str, str]] = []

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def _ensure(self) -> QSystemTrayIcon:
        if self._tray is None:
            self._tray = QSystemTrayIcon(QIcon(asset("icon_small.png")), self)
            self._tray.setToolTip("YuklaPro")
            self._tray.messageClicked.connect(self.clicked)
            # tizim tepsisidagi belgini bosish ham oynani ochadi
            self._tray.activated.connect(lambda reason: self.opened.emit()
                                         if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                                                       QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        if not self._tray.isVisible():
            self._tray.show()   # bildirishnoma chiqishi uchun belgi ko'rinib turishi kerak
        return self._tray

    def set_menu(self, menu, tooltip: str = "YuklaPro") -> None:
        """Musiqa pleeri: tray belgisi menyusi (ijro/pauza, keyingi...) - belgi ko'rinib turadi."""
        if not self.available():
            return
        tray = self._ensure()
        if tray.contextMenu() is not menu:
            tray.setContextMenu(menu)
        tray.setToolTip(tooltip[:120])

    def hide(self) -> None:
        if self._tray is not None:
            self._tray.hide()

    def notify(self, title: str, text: str) -> bool:
        if not self.available():
            return False
        self._ensure().showMessage(title, text, QSystemTrayIcon.MessageIcon.Information, 8000)
        self.sent.append((title, text))
        return True
