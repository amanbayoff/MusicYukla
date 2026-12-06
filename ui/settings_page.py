"""Sozlamalar sahifasi."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit,
                               QSpinBox, QVBoxLayout, QWidget)

from app.errors import friendly
from app.i18n import t
from app.paths import APP_NAME, APP_VERSION, find_tool
from app import updater

from .async_util import run_async
from .pages import ScrollPage
from .widgets import button, hsep, label


class SettingsPage(ScrollPage):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, with_actions=False, parent=parent)
        s = ctx.settings
        self.lay.addWidget(label(t("nav_settings"), "H1"))

        form = QFormLayout()
        form.setHorizontalSpacing(28)
        form.setVerticalSpacing(14)

        self.ed_dir = QLineEdit(ctx.manager.out_dir())
        self.ed_dir.setReadOnly(True)
        self.ed_dir.setMinimumWidth(420)
        btn_dir = button(t("s_choose"), None, "folder")
        btn_dir.clicked.connect(self._choose_dir)
        row = QHBoxLayout()
        row.addWidget(self.ed_dir, 1)
        row.addWidget(btn_dir)
        form.addRow(t("s_folder"), row)

        self.cmb_lang = QComboBox()
        self.cmb_lang.addItem("O'zbekcha (lotin)", "uz")
        self.cmb_lang.addItem("Русский", "ru")
        self.cmb_lang.setCurrentIndex(0 if s.get("language") == "uz" else 1)
        self.cmb_lang.currentIndexChanged.connect(self._lang)
        form.addRow(t("s_language"), self.cmb_lang)

        self.cmb_theme = QComboBox()
        for key in ("system", "dark", "light"):
            self.cmb_theme.addItem(t("theme_" + key), key)
        self.cmb_theme.setCurrentIndex(["system", "dark", "light"].index(s.get("theme")))
        self.cmb_theme.currentIndexChanged.connect(
            lambda i: ctx.theme.set_mode(self.cmb_theme.itemData(i)))
        form.addRow(t("s_theme"), self.cmb_theme)

        self.cmb_q = QComboBox()
        for q in (320, 256, 192, 128):
            self.cmb_q.addItem(f"{q} kbps", q)
        self.cmb_q.setCurrentIndex([320, 256, 192, 128].index(int(s.get("quality"))))
        self.cmb_q.currentIndexChanged.connect(lambda i: s.set("quality", self.cmb_q.itemData(i)))
        form.addRow(t("s_quality"), self.cmb_q)

        self.sp_par = QSpinBox()
        self.sp_par.setRange(1, 8)
        self.sp_par.setValue(int(s.get("parallel")))
        self.sp_par.valueChanged.connect(lambda v: s.set("parallel", int(v)))
        form.addRow(t("s_parallel"), self.sp_par)

        self.sp_len = QSpinBox()
        self.sp_len.setRange(40, 200)
        self.sp_len.setValue(int(s.get("max_name_len")))
        self.sp_len.valueChanged.connect(lambda v: s.set("max_name_len", int(v)))
        form.addRow(t("s_maxlen"), self.sp_len)

        self.cmb_cookies = QComboBox()
        for val, text in (("", t("cookies_none")), ("firefox", "Firefox"), ("edge", "Microsoft Edge"),
                          ("chrome", "Google Chrome"), ("opera", "Opera"), ("brave", "Brave")):
            self.cmb_cookies.addItem(text, val)
        self.cmb_cookies.setCurrentIndex(max(0, self.cmb_cookies.findData(s.get("cookies_browser"))))
        self.cmb_cookies.currentIndexChanged.connect(self._cookies)
        form.addRow(t("s_cookies"), self.cmb_cookies)

        defaults = QVBoxLayout()
        defaults.setSpacing(8)
        for key, text in (("zip_default", t("make_zip")), ("numbering_default", t("numbering")),
                          ("hide_versions_default", t("hide_versions")),
                          ("translit_filenames", t("s_translit"))):
            cb = QCheckBox(text)
            cb.setChecked(bool(s.get(key)))
            cb.toggled.connect(lambda on, k=key: s.set(k, bool(on)))
            defaults.addWidget(cb)
        form.addRow(t("s_defaults"), defaults)

        # yuklashlar va dastur xatti-harakati (har biri standart qiymati bilan config.DEFAULTS da)
        behavior = QVBoxLayout()
        behavior.setSpacing(8)
        self.cbs: dict[str, QCheckBox] = {}
        for key, text in self.behavior_options():
            cb = QCheckBox(text)
            cb.setChecked(bool(s.get(key)))
            cb.toggled.connect(lambda on, k=key: self._behavior(k, bool(on)))
            behavior.addWidget(cb)
            self.cbs[key] = cb
        form.addRow(t("s_behavior"), behavior)

        formw = QWidget()
        formw.setLayout(form)
        formw.setMaximumWidth(900)
        self.lay.addWidget(formw)
        self.lay.addWidget(hsep())

        # yt-dlp
        self.lay.addWidget(label(t("s_ytdlp"), "H2"))
        # versiya uchun yt_dlp paketini import qilish ~0.6 s: oyna ochilishini kutdirmasin, fonda o'qiladi
        self.lbl_ver = label(t("s_ytdlp_ver", v=f"… ({ctx.ytdlp_source})"), "Muted")
        self.lay.addWidget(self.lbl_ver)

        def _ver(v, lbl=self.lbl_ver, src=ctx.ytdlp_source):
            try:
                lbl.setText(t("s_ytdlp_ver", v=f"{v} ({src})"))
            except RuntimeError:  # sahifa qayta qurilgan (til/mavzu o'zgardi)
                pass

        # oyna chizilib, bosh sahifa yuklanishi boshlangandan keyin
        QTimer.singleShot(2000, lambda: run_async(updater.current_version, on_done=_ver))
        ff, js = find_tool("ffmpeg"), find_tool("deno")
        self.lay.addWidget(label(t("s_tools", ff=t("found") if ff else t("missing"),
                                   js=t("found") if js else t("missing")), "Small"))
        self.btn_upd = button(t("s_update"), "Primary", "download")
        self.btn_upd.clicked.connect(self.update_ytdlp)
        self.lbl_upd = label("", "Muted", wrap=True)
        cb_start = QCheckBox(t("s_check_start"))
        cb_start.setChecked(bool(s.get("check_ytdlp_on_start")))
        cb_start.toggled.connect(lambda on: s.set("check_ytdlp_on_start", bool(on)))
        self.btn_restart = button(t("restart_btn"), "Primary")
        self.btn_restart.clicked.connect(lambda: self.ctx.restart_app())
        self.btn_restart.hide()
        if getattr(ctx.app_ctx, "ytdlp_pending", ""):
            self._show_pending(ctx.app_ctx.ytdlp_pending)
        row2 = QHBoxLayout()
        row2.addWidget(self.btn_upd)
        row2.addWidget(self.btn_restart)
        row2.addWidget(self.lbl_upd, 1)
        self.lay.addLayout(row2)
        self.lay.addWidget(cb_start)
        self.lay.addWidget(hsep())
        self.lay.addWidget(label(f"{APP_NAME} {APP_VERSION} · Python · PySide6 · yt-dlp · ytmusicapi · ffmpeg · mutagen",
                                 "Small"))
        self.lay.addStretch(1)

    @staticmethod
    def behavior_options() -> list[tuple[str, str]]:
        from app import autostart
        opts = [("auto_resume", t("s_auto_resume")), ("normalize", t("s_normalize")), ("notify", t("s_notify"))]
        if autostart.supported():
            opts.append(("autostart", t("s_autostart")))
        return opts

    def _behavior(self, key: str, on: bool):
        if key == "autostart":
            from app import autostart
            if not autostart.set_enabled(on):
                self.ctx.toast(t("autostart_fail"), error=True)
                self.cbs[key].blockSignals(True)
                self.cbs[key].setChecked(not on)
                self.cbs[key].blockSignals(False)
                return
        self.ctx.settings.set(key, on)

    def _cookies(self, i):
        from app import downloader
        val = self.cmb_cookies.itemData(i)
        self.ctx.settings.set("cookies_browser", val)
        downloader.COOKIES_BROWSER = val

    def _choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("s_folder"), self.ed_dir.text())
        if d:
            self.ctx.settings.set("download_dir", d)
            self.ed_dir.setText(d)

    def _lang(self, i):
        self.ctx.settings.set("language", self.cmb_lang.itemData(i))
        self.ctx.change_language()

    def update_ytdlp(self, silent: bool = False):
        app_ctx = self.ctx.app_ctx
        pending = getattr(app_ctx, "ytdlp_pending", "")
        if pending:  # yangisi allaqachon yuklangan, faqat qayta ishga tushirish kerak
            self._show_pending(pending)
            if not silent:
                self.ctx.ytdlp_updated(pending)
            return
        if getattr(app_ctx, "ytdlp_updating", False):
            return
        app_ctx.ytdlp_updating = True
        self.btn_upd.setEnabled(False)
        self.lbl_upd.setText(t("upd_running", p=0))

        def alive(fn):
            def wrapper(*a):
                app_ctx.ytdlp_updating = False
                try:
                    fn(*a)
                except RuntimeError:  # oyna qayta qurilgan
                    pass
            return wrapper

        @alive
        def done(res):
            import time
            self.ctx.settings.set("ytdlp_last_check", time.time())
            self.btn_upd.setEnabled(True)
            updated, ver = res
            if updated:
                self._show_pending(ver)
                self.ctx.ytdlp_updated(ver)
                return
            msg = t("upd_latest", v=ver)
            self.lbl_upd.setText(msg)
            if not silent:
                self.ctx.toast(msg)

        @alive
        def fail(e):
            self.btn_upd.setEnabled(True)
            msg = t("upd_fail", e=friendly(e))
            self.lbl_upd.setText(msg)
            if not silent:
                self.ctx.toast(msg, error=True)

        def prog(p):
            try:
                self.lbl_upd.setText(t("upd_running", p=p))
                self.ctx.update_bar.show_progress(t("upd_running", p=p))
            except RuntimeError:
                pass

        run_async(updater.update, on_done=done, on_error=fail, on_progress=prog)

    def _show_pending(self, ver: str):
        self.lbl_upd.setText(t("upd_restart_msg", v=ver))
        self.btn_restart.show()
