"""Mini-pleer: asosiy oyna yashiriladi, ekranning o'ng pastida kichik, doim ustida turadigan oyna qoladi
(qo'shiq nomi, ijrochi, ⏮ ⏯ ⏭ ⏹, to'liq oynaga qaytish, dasturdan chiqish). Pastki pleer (ui/player.py) orqali
ishlaydi - o'z qo'shig'imiz ham, YouTube Music ham shu tugmalar bilan boshqariladi."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from app.i18n import t

from . import icons
from .scale import px
from .theme import C
from .titlebar import start_move
from .widgets import ElideLabel, button

MARGIN = 16


class MiniPlayer(QFrame):
    restore_requested = Signal()
    quit_requested = Signal()

    def __init__(self, player, parent=None):
        super().__init__(None)   # alohida yuqori darajadagi oyna (asosiy oyna yashirilganda ham ko'rinadi)
        self.player = player
        self.setObjectName("MiniPlayer")
        self.setWindowTitle("YuklaPro")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.title = ElideLabel("", "H3")
        self.sub = ElideLabel("", "Muted")
        self.btn_prev = button("", "Icon", "prev", t("mini_prev"))
        self.btn_play = button("", "Icon", "play", t("mini_play"))
        self.btn_next = button("", "Icon", "next", t("mini_next"))
        self.btn_stop = button("", "Icon", "stop", t("mini_stop"))
        self.btn_restore = button("", "Icon", "win_max", t("mini_restore"))
        self.btn_quit = button("", "Icon", "power", t("quit_app"))
        self.btn_restore.setAccessibleName(t("mini_restore"))
        self.btn_quit.setAccessibleName(t("quit_app"))

        lay = QVBoxLayout(self)
        self.lay = lay
        lay.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(4)
        info = QVBoxLayout()
        info.setSpacing(0)
        info.addWidget(self.title)
        info.addWidget(self.sub)
        top.addLayout(info, 1)
        top.addWidget(self.btn_restore)
        top.addWidget(self.btn_quit)
        lay.addLayout(top)
        ctr = QHBoxLayout()
        ctr.setSpacing(4)
        ctr.addStretch(1)
        for b in (self.btn_prev, self.btn_play, self.btn_next, self.btn_stop):
            ctr.addWidget(b)
        ctr.addStretch(1)
        lay.addLayout(ctr)

        self.btn_prev.clicked.connect(player.prev)
        self.btn_play.clicked.connect(player.toggle)
        self.btn_next.clicked.connect(player.next)
        self.btn_stop.clicked.connect(player.stop)
        self.btn_restore.clicked.connect(self.restore_requested)
        self.btn_quit.clicked.connect(self.quit_requested)
        player.state_changed.connect(self.sync)
        self.apply_scale()
        self.sync()

    def apply_scale(self):
        m = px(10)
        self.lay.setContentsMargins(m, px(8), m, px(8))
        self.setFixedSize(px(340), px(112))

    def sync(self):
        p = self.player
        title, sub = p.display()
        self.title.setText(title or t("player_idle"))
        self.sub.setText(sub)
        playing = p.is_playing
        self.btn_play.setProperty("icon_name", "pause" if playing else "play")
        self.refresh_theme()
        self.btn_play.setEnabled(p.has_media())
        self.btn_stop.setEnabled(p.has_media())
        self.btn_prev.setEnabled(p.btn_prev.isEnabled())
        self.btn_next.setEnabled(p.btn_next.isEnabled())

    def refresh_theme(self):
        for b in (self.btn_prev, self.btn_play, self.btn_next, self.btn_stop, self.btn_restore, self.btn_quit):
            b.setIcon(icons.icon(b.property("icon_name"), C["text"], 22))

    def place(self, screen=None):
        """Ekranning ish maydoni (vazifalar paneli chiqarib tashlangan) o'ng pastki burchagiga. screen - asosiy
        oyna turgan monitor (bir nechta monitor bo'lsa mini-pleer o'sha yerda chiqadi)."""
        scr = screen or self.screen() or QGuiApplication.primaryScreen()
        if scr is None:
            return
        if self.windowHandle() is not None and self.windowHandle().screen() is not scr:
            self.windowHandle().setScreen(scr)
        g = scr.availableGeometry()
        m = px(MARGIN)
        self.move(g.right() - self.width() - m + 1, g.bottom() - self.height() - m + 1)

    def closeEvent(self, e):
        # Alt+F4 va h.k.: asosiy oyna yashirin qolib, dastur ko'rinmay qolmasin - to'liq oyna qaytadi
        if self.isVisible():
            self.restore_requested.emit()
        super().closeEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and start_move(self):
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.restore_requested.emit()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)
