"""Sahifalar ustidagi xabar paneli: yt-dlp yoki dastur yangilanishi - "Yangilash" taklifi,
yuklanish foizi yoki "Qayta ishga tushirish"."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout

from app.i18n import t

from .widgets import button, label


class UpdateBar(QFrame):
    update_clicked = Signal()
    app_update_clicked = Signal()
    restart_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 10, 10)
        lay.setSpacing(10)
        self.text = label("", None, wrap=True)
        self.btn_update = button(t("upd_btn"), "Primary", "download")
        self.btn_restart = button(t("restart_btn"), "Primary")
        self.btn_close = button("✕", "Icon", tooltip=t("close"))
        lay.addWidget(self.text, 1)
        lay.addWidget(self.btn_update)
        lay.addWidget(self.btn_restart)
        lay.addWidget(self.btn_close)
        self.btn_update.clicked.connect(self._update)
        self.btn_restart.clicked.connect(self.restart_clicked)
        self.btn_close.clicked.connect(self.hide)
        self.mode = ""
        self._app_state = ""
        self.hide()

    def _update(self):
        (self.app_update_clicked if self.mode == "app" else self.update_clicked).emit()

    def show_offer(self, err: str):
        self.mode = "offer"
        self.text.setText(t("upd_offer", e=err))
        self.btn_update.setEnabled(True)
        self.btn_update.show()
        self.btn_restart.hide()
        self.show()

    def show_progress(self, text: str):
        if self.mode == "offer" and self.isVisible():
            self.text.setText(text)
            self.btn_update.setEnabled(False)

    def show_restart(self, ver: str):
        self.mode = "restart"
        self.text.setText(t("upd_restart_msg", v=ver))
        self.btn_update.hide()
        self.btn_restart.show()
        self.show()

    def show_app(self, au):
        """Dastur yangilanishi (ui.app_update.AppUpdate). Holat o'zgarganda qayta ko'rinadi (✕ dan keyin ham),
        yt-dlp taklifi ochiq bo'lsa uni yopmaydi."""
        from .app_update import AVAILABLE, DOWNLOADING, ERROR, READY
        if au.state not in (AVAILABLE, DOWNLOADING, READY, ERROR):
            if self.mode == "app":
                self.hide()
            return
        if self.isVisible() and self.mode == "offer":
            return
        if au.state == ERROR and self.mode != "app":
            return  # jim tekshirish xatosi panelda ko'rsatilmaydi
        changed = au.state != self._app_state
        self._app_state = au.state
        self.mode = "app"
        self.text.setText(au.text())
        self.btn_update.setVisible(au.state == AVAILABLE)
        self.btn_update.setEnabled(True)
        self.btn_restart.setVisible(au.state == READY)
        if changed:
            self.show()
