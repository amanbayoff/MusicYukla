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
            with open(log, "a", encoding="utf-8") as f:
                f.write("".join(traceback.format_exception(tp, val, tb)) + "\n")
        except OSError:
            pass
        sys.__stderr__ and traceback.print_exception(tp, val, tb)

    sys.excepthook = hook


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
    app = QApplication(sys.argv)
    app.setApplicationName("YuklaPro")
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
            win.setGeometry(old.geometry())
            if old.isMaximized():
                win.showMaximized()
            else:
                win.show()
            old._force_close = True
            old.player.stop()
            old.close()
            old.deleteLater()
        elif "--minimized" in sys.argv:  # Windows bilan birga ishga tushganda
            win.showMinimized()
        else:
            win.show()
        if page is not None:
            win.show_page(page)
        ctx.window = win
        return win

    ctx.rebuild_window = lambda: QTimer.singleShot(0, lambda: build(SETTINGS))
    build()

    ctx.ytdlp_pending = ""      # yangi yt-dlp yuklangan, qayta ishga tushirish kutilmoqda
    ctx.ytdlp_offered = False   # "yangilang" taklifi shu sessiyada ko'rsatildimi
    ctx.ytdlp_updating = False

    def restart():
        """Ilovani yangidan ochadi (yangilangan yt-dlp faqat ishga tushishda ulanadi)."""
        prog, args = restart_command(sys.argv, getattr(sys, "frozen", False), sys.executable)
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
        from PySide6 import QtMultimedia  # noqa: F401
        from app.paths import find_tool, subprocess_flags
        YTMusic(language="ru")  # tarjima fayllari .exe ichida bormi
        lines.append(f"yt-dlp {yt_dlp.version.__version__} ({ytdlp_source})")
        lines.append(f"ytmusicapi {ytmusicapi.__version__}")
        try:
            import yt_dlp_ejs  # noqa: F401
            lines.append("yt-dlp-ejs: ok")
        except Exception:
            lines.append("yt-dlp-ejs: YO'Q")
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
            vid_ok, vid_msg = _selftest_video(ff, os.path.dirname(out))
            lines.append(vid_msg)
            ok = ok and vid_ok
            st_ok, st_msg = _selftest_stream(ff, os.path.dirname(out))
            lines.append(st_msg)
            ok = ok and st_ok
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


def _play_frames(url: str, seconds: float = 15) -> tuple[int, str]:
    import time
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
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


def _selftest_stream(ff: str, workdir: str) -> tuple[bool, str]:
    """Ichki oqim serveri: pleer HLS (kengaytmasiz segmentlar, YouTube kabi) va mp4 ni keshga yuklamasdan,
    sarlavha talab qiladigan lokal "sayt" orqali ocha oladimi."""
    import functools
    import http.server
    import subprocess
    import threading
    from app import stream_proxy
    from app.paths import subprocess_flags

    hls = os.path.join(workdir, "hls")
    os.makedirs(hls, exist_ok=True)
    src = ["-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=4", "-f", "lavfi", "-i", "sine=duration=4",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    subprocess.run([ff, "-loglevel", "error", "-y", *src, "-f", "hls", "-hls_time", "1", "-hls_list_size", "0",
                    "-hls_segment_filename", os.path.join(hls, "s%d"), os.path.join(hls, "p.m3u8")],
                   check=True, creationflags=subprocess_flags())
    subprocess.run([ff, "-loglevel", "error", "-y", *src, "-movflags", "+faststart", os.path.join(workdir, "s.mp4")],
                   check=True, creationflags=subprocess_flags())

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.headers.get("User-Agent") != "YP-selftest":   # pleer o'zi bu sarlavhani yubormaydi
                self.send_error(403)
                return
            super().do_GET()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=workdir))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        res = []
        for name, path in (("hls", "/hls/p.m3u8"), ("mp4", "/s.mp4")):
            n, err = _play_frames(stream_proxy.get().register(base + path, {"User-Agent": "YP-selftest"}))
            res.append((name, n, err))
    finally:
        srv.shutdown()
    ok = all(n >= 10 for _, n, _ in res)
    return ok, "oqim test: " + ", ".join(f"{name} {n} kadr" + (f" ({err})" if err else "") for name, n, err in res)


def _selftest_video(ff: str, workdir: str) -> tuple[bool, str]:
    """QtMultimedia (ichki FFmpeg) H.264 videoni dekodlay oladimi va GPU (d3d11va/dxva2) ishlatiladimi."""
    import subprocess
    import time
    from app.paths import subprocess_flags
    from PySide6.QtCore import QLoggingCategory, QUrl, qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

    clip = os.path.join(workdir, "v.mp4")
    subprocess.run([ff, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", clip], check=True, creationflags=subprocess_flags())
    hw = []

    def handler(_mode, _ctx, msg):
        if "Selected format" in msg or "Using above hw context" in msg:
            hw.append(msg.strip())

    QLoggingCategory.setFilterRules("qt.multimedia.ffmpeg.hwaccel.debug=true")
    qInstallMessageHandler(handler)
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    sink, player = QVideoSink(), QMediaPlayer()
    frames = []
    sink.videoFrameChanged.connect(lambda f: frames.append(1))
    player.setVideoSink(sink)
    player.setSource(QUrl.fromLocalFile(clip))
    player.play()
    end = time.time() + 10
    while time.time() < end and len(frames) < 10 and not player.error().value:
        app.processEvents()
        time.sleep(0.01)
    player.stop()
    qInstallMessageHandler(None)
    gpu = next((m.split("format", 1)[1].strip() for m in hw if "Selected format" in m), "yo'q (CPU)")
    err = player.errorString()
    return len(frames) >= 10, f"video test: {len(frames)} kadr, GPU dekodlash: {gpu}" + (f", xato: {err}" if err else "")


if __name__ == "__main__":
    sys.exit(main())
