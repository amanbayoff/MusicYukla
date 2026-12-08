"""YuklaPro — artistning barcha qo'shiqlarini MP3 qilib yuklash (YouTube Music)."""
from __future__ import annotations

import os
import sys
import time


def _setup_logging():
    """Oynali .exe da stdout/stderr yo'q: kutubxonalar print qilsa yiqilmasin; xatolar logga yozilsin."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    import traceback
    from app.paths import data_dir

    log = os.path.join(data_dir(), "error.log")

    def hook(tp, val, tb):
        try:
            if os.path.isfile(log) and os.path.getsize(log) > 1_000_000:
                os.remove(log)
            from app.paths import APP_VERSION
            with open(log, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + f"[{APP_VERSION}] "
                        + "".join(traceback.format_exception(tp, val, tb)) + "\n")
        except OSError:
            pass
        sys.__stderr__ and traceback.print_exception(tp, val, tb)

    sys.excepthook = hook
    from app.paths import log_session_start
    log_session_start()


def main() -> int:
    # MusicYukla -> YuklaPro: eski sozlamalar/navbat papkasi ko'chiriladi (data_dir() yangisini yaratishidan oldin!)
    from app.paths import migrate_legacy
    try:
        migrate_legacy()
    except OSError:
        pass
    _setup_logging()
    # yangilangan yt-dlp bo'lsa, ichki versiyadan oldin ulanadi (import qilishdan oldin!)
    from app.paths import setup_ytdlp_path
    ytdlp_source = setup_ytdlp_path()

    if "--selftest" in sys.argv:
        return selftest(ytdlp_source)

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from app.config import Settings
    from app.downloader import DownloadManager
    from app.history import History
    from app.i18n import set_language, t
    from app.ytm import YTM
    from ui.theme import ThemeManager, app_font

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)  # ichki brauzer (WebEngine) uchun
    # media tugmalarni Chromium o'zi ushlamasin (yashirin pleer sahifasini to'g'ridan-to'g'ri to'xtatib qo'yardi):
    # ularni dastur o'zi boshqaradi (ui/mediakeys.py)
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "HardwareMediaKeyHandling" not in flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (flags + " --disable-features=HardwareMediaKeyHandling").strip()
    app = QApplication(sys.argv)
    app.setApplicationName("YuklaPro")
    # oyna yopilsa dastur trayda qolishi mumkin (fonda ishlash); haqiqiy chiqish MainWindow.closeEvent/quit_app da
    app.setQuitOnLastWindowClosed(False)
    # bitta nusxa: fonda ishlayotgan bo'lsa, o'sha oyna ochiladi
    from ui.single_instance import SingleInstance, notify_running, server_name
    inst_name = server_name(os.environ.get("APPDATA", ""))
    if not os.environ.get("YUKLAPRO_MULTI") and notify_running(inst_name):
        return 0
    instance = SingleInstance(inst_name)
    instance.listen()
    app.setStyle("Fusion")
    app.setFont(app_font())

    class Ctx:
        pass

    ctx = Ctx()
    ctx.settings = Settings()
    set_language(ctx.settings.get("language"))
    ctx.history = History()
    from app import downloader
    downloader.COOKIES_BROWSER = ctx.settings.get("cookies_browser")
    downloader.COOKIES_FILE = ctx.settings.get("cookies_file")
    downloader.ON_EXISTS = ctx.settings.get("on_exists")
    downloader.set_rate_limit(ctx.settings.get("rate_limit_kbs"), ctx.settings.get("parallel"))
    from app.queue_store import QueueStore, cleanup_partials
    ctx.manager = DownloadManager(ctx.settings, ctx.history, store=QueueStore())
    # tugallanmagan yuklashlar: avtomatik davom (sozlama) yoki qayta ishga tushirishdan keyin (--resume)
    ctx.manager.restore(resume=should_resume(ctx.settings, sys.argv))
    try:
        cleanup_partials()  # 7 kundan eski chala fayllar
    except OSError:
        pass
    # oyna yopilib, dastur chiqayotganda: ishlayotganlar to'xtatiladi va "kutmoqda" bo'lib saqlanadi
    app.aboutToQuit.connect(lambda: ctx.manager.shutdown())
    # Windows bilan birga ishga tushish: dastur ko'chgan/yangilangan bo'lsa yo'l yangilanadi
    from app import autostart
    autostart.sync(bool(ctx.settings.get("autostart")))
    ctx.ytm = YTM()
    ctx.theme = ThemeManager(app, ctx.settings)
    ctx.ytdlp_source = ytdlp_source
    ctx.window = None
    from ui.app_update import AppUpdate
    ctx.app_update = AppUpdate(ctx.settings)
    from ui.yt_login import YtLogin
    ctx.yt_login = YtLogin(ctx.settings)
    ctx.relaunch_args = None  # dastur yangilanishi qo'llangach qayta ochish buyrug'i

    from ui.main_window import SETTINGS, MainWindow

    def build(page=None):
        old = ctx.window
        set_language(ctx.settings.get("language"))
        win = MainWindow(ctx)
        if old is not None:
            if old.mediakeys is not None:      # tugmalar yangi oynaga o'tishi uchun
                old.mediakeys.unregister()
            win.setGeometry(old.geometry())
            if old.isMaximized():
                win.showMaximized()
            else:
                win.show()
            old._force_close = True
            old._replaced = True               # til almashdi: oyna yangisiga almashtirilmoqda, dastur chiqmaydi
            old.player.stop()
            old.close()
            old.deleteLater()
        elif "--minimized" in sys.argv:  # Windows bilan birga ishga tushganda
            if win.can_background():
                win.go_background()          # faqat tray belgisi (oyna yaratilmaydi - xotira tejaladi)
            else:
                win.showMinimized()
        else:
            win.show()
        if page is not None:
            win.show_page(page)
        ctx.window = win
        return win

    # Windows o'chirilayotganda/tizimdan chiqilganda: fonga o'tmasdan yopiladi (aks holda o'chirish bekor bo'ladi)
    app.commitDataRequest.connect(lambda _m: ctx.window is not None and setattr(ctx.window, "_force_close", True))
    instance.show_requested.connect(lambda: ctx.window is not None and ctx.window.bring_to_front())
    app.aboutToQuit.connect(instance.close)
    ctx.rebuild_window = lambda: QTimer.singleShot(0, lambda: build(SETTINGS))
    build()

    ctx.ytdlp_pending = ""      # yangi yt-dlp yuklangan, qayta ishga tushirish kutilmoqda
    ctx.ytdlp_offered = False   # "yangilang" taklifi shu sessiyada ko'rsatildimi
    ctx.ytdlp_updating = False

    def restart():
        """Ilovani yangidan ochadi (yangilangan yt-dlp faqat ishga tushishda ulanadi)."""
        prog, args = restart_command(sys.argv, getattr(sys, "frozen", False), sys.executable)
        instance.close()   # yangi jarayon "bitta nusxa" tekshiruvida bizni topmasin
        if ctx.app_update.staged:
            # yangi versiya tayyor: fayllar dastur yopilgach almashtiriladi va o'shanda qayta ochiladi
            ctx.relaunch_args = args
            ctx.manager.shutdown()
            ctx.window._force_close = True
            ctx.window.close()
            app.quit()
            return
        if perform_restart(ctx.manager, _start_detached, prog, args):
            ctx.window._force_close = True
            ctx.window.close()
            app.quit()
        else:
            instance.listen()

    ctx.restart = restart

    def auto_check():
        """Har 24 soatda jim tekshirish (ilova ochiq turganida ham)."""
        s = ctx.settings
        if ctx.app_update.due():
            ctx.app_update.check(silent=True)
        if not s.get("check_ytdlp_on_start") or ctx.ytdlp_pending:
            return
        if time.time() - float(s.get("ytdlp_last_check") or 0) >= CHECK_INTERVAL:
            ctx.window.settings_page.update_ytdlp(silent=True)

    def first_run():
        s = ctx.settings
        if not s.get("first_run_done"):
            s.set("first_run_done", True)
            from ui.widgets import ask
            if ask(ctx.window, t("first_run_title"), t("first_run_q")):
                ctx.window.settings_page.update_ytdlp(silent=False)
        else:
            auto_check()

    if not os.environ.get("MUSICYUKLA_NO_FIRSTRUN"):
        QTimer.singleShot(800, first_run)
        ctx.check_timer = QTimer()
        ctx.check_timer.setInterval(3600 * 1000)  # har soatda: 24 soat o'tganmi?
        ctx.check_timer.timeout.connect(auto_check)
        ctx.check_timer.start()

        def flush_reports():
            from app import report
            if report.pending():
                from ui.async_util import run_async
                run_async(report.flush_outbox)
        QTimer.singleShot(20000, flush_reports)   # internet yo'qligida saqlangan "Muammo haqida xabar"lar
    if getattr(sys, "frozen", False):  # oldingi yangilanishdan qolgan eski fayllar (eski jarayon yopilgach)
        QTimer.singleShot(5000, _cleanup_update)
    rc = app.exec()
    if ctx.app_update.staged:
        finish_update(ctx.app_update.staged, ctx.relaunch_args)  # qaytmaydi
    return rc


def _cleanup_update():
    from app import selfupdate
    try:
        selfupdate.cleanup(selfupdate.install_dir(), sys.executable if selfupdate.is_portable() else None)
    except OSError:
        pass


def finish_update(staged: str, relaunch_args, exit_=os._exit):
    """Tayyor yangilanishni qo'llash (fayllar almashtiriladi) va jarayonni darhol tugatish:
    exe almashgach Python yangi modul import qila olmaydi, shuning uchun hamma narsa oldindan import qilingan."""
    import subprocess  # noqa: F401 - selfupdate.finish ichida kerak, almashtirishdan oldin yuklanadi
    from app import selfupdate
    from app.paths import data_dir
    log = os.path.join(data_dir(), "error.log")
    res = selfupdate.finish(staged, sys.executable, relaunch_args)
    if res not in ("ok", "helper", "installer"):
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"Yangilanish qo'llanmadi: {res}\n")
        except OSError:
            pass
    exit_(0)


CHECK_INTERVAL = 24 * 3600
_OWN_FLAGS = ("--selftest", "--resume", "--minimized")


def should_resume(settings, argv) -> bool:
    """Ochilishda tugallanmaganlar davom etadimi: sozlama yoki qayta ishga tushirish (--resume)."""
    return bool(settings.get("auto_resume")) or "--resume" in argv


def restart_command(argv, frozen: bool, executable: str) -> tuple[str, list[str]]:
    """Qayta ishga tushirish buyrug'i: o'sha dastur, --resume bilan (chala yuklashlar davom etsin)."""
    args = [] if frozen else [os.path.abspath(argv[0])]
    args += [a for a in argv[1:] if a not in _OWN_FLAGS]
    args.append("--resume")
    return executable, args


def perform_restart(manager, start, prog: str, args: list[str]) -> bool:
    """Avval navbat saqlanadi va chala yuklashlar to'xtatiladi (.part qoladi, holat "kutmoqda"),
    keyin yangi jarayon. Yangi jarayon ochilmasa - yuklashlar shu jarayonda davom etadi."""
    manager.shutdown()
    try:
        ok = start(prog, args)
    except Exception:
        ok = False
    if not ok:
        manager.reopen()
    return bool(ok)


def _start_detached(prog: str, args: list[str]) -> bool:
    from PySide6.QtCore import QProcess
    ok = QProcess.startDetached(prog, args)
    return ok[0] if isinstance(ok, tuple) else bool(ok)


def selftest(ytdlp_source: str) -> int:
    """.exe ichidagi hamma narsa joyidaligini tekshiradi (internetsiz). Natija: selftest.txt"""
    import subprocess
    import tempfile
    import traceback
    lines, ok = [], True
    try:
        import yt_dlp
        import ytmusicapi
        from ytmusicapi import YTMusic
        from PySide6 import QtWebEngineCore, QtWebEngineWidgets  # noqa: F401
        from app.paths import find_tool, subprocess_flags
        YTMusic(language="ru")  # tarjima fayllari .exe ichida bormi
        lines.append(f"yt-dlp {yt_dlp.version.__version__} ({ytdlp_source})")
        lines.append(f"ytmusicapi {ytmusicapi.__version__}")
        try:
            import yt_dlp_ejs  # noqa: F401
            lines.append("yt-dlp-ejs: ok")
        except Exception:
            lines.append("yt-dlp-ejs: YO'Q")
        from app import report
        from ui import background, single_instance  # noqa: F401
        # token bo'lmasa ham dastur ishlaydi (xabarlar navbatda turadi) - faqat qayd qilinadi
        lines.append("hisobot tokeni: " + ("bor" if report.token() else "YO'Q (REPORTS_TOKEN secret qo'shilmagan)"))
        from app import changelog
        from app.paths import APP_VERSION
        from ui import about_dialog, sidebar, spinner, whats_new  # noqa: F401
        from app import bookmarks  # noqa: F401
        from ui import browser, pip, start_page  # noqa: F401  (1.8.0: "Brauzer" bo'limi, PiP)
        for lang in ("uz", "ru"):          # "Nima yangi" oynasi uchun CHANGELOG .exe ichida bo'lishi shart
            news = changelog.load(lang)
            has = bool(news) and news[0]["version"] == APP_VERSION
            lines.append(f"changelog {lang}: " + ("ok" if has else "YO'Q"))
            ok = ok and has
        ff, deno = find_tool("ffmpeg"), find_tool("deno")
        lines.append(f"ffmpeg: {ff}")
        lines.append(f"deno: {deno}")
        if not ff:
            ok = False
        else:
            out = os.path.join(tempfile.mkdtemp(), "t.mp3")
            subprocess.run([ff, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1",
                            "-c:a", "libmp3lame", "-b:a", "320k", out], check=True,
                           creationflags=subprocess_flags())
            lines.append(f"mp3 test: {os.path.getsize(out)} bayt")
            web_ok, web_msg = _selftest_web(ff, os.path.dirname(out))
            lines.append(web_msg)
            ok = ok and web_ok
    except Exception:
        ok = False
        lines.append(traceback.format_exc())
    lines.append("NATIJA: OK" if ok else "NATIJA: XATO")
    text = "\n".join(lines)
    print(text)
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "selftest.txt"), "w",
                  encoding="utf-8") as f:
            f.write(text)
    except OSError:
        pass
    return 0 if ok else 1


def _selftest_web(ff: str, workdir: str) -> tuple[bool, str]:
    """Ichki brauzer (Qt WebEngine): QtWebEngineProcess ishga tushadimi, sahifa ochiladimi, video (VP9/Opus -
    YouTube formati) ijro etiladimi. Internetsiz: lokal fayl."""
    import subprocess
    import time
    from app.paths import subprocess_flags
    from PySide6.QtCore import QCoreApplication, Qt, QUrl
    from PySide6.QtWidgets import QApplication

    clip = os.path.join(workdir, "w.webm")
    subprocess.run([ff, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=6",
                    "-f", "lavfi", "-i", "sine=duration=6", "-c:v", "libvpx-vp9", "-b:v", "300k", "-deadline",
                    "realtime", "-c:a", "libopus", "-shortest", clip], check=True, creationflags=subprocess_flags())
    html = os.path.join(workdir, "w.html")
    with open(html, "w", encoding="utf-8") as f:
        f.write('<html><body><video id="v" src="w.webm" autoplay muted></video></body></html>')
    if QCoreApplication.instance() is None:
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QCoreApplication.instance() or QApplication(sys.argv[:1])
    from ui import web
    from PySide6.QtWebEngineCore import QWebEnginePage
    page = QWebEnginePage(web.profile())
    web._settings(page)
    loaded, res = [], []
    page.loadFinished.connect(loaded.append)
    page.setUrl(QUrl.fromLocalFile(html))
    end, nxt = time.time() + 30, 0.0
    while time.time() < end and not (res and isinstance(res[-1], (int, float)) and res[-1] > 1.0):
        app.processEvents()
        time.sleep(0.02)
        if loaded and time.time() >= nxt:
            nxt = time.time() + 0.5
            page.runJavaScript("(function(){var v=document.getElementById('v');return v?v.currentTime:-1})()",
                               0, res.append)
    t = res[-1] if res else None
    ok = bool(loaded and loaded[0]) and isinstance(t, (int, float)) and t > 1.0
    page.setUrl(QUrl("about:blank"))
    page.deleteLater()
    app.processEvents()
    return ok, f"brauzer test: sahifa {'ochildi' if loaded and loaded[0] else 'OCHILMADI'}, video vaqti {t}"


if __name__ == "__main__":
    sys.exit(main())
