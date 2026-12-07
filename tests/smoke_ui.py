"""Interfeysni offscreen rejimda to'liq sinash (soxta YouTube ma'lumotlari bilan) va skrinshotlar.

Ishga tushirish:  python tests/smoke_ui.py <skrinshot_papka>
"""
import os
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="my_smoke_")
os.environ.update(QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"),
                  APPDATA=os.path.join(TMP, "appdata"), LOCALAPPDATA=os.path.join(TMP, "local"),
                  MUSICYUKLA_RUN_KEY=r"Software\YuklaProSmoke\Run")  # haqiqiy autostart'ga tegmaslik
SHOTS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(TMP, "shots")
os.makedirs(SHOTS, exist_ok=True)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import Settings  # noqa: E402
from app.downloader import DownloadManager  # noqa: E402
from app.history import History  # noqa: E402
from app.i18n import set_language  # noqa: E402
from app.ytm import YTM  # noqa: E402
from fake_ytm import FakeYTMusic  # noqa: E402
from ui.images import ImageLoader  # noqa: E402
from ui.theme import ThemeManager, app_font  # noqa: E402

FAILS = []
CHECKS = []


def check(cond, name):
    CHECKS.append(name)
    if not cond:
        FAILS.append(name)
        print("FAIL:", name)
    else:
        print("ok  :", name)


app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setFont(app_font())


def pump(ms=50):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def wait(cond, timeout=10, name="wait"):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    print("TIMEOUT:", name)
    return False


def fake_pix(url):
    pm = QPixmap(240, 180 if "ytimg" in url else 240)
    h = abs(hash(url)) % 360
    pm.fill(QColor.fromHsv(h, 140, 200))
    p = QPainter(pm)
    p.setPen(QColor(255, 255, 255, 200))
    f = p.font()
    f.setPixelSize(60)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "♪")
    p.end()
    return pm


ImageLoader.instance().hook = fake_pix

# soxta yuklovchi: 'ERR' bo'lgan nomlar birinchi urinishda xato beradi
attempts = {}


def fake_processor(track, dest, *, kbps, number, total, width, translit, max_len, force, cancel, progress,
                   workdir=None, normalize=False):
    from app.textutil import make_filename
    for i in range(5):
        if cancel.is_set():
            from app.downloader import Cancelled
            raise Cancelled()
        progress((i + 1) / 5)
        if hasattr(progress, "bytes"):
            progress.bytes((i + 1) * 4000, 20000)
        time.sleep(0.02)
    attempts[track.video_id] = attempts.get(track.video_id, 0) + 1
    if track.video_id in ("a3",) and attempts[track.video_id] == 1:
        raise RuntimeError("ERROR: [youtube] a3: Video unavailable")  # haqiqiy xato (tarmoq emas)
    os.makedirs(dest, exist_ok=True)
    path = os.path.join(dest, make_filename(track.artist_text, track.file_title, number, width=width,
                                            max_len=max_len, translit=translit))
    with open(path, "wb") as f:
        f.write(b"ID3" + b"\0" * 20000)
    return path, True


class Ctx:
    pass


ctx = Ctx()
ctx.settings = Settings()
ctx.settings.set("download_dir", os.path.join(TMP, "Music"))
ctx.settings.set("theme", "dark")
set_language("uz")
ctx.history = History()
ctx.manager = DownloadManager(ctx.settings, ctx.history, processor=fake_processor)
ctx.ytm = YTM(factory=FakeYTMusic)
ctx.theme = ThemeManager(app, ctx.settings)
ctx.ytdlp_source = "bundled"
ctx.rebuild_window = lambda: None

from ui.main_window import ARTIST, DOWNLOADS, HOME, LINKS, SETTINGS, WATCH, YOUTUBE, MainWindow  # noqa: E402
import fake_media  # noqa: E402,F401  (app.media funksiyalarini soxtasiga almashtiradi)

win = MainWindow(ctx)
win.resize(1366, 860)
win.show()


def shot(name):
    pump(150)
    win.grab().save(os.path.join(SHOTS, name + ".png"))


# ---------------- Bosh sahifa
wait(lambda: len(win.home.panel.model.rows) > 0, name="home load")
check(len(win.home.panel.model.rows) > 0, "Bosh sahifa: UZ top yuklandi")
check("playlist" in win.home.src.text(), "UZ: chart yo'q -> playlist fallback ishladi")
shot("01_home_dark")
kz_btn = [b for b in win.home.cgroup.buttons() if b.property("code") == "RU"][0]
kz_btn.click()
wait(lambda: "chart" in win.home.src.text() and win.home.panel.model.rows, name="ru charts")
check("YouTube Music chart" in win.home.src.text(), "RU: get_charts ishladi")
check(win.home.artists.isVisible(), "RU: top artistlar karuseli ko'rinadi")
t10 = [b for b in win.home.tgroup.buttons() if b.property("n") == 10][0]
t10.click()
wait(lambda: 0 < len(win.home.panel.model.rows) <= 10, name="top10")
check(len(win.home.panel.model.rows) == 10, "Top 10 almashtirgich")
shot("02_home_ru_top10")

# ---------------- Qidiruv
win.search.setText("Божалар")
win._do_search()
wait(lambda: win.search_page.panel.model.rows, name="search")
sp = win.search_page
check(len(sp.artists.cards) == 2, "Qidiruv: artistlar topildi (kirill so'rov)")
titles = [t.title for t in sp.panel.model.rows]
check(len(titles) == len(set(t.video_id for t in sp.panel.model.rows)), "Qidiruv: videoId dublikat yo'q")
check(sum(1 for t in sp.panel.model.rows if t.clean.lower().replace("ё", "e") in ("yor-yor",)) == 1,
      "Qidiruv: Yor-yor/Official Video/Ёр-ёр bitta bo'ldi")
shot("03_search")
win.search.setText("zzz")
win._do_search()
wait(lambda: "topilmadi" in sp.status.text(), name="empty search")
check("topilmadi" in sp.status.text(), "Bo'sh qidiruv xabari")

# ---------------- Artist sahifasi
win.open_artist("UCbojalar", "Bojalar")
check(win.stack.currentIndex() == ARTIST, "Artist sahifasi ochildi")
wait(lambda: win.artist.panel.model.all, name="artist")
ap = win.artist.panel
all_titles = [t.title for t in ap.model.all]
print("   artist tracks:", all_titles)
keys = [t.key.split("|", 1)[1] for t in ap.model.all]
check(len(keys) == len(set(keys)), "Artist: kalitlar bo'yicha dublikatsiz")
check(any(t.version == "REMIX" for t in ap.model.all) and any(t.version == "LIVE" for t in ap.model.all),
      "Artist: Remix/Live belgilangan")
check(len(win.artist.albums.cards) == 8, "Artist: albom/singl karuseli (8)")
check("dublikat" in win.artist.sub.text(), "Artist: olib tashlangan dublikatlar soni ko'rsatildi")
n_all = len(ap.model.rows)
ap.btn_all.click()
pump()
check(ap.model.checked_count() == n_all, "Hammasini belgilash")
check(win.artist.actions.count.text().endswith(f"{n_all} ta"), "Belgilangan: N ta hisoblagich")
shot("04_artist_dark")
ap.btn_none.click()
pump()
check(ap.model.checked_count() == 0, "Belgini olib tashlash")
ap.cb_hide.setChecked(True)
pump()
check(all(not t.version for t in ap.model.rows) and len(ap.model.rows) < n_all, "Remix/Live yashirish filtri")
ap.cb_hide.setChecked(False)
win.artist._album_clicked(win.artist.albums.cards[0].data)
pump()
check(all(t.album_id == "MPREalb1" for t in ap.model.rows) and ap.model.rows, "Albom bo'yicha filtr")
win.artist._set_album("")
pump()
ap.model.toggle(0)
ap.model.toggle(1)
pump()
check(ap.model.checked_count() == 2, "Bitta-bitta belgilash")

# ---------------- Yuklash (ZIP)
ap.model.set_all_checked(True)
win.artist.actions.cb_zip.setChecked(True)
win.artist.actions.cb_num.setChecked(True)
win.artist.actions._sel()
b = ctx.manager.batches[-1]
check(b.zip and b.numbering, "Partiya: ZIP + raqam")
pump(100)
shot("05_artist_downloading")
wait(lambda: b.finished, 20, "batch1")
c = b.counts()
check(c["error"] == 1 and c["done"] == len(b.items) - 1, f"Bitta xato qolganlarini to'xtatmadi {c}")
check(b.zip_path.endswith("Bojalar.zip") and os.path.isfile(b.zip_path), "ZIP nomi Artist.zip")
names = zipfile.ZipFile(b.zip_path).namelist()
print("   zip:", names)
check(len(names) == c["done"], "ZIP ichida barcha tayyor fayllar")
check(all(n[:2].isdigit() and n.endswith(".mp3") for n in names), "Tartib raqami 01 - ...")
err_msg = next(it.message for it in b.items if it.status == "error")
from app.i18n import t as _tt  # noqa: E402
check(err_msg == _tt("err_unavailable"), f"Xato xabari tushunarli: {err_msg}")
win.show_page(DOWNLOADS)
shot("06_downloads_with_error")
ctx.manager.retry_failed(b.id)
wait(lambda: b.finished and b.counts()["error"] == 0, 20, "retry")
names2 = zipfile.ZipFile(b.zip_path).namelist()
check(len(names2) == len(names) + 1, "Xatolarni qayta urinish: ZIP ga qo'shildi")
check(not os.path.isdir(b.staging), "Vaqtinchalik papka tozalandi")
shot("07_downloads_done")

# ---------------- Tarix: qayta yuklanmasin
win.show_page(HOME)
win.open_artist("UCbojalar", "Bojalar")
wait(lambda: win.artist.panel.model.all, name="artist2")
check(all(ctx.history.is_downloaded(t) for t in win.artist.panel.model.rows), "Tarix: '✓ yuklangan' belgisi")
win.artist.actions.cb_zip.setChecked(False)
win.artist.actions._all()
b2 = ctx.manager.batches[-1]
check(all(it.status == "skip" for it in b2.items), "Avval yuklanganlar qayta yuklanmaydi")
wait(lambda: b2.finished, 5, "b2")
win.artist.actions.cb_force.setChecked(True)
win.artist.panel.model.set_all_checked(False)
win.artist.panel.model.toggle(0)
win.artist.actions._sel()
b3 = ctx.manager.batches[-1]
wait(lambda: b3.finished, 10, "b3")
check(b3.counts()["done"] == 1, "Majburan qayta yuklash ishladi")
check(os.path.isdir(os.path.join(TMP, "Music", "Bojalar")), "ZIPsiz: Music/Bojalar papkasiga tushdi")

# ---------------- Mavzu
win.theme.toggle()
pump(200)
check(not win.theme.is_dark(), "Kunduzgi rejimga o'tdi")
check(ctx.settings.get("theme") == "light", "Mavzu tanlovi saqlandi")
shot("08_artist_light")
win.show_page(HOME)
shot("09_home_light")
win.show_page(DOWNLOADS)
win.downloads._tab(1)
shot("10_history_light")
_old_dir = ctx.settings.get("download_dir")
_new_dir = os.path.join(TMP, "yangi papka")
check(win.downloads.btn_change_dir.isVisible(), "Yuklashlar: 'Papkani o'zgartirish' tugmasi ko'rinadi")
win.downloads.set_dir(_new_dir)
check(ctx.settings.get("download_dir") == os.path.normpath(_new_dir), "Yuklashlar: papka sozlamaga saqlandi")
check(ctx.manager.out_dir() == os.path.normpath(_new_dir), "Yuklashlar: yangi yuklashlar yangi papkaga")
check(win.downloads.dir_label.text() == os.path.normpath(_new_dir), "Yuklashlar: papka yo'li ko'rsatildi")
check(win.settings_page.ed_dir.text() == os.path.normpath(_new_dir), "Yuklashlar: sozlamalardagi papka ham yangilandi")
win.downloads.set_dir("")  # bekor qilingan tanlov hech narsani o'zgartirmaydi
check(ctx.settings.get("download_dir") == os.path.normpath(_new_dir), "Yuklashlar: bo'sh tanlov e'tiborsiz")
ctx.settings.set("download_dir", _old_dir)
win.show_page(SETTINGS)
shot("11_settings_light")
win.theme.toggle()
pump(100)
win.show_page(SETTINGS)
shot("12_settings_dark")

# ---------------- Xato holati (internet yo'q)
FakeYTMusic.fail = ConnectionError("Max retries exceeded: getaddrinfo failed")
win.search.setText("Ozoda")
win._do_search()
wait(lambda: win.search_page.btn_retry.isVisible(), 5, "net error")
check("Internet" in win.search_page.status.text(), "Internet yo'q xabari: " + win.search_page.status.text())
shot("13_search_offline")
FakeYTMusic.fail = None

# ---------------- YouTube
win.theme.set_mode("dark")
win.show_page(YOUTUBE)
wait(lambda: win.youtube.panel.model.rows, name="yt load")
yp = win.youtube.panel
check(len(yp.model.rows) > 0, "YouTube: chip bo'yicha videolar yuklandi")
check("dublikat" in win.youtube.sub.text(), "YouTube: dublikat yashirildi xabari: " + win.youtube.sub.text())
shot("16_youtube_dark")
win.search.setText("Bojalar")
win._do_search()
wait(lambda: win.youtube.query == "Bojalar" and yp.model.rows and win.youtube.status.isHidden(), name="yt search")
titles = [m.title for m in yp.model.rows]
print("   yt:", titles)
yor = [m for m in yp.model.rows if "yor" in m.title.lower() and "remix" not in m.title.lower()]
check(len(yor) == 1 and yor[0].view_count == 5_000_000 and yor[0].duration_s == 260,
      "YouTube: 'Yor' 4 kanaldan bitta qoldi (eng ko'p ko'rilgan, uzunroq)")
check(any("remix" in x.lower() for x in titles), "YouTube: Remix alohida qoldi")
shot("17_youtube_search")
yp.model.toggle(0)
yp.model.toggle(1)
win.youtube.actions.picker._set(win.youtube.actions.picker.height_, 720)
win.youtube.actions._sel()
bv = ctx.manager.batches[-1]
check(all(it.track.opts.get("height") == 720 and it.track.video_id.endswith("|v720mp4") for it in bv.items),
      "YouTube: tanlangan format (720p MP4) partiyaga o'tdi")
pump(60)
shot("18_youtube_downloading")
wait(lambda: bv.finished, 15, "yt batch")
check(bv.counts()["done"] == 2, "YouTube: 2 video yuklandi")
check(win.is_downloaded(yp.model.rows[0]), "YouTube: kartada ✓ belgisi")
# ko'rish
win.play(yp.model.rows[2], list(yp.model.rows))
check(win.stack.currentIndex() == WATCH, "Video ko'rish sahifasi ochildi")
wait(lambda: "layk" in win.watch.stats.text(), 8, "watch info")
check("layk" in win.watch.stats.text(), "Ko'rish: ma'lumot (ko'rish, sana, layk) yuklandi")
check(win.watch.next_model.rows and all(m.base != win.watch.current.base for m in win.watch.next_model.rows),
      "Ko'rish: 'Keyingi videolar' ro'yxati")
pump(1500)
shot("19_watch_dark")
cur = win.watch.current.base
win.watch.play_next()
check(win.watch.current.base != cur, "Ko'rish: keyingi videoga o'tish")
win.go_back()
check(win.stack.currentIndex() == YOUTUBE, "Orqaga: YouTube sahifasiga qaytdi")

# ---------------- Havoladan yuklash
win.show_page(LINKS)
lp = win.links
lp.input.setPlainText("https://www.youtube.com/playlist?list=PLtest\nhttps://www.pinterest.com/pin/123/\nhttps://bad.example/x")
lp.analyze()
wait(lambda: lp.btn_analyze.isEnabled(), 10, "links")
check(len(lp.panel.model.rows) == 6, f"Havola: playlist(5) + rasm(1) topildi ({len(lp.panel.model.rows)})")
check("Ochilmadi" in lp.status.text(), "Havola: xato havola uchun tushunarli xabar")
check(any(m.kind == "image" for m in lp.panel.model.rows), "Havola: Pinterest rasm deb aniqlandi")
lp.actions.picker._set(lp.actions.picker.mode, "audio")
check(not lp.actions.picker.height_.isVisible() and lp.actions.picker.afmt.isVisible(),
      "Format tanlash: audio rejimida bitreyt/format ko'rinadi")
shot("20_links_dark")
lp.actions.cb_zip.setChecked(True)
lp.actions._sel()
bl = ctx.manager.batches[-1]
check(bl.name == "Test playlist" or bl.name.startswith("Havolalar"), "Havola: partiya nomi " + bl.name)
wait(lambda: bl.finished, 15, "links batch")
check(bl.counts()["done"] == 6 and bl.zip_path.endswith(".zip"), "Havola: hammasi yuklandi va ZIP qilindi")
win.theme.toggle()
pump(100)
shot("21_links_light")
win.show_page(YOUTUBE)
shot("22_youtube_light")
win.open_video(yp.model.rows[0], list(yp.model.rows))
pump(800)
shot("23_watch_light")
win.theme.toggle()
win.show_page(HOME)

# ---------------- Rus tili
set_language("ru")
win2 = MainWindow(ctx)
win2.resize(1366, 860)
win2.show()
win.close()
win = win2
wait(lambda: win.home.panel.model.rows, name="ru home")
check(win.nav_btns[HOME].text().strip() == "Главная", "Rus tili")
shot("14_home_ru")
set_language("uz")

# kichik oyna
win.resize(1000, 640)
win.open_artist("UCbojalar", "Bojalar")
wait(lambda: win.artist.panel.model.all, name="artist small")
shot("15_artist_small_window")

# ---------------- yt-dlp: eskirgan xato -> taklif, yangilangach -> qayta ishga tushirish
win.resize(1366, 860)
win.show_page(HOME)
ctx.ytdlp_pending, ctx.ytdlp_offered = "", False
restarted = []
ctx.restart = lambda: restarted.append(1)
ctx.manager.ytdlp_outdated.emit("YouTube xatosi (403)")
pump(100)
check(win.update_bar.isVisible() and win.update_bar.mode == "offer"
      and win.update_bar.btn_update.isVisible(), "yt-dlp: xatodan keyin yangilash taklifi")
shot("24_update_offer")
ctx.manager.ytdlp_outdated.emit("yana")
check(win.update_bar.text.text().find("403") >= 0, "yt-dlp: taklif sessiyada bir marta")
win.ytdlp_updated("2099.01.01")
pump(100)
check(win.update_bar.mode == "restart" and win.update_bar.btn_restart.isVisible()
      and not win.update_bar.btn_update.isVisible(), "yt-dlp: yangilangach 'Qayta ishga tushirish'")
shot("25_update_restart")
win.settings_page.update_ytdlp(silent=True)  # kutilayotgan yangilanish bor -> qayta yuklamaydi
check(not win.settings_page.btn_restart.isHidden(), "yt-dlp: sozlamalarda ham qayta ishga tushirish tugmasi")
win.update_bar.btn_restart.click()
pump(50)
check(restarted == [1], "yt-dlp: tugma ilovani qayta ishga tushiradi")
# yuklash ketayotganda ham tasdiq oynasisiz (modal oyna bo'lsa test shu yerda osilib qolardi)
_orig_active = ctx.manager.active
ctx.manager.active = lambda: True
win.update_bar.btn_restart.click()
pump(50)
ctx.manager.active = _orig_active
check(restarted == [1, 1], "yt-dlp: yuklashlar ketayotganda ham tasdiqsiz qayta ishga tushadi")
win._force_close = False
# oyna qayta qurilsa (til o'zgarsa) ham panel saqlanadi
win3 = MainWindow(ctx)
win3.resize(1366, 860)
win3.show()
pump(100)
check(win3.update_bar.mode == "restart" and win3.update_bar.isVisible(), "yt-dlp: qayta qurilgan oynada ham ko'rinadi")
win.close()
win = win3
ctx.ytdlp_pending = ""

# ---------------- Yuklashlar: ⏸/▶
from app.downloader import Batch, Item  # noqa: E402
from app.models import ST_DONE as _DONE, ST_PAUSE as _PAUSE, Track as _Track  # noqa: E402

pb = Batch(id="pausedb", name="To'xtatilgan partiya",
           items=[Item(track=_Track(video_id=f"p{i}", title=f"Pauza {i}", artists=["Bojalar"]), status=_PAUSE)
                  for i in range(3)],
           zip=False, numbering=False, force=False, out_dir=os.path.join(TMP, "Music"), kbps=320,
           translit=False, max_len=100, parallel=2, finished=True)
ctx.manager._add_batch(pb)
win.show_page(DOWNLOADS)
win.downloads._tab(0)
pump(150)
card = win.downloads.cards.get("pausedb")
from app.i18n import t as _t  # noqa: E402
check(card is not None and card.state.text() == _t("batch_paused", n=3), "Yuklashlar: to'xtatilgan partiya kartasi")
tb = card.toggles["p0"]
check(tb.isVisible() and tb.property("icon_name") == "play", "Yuklashlar: to'xtatilgan elementda ▶ tugmasi")
check(win.downloads.btn_pause_all.isVisible() and win.downloads.btn_resume_all.isVisible(),
      "Yuklashlar: 'Hammasini to'xtatish' va 'Hammasini davom ettirish'")
shot("26_downloads_paused")
tb.click()
wait(lambda: pb.items[0].status == _DONE, name="resume one")
pump(100)
check(pb.items[0].status == _DONE and pb.items[1].status == _PAUSE, "Yuklashlar: ▶ faqat shu elementni davom ettirdi")
check("p0" not in card.toggles and card.tree.itemWidget(card.items["p0"], 3) is None, "Yuklashlar: tugagan elementda tugma yashirildi")
win.downloads.btn_resume_all.click()
wait(lambda: pb.complete, name="resume all")
check(pb.complete and all(it.status == _DONE for it in pb.items), "Yuklashlar: hammasini davom ettirish")
from app.models import ST_NET as _NET  # noqa: E402
nb = Batch(id="netb", name="Internet", items=[Item(track=_Track(video_id="n0", title="Tarmoq", artists=["Bojalar"]),
                                                   status=_NET)],
           zip=False, numbering=False, force=False, out_dir=os.path.join(TMP, "Music"), kbps=320,
           translit=False, max_len=100, parallel=1)
ctx.manager._add_batch(nb)
pump(100)
ncard = win.downloads.cards["netb"]
check(ncard.items["n0"].text(2) == _t("st_net") and ncard.toggles["n0"].property("icon_name") == "pause",
      "Yuklashlar: 'Internet kutilmoqda' holati va ⏸ tugmasi")
win.theme.toggle()
pump(100)
shot("27_downloads_light")
win.theme.toggle()
nb.items[0].status = _DONE
nb.finished = True

# ---------------- Bildirishnoma: partiya tugaganda (oyna orqada -> Windows, oldinda -> ichki xabar)
from ui.notifier import Notifier  # noqa: E402


class FakeNotifier(Notifier):
    @staticmethod
    def available():
        return True

    def notify(self, title, text):
        self.sent.append((title, text))
        return True


ctx.notifier = FakeNotifier()
ctx.window = win
win._is_foreground = lambda: False
tracks3 = [_Track(video_id=f"nt{i}", title=f"Bildirish {i}", artists=["Bojalar"]) for i in range(3)]
nb1 = ctx.manager.enqueue(tracks3, "Bojalar", False, False, force=True)
wait(lambda: nb1.finished and nb1.complete, 10, "notify batch")
pump(200)
check(ctx.notifier.sent == [("YuklaPro", _t("notify_body", name="Bojalar", done=3))],
      f"Bildirishnoma: oyna orqada -> Windows bildirishnomasi {ctx.notifier.sent}")
win.show_page(HOME)
ctx.notifier.clicked.emit()
pump(100)
check(win.stack.currentWidget() is win.downloads, "Bildirishnoma: bosilganda 'Yuklashlar' ochildi")
win._is_foreground = lambda: True
win.toast_w.hide()
nb2 = ctx.manager.enqueue([_Track(video_id="nt9", title="Oldinda", artists=["Bojalar"])], "Oldinda", False, False,
                          force=True)
wait(lambda: nb2.finished and nb2.complete, 10, "notify batch 2")
pump(200)
check(len(ctx.notifier.sent) == 1 and win.toast_w.isVisible() and "Oldinda" in win.toast_w.text(),
      "Bildirishnoma: oyna oldinda -> faqat ichki xabar")
ctx.settings.set("notify", False)
win._is_foreground = lambda: False
nb3 = ctx.manager.enqueue([_Track(video_id="nt8", title="O'chiq", artists=["Bojalar"])], "Ochiq", False, False,
                          force=True)
wait(lambda: nb3.finished and nb3.complete, 10, "notify batch 3")
pump(200)
check(len(ctx.notifier.sent) == 1, "Bildirishnoma: sozlamada o'chirilsa chiqmaydi")
ctx.settings.set("notify", True)
del win._is_foreground

# ---------------- Sozlamalar: yuklashlar xatti-harakati
cbs = win.settings_page.cbs
check(cbs.get("auto_resume") is not None and cbs["auto_resume"].isChecked(),
      "Sozlama: ochilganda tugallanmaganlarni davom ettirish (standart yoqilgan)")
cbs["auto_resume"].setChecked(False)
check(ctx.settings.get("auto_resume") is False, "Sozlama: davom ettirish o'chirildi va saqlandi")
cbs["auto_resume"].setChecked(True)
check(cbs.get("normalize") is not None and cbs["normalize"].isChecked(), "Sozlama: ovozni tenglash (standart yoqilgan)")
cbs["normalize"].setChecked(False)
b_off = ctx.manager.enqueue([_Track(video_id="norm0", title="N", artists=["A"])], "N", False, False, force=True)
check(b_off is not None and b_off.normalize is False, "Sozlama: tenglash o'chiq -> yangi partiyaga o'tdi")
cbs["normalize"].setChecked(True)
# ---------------- Kukilar: cookies.txt fayli
from PySide6.QtWidgets import QFileDialog  # noqa: E402
from app import downloader as _dl  # noqa: E402

sp = win.settings_page
ck = os.path.join(TMP, "cookies.txt")
with open(ck, "w", encoding="utf-8") as _f:
    _f.write("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t4102444800\tSAPISID\tx\n"
             ".youtube.com\tTRUE\t/\tTRUE\t4102444800\tPREF\ty\n")
_orig_dlg = QFileDialog.getOpenFileName
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))   # foydalanuvchi bekor qildi
sp.cmb_cookies.setCurrentIndex(sp.cmb_cookies.findData("file"))
check(sp.cmb_cookies.itemData(sp.cmb_cookies.currentIndex()) == "" and ctx.settings.get("cookies_browser") == "",
      "Kukilar: fayl tanlanmasa oldingi tanlov qoladi")
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (ck, ""))
sp.cmb_cookies.setCurrentIndex(sp.cmb_cookies.findData("file"))
wait(lambda: "✓" in sp.lbl_cookies.text(), 5, "cookie check")
check(ctx.settings.get("cookies_browser") == "file" and ctx.settings.get("cookies_file") == ck
      and _dl.COOKIES_BROWSER == "file" and _dl.COOKIES_FILE == ck, "Kukilar: cookies.txt tanlandi va saqlandi")
check(sp.lbl_cookies.text() == _t("cookies_ok", n=2), f"Kukilar: tekshiruv natijasi ko'rindi: {sp.lbl_cookies.text()}")
check(not sp.btn_cookie_file.isHidden() and not sp.btn_cookie_check.isHidden(), "Kukilar: 'Faylni tanlash' va 'Tekshirish'")
win.show_page(SETTINGS)
shot("28_settings_cookies")
sp.cmb_cookies.setCurrentIndex(sp.cmb_cookies.findData("brave"))
check(sp.lbl_cookies.text() == _t("cookies_chromium_warn") and sp.btn_cookie_file.isHidden(),
      "Kukilar: Brave tanlanganda shifrlash ogohlantirishi")
sp.cmb_cookies.setCurrentIndex(sp.cmb_cookies.findData(""))
check(_dl.COOKIES_BROWSER == "" and sp.btn_cookie_check.isHidden(), "Kukilar: 'Ishlatilmasin' ga qaytdi")
QFileDialog.getOpenFileName = _orig_dlg

# ---------------- 1.2.0: tezlik chegarasi, fayl bor bo'lsa, hammasi yuklangach
sp.cmb_rate.setCurrentIndex(sp.cmb_rate.findData(2048))
check(ctx.settings.get("rate_limit_kbs") == 2048
      and _dl.RATE_LIMIT == 2048 * 1024 // int(ctx.settings.get("parallel")), "Tezlik: 2 MB/s parallel bo'yicha bo'lindi")
sp.sp_par.setValue(2)
check(_dl.RATE_LIMIT == 2048 * 1024 // 2, "Tezlik: parallel soni o'zgarsa qayta hisoblandi")
sp.cmb_rate.setCurrentIndex(0)
check(_dl.RATE_LIMIT == 0 and "ratelimit" not in _dl.ytdlp_base_opts(), "Tezlik: cheklovsiz")
sp.cmb_exists.setCurrentIndex(sp.cmb_exists.findData("rename"))
check(ctx.settings.get("on_exists") == "rename" and _dl.ON_EXISTS == "rename", "Fayl bor bo'lsa: 'Yangi nom' saqlandi")
sp.cmb_exists.setCurrentIndex(sp.cmb_exists.findData("auto"))
check(_dl.ON_EXISTS == "auto", "Fayl bor bo'lsa: standartga qaytdi")
win.show_page(SETTINGS)
shot("29_settings_new")

_power_calls = []
win.power_runner = lambda a: _power_calls.append(a) or True
win.power_delay = 2
ctx.manager.cancel(None)  # oldingi sinovlardan qolgan to'xtatilganlar navbatni "band" qilmasin
wait(lambda: not ctx.manager.active(), 10, "cancel all")
pump(300)
sp.cmb_after.setCurrentIndex(sp.cmb_after.findData("sleep"))
check(ctx.settings.get("after_all") == "sleep", "Hammasi yuklangach: 'Uxlatish' tanlandi")
ctx.manager.enqueue([_Track(video_id="pw1", title="Oxirgi", artists=["A"])], "Oxirgi", False, False, force=True)
wait(lambda: getattr(win, "_power_box", None) is not None, 15, "power box")
check(win._power_box is not None and win._power_box.isVisible(), "Hammasi yuklangach: ogohlantirish oynasi chiqdi")
check(ctx.settings.get("after_all") == "none" and sp.cmb_after.itemData(sp.cmb_after.currentIndex()) == "none",
      "Hammasi yuklangach: tanlov bir martalik ('Hech narsa'ga qaytdi)")
shot("30_power_countdown")
wait(lambda: _power_calls, 6, "power fire")
check(_power_calls == ["sleep"], "Hammasi yuklangach: vaqt tugagach uxlatish chaqirildi")
# bekor qilish
_power_calls.clear()
ctx.settings.set("after_all", "shutdown")
win._maybe_power_action()
_cancel_btn = [b for b in win._power_box.buttons() if b is not win._power_now][0]
_cancel_btn.click()
pump(3000)
check(not _power_calls and win._power_box is None, "Hammasi yuklangach: 'Bekor qilish' o'chirishni to'xtatdi")
# to'xtatilgan element bo'lsa ishlamaydi
_pb = ctx.manager.enqueue([_Track(video_id="pw2", title="P", artists=["A"])], "P", False, False, force=True)
ctx.manager.pause_all()
pump(500)
ctx.settings.set("after_all", "shutdown")
win._maybe_power_action()
check(getattr(win, "_power_box", None) is None and any(it.status == "pause" for it in _pb.items),
      "Hammasi yuklangach: ⏸ bor bo'lsa o'chirmaydi")
ctx.settings.set("after_all", "none")
ctx.manager.cancel(None)
win.power_runner = None

if os.name == "nt":
    from app import autostart  # noqa: E402
    check("autostart" in cbs and not cbs["autostart"].isChecked(), "Sozlama: Windows bilan ishga tushish (standart o'chiq)")
    cbs["autostart"].setChecked(True)
    check(ctx.settings.get("autostart") is True and (autostart.current() or "").endswith("--minimized"),
          "Sozlama: autostart yoqildi (Run yozuvi --minimized bilan)")
    cbs["autostart"].setChecked(False)
    check(not autostart.is_enabled() and ctx.settings.get("autostart") is False, "Sozlama: autostart o'chirildi")
    import winreg  # noqa: E402
    for _k in (r"Software\YuklaProSmoke\Run", r"Software\YuklaProSmoke"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _k)
        except OSError:
            pass

# ---------------- Kukilar faqat kerak bo'lganda (16-band): "akkaunt kerak" xatosidan keyin taklif


ctx.settings.set("cookies_browser", "")
ctx.login_offered = False
win.update_bar.hide()
check(not win.update_bar.isVisible(), "Kukilar: oddiy holatda hech narsa so'ralmaydi")
ctx.manager.login_needed.emit("Yopiq qo'shiq")
pump(50)
check(win.update_bar.isVisible() and win.update_bar.mode == "login" and win.update_bar.btn_cookies.isVisible()
      and "Yopiq qo'shiq" in win.update_bar.text.text(), "Kukilar: yopiq video -> 'Kukilarni ulash' taklifi")
shot("42_login_offer")
win.update_bar.btn_cookies.click()
pump(100)
check(win.stack.currentWidget() is win.settings_page and not win.update_bar.isVisible(),
      "Kukilar: tugma sozlamalarga olib boradi")
win.settings_page.cmb_cookies.hidePopup()
ctx.manager.login_needed.emit("yana")
pump(50)
check(not win.update_bar.isVisible(), "Kukilar: taklif sessiyada bir marta")
ctx.login_offered = False
ctx.settings.set("cookies_browser", "firefox")
ctx.manager.login_needed.emit("yana")
pump(50)
check(not win.update_bar.isVisible(), "Kukilar: allaqachon ulangan bo'lsa taklif yo'q")
ctx.settings.set("cookies_browser", "")


# ---------------- Dastur yangilanishi (15-band): tekshirish -> panel -> yuklash -> qayta ishga tushirish
from ui.app_update import AVAILABLE, READY, AppUpdate  # noqa: E402
from app.i18n import t  # noqa: E402

check(win.settings_page.lbl_app.text() == t("app_dev") and not win.settings_page.btn_app.isEnabled(),
      "Yangilanish: .py da ishga tushganda o'chiq")
_upd_info = {"version": "99.0.0", "files": {}, "patches": {},
             "setup": {"name": "YuklaPro-Setup-99.0.0.exe", "size": 5_200_000, "sha256": "0" * 64}}
_staged = []


def _fake_stage(plan, root, progress=None):
    progress(50)
    _staged.append(plan.mode)
    return TMP


ctx.app_update = AppUpdate(ctx.settings, supported=True, fetch=lambda: _upd_info, stage=_fake_stage,
                           plan_args=lambda: (None, False))
win._force_close = True
win.close()
win = MainWindow(ctx)
ctx.window = win
win.resize(1366, 860)
win.show()
pump(100)
_sp = win.settings_page
check(_sp.btn_app.isEnabled() and _sp.btn_app.text() == t("app_check"), "Yangilanish: 'Tekshirish' tugmasi")
_sp.btn_app.click()
wait(lambda: ctx.app_update.state == AVAILABLE, name="app update check")
pump(50)
check(win.update_bar.isVisible() and win.update_bar.mode == "app" and win.update_bar.btn_update.isVisible()
      and "99.0.0" in win.update_bar.text.text() and "5.2" in win.update_bar.text.text(),
      "Yangilanish: panelda yangi versiya va hajmi")
check(_sp.btn_app.text() == t("upd_btn"), "Yangilanish: sozlamalarda 'Yangilash'")
shot("40_app_update_offer")
win.update_bar.btn_update.click()
wait(lambda: ctx.app_update.state == READY, name="app update stage")
pump(50)
check(_staged == ["full"] and win.update_bar.btn_restart.isVisible() and not win.update_bar.btn_update.isVisible(),
      "Yangilanish: yuklangach 'Qayta ishga tushirish'")
check(_sp.btn_app.text() == t("restart_btn"), "Yangilanish: sozlamalarda ham 'Qayta ishga tushirish'")
shot("41_app_update_ready")
restarted.clear()
_sp.btn_app.click()
pump(50)
check(restarted == [1], "Yangilanish: tugma qayta ishga tushiradi")

# ---------------- "YouTube'ga kirish" (17-band): o'z brauzeri, kukilar avtomatik ulanadi
import threading as _th  # noqa: E402
from app import browser_login as _bl  # noqa: E402
from ui.yt_login import YtLogin  # noqa: E402

_login_go = _th.Event()
_login_calls = []


def _fake_login(browser, progress=None, cancel=None):
    _login_calls.append(browser["id"])
    progress("wait")
    while not _login_go.wait(0.02):
        if cancel.is_set():
            raise _bl.LoginError("cancelled")
    path = _bl.cookies_path()
    _bl.write_netscape([{"name": "LOGIN_INFO", "value": "x", "domain": ".youtube.com", "path": "/",
                         "expires": 2000000000, "secure": True, "httpOnly": True}], path)
    return {"browser": browser["id"], "name": browser["name"], "count": 1, "path": path}


ctx.settings.set("cookies_browser", "")
ctx.settings.set("cookies_file", "")
ctx.yt_login = YtLogin(ctx.settings, browsers=[
    {"id": "edge", "name": "Microsoft Edge", "kind": "chromium", "exe": "msedge.exe"},
    {"id": "firefox", "name": "Firefox", "kind": "firefox", "exe": "firefox.exe"}], login=_fake_login)
ctx.login_offered = False
win._force_close = True
win.close()
win = MainWindow(ctx)
ctx.window = win
win.resize(1366, 860)
win.show()
pump(100)
_sp = win.settings_page
check(_sp.cmb_browser.count() == 2 and _sp.cmb_browser.currentData() == "edge" and _sp.btn_yt.text() == t("login_btn")
      and _sp.btn_yt_logout.isHidden() and _sp.lbl_yt.text() == t("yt_not_connected"),
      "YouTube hisobi: brauzerlar ro'yxati, 'YouTube'ga kirish' tugmasi")
ctx.manager.login_needed.emit("Yopiq video")
pump(50)
check(win.update_bar.mode == "login" and win.update_bar.btn_cookies.text() == t("login_btn"),
      "YouTube hisobi: yopiq video -> 'YouTube'ga kirish' taklifi")
win.update_bar.btn_cookies.click()
wait(lambda: ctx.yt_login.phase == "wait", name="login wait")
pump(50)
check(win.stack.currentWidget() is _sp and _login_calls == ["edge"] and _sp.btn_yt.text() == t("yt_cancel")
      and "Microsoft Edge" in _sp.lbl_yt.text(), "YouTube hisobi: taklif tugmasi brauzerni ochadi, kirish kutiladi")
shot("43_yt_login_wait")
_sp.btn_yt.click()  # bekor qilish
wait(lambda: ctx.yt_login.state == "idle", name="login cancel")
check(ctx.settings.get("cookies_browser") == "", "YouTube hisobi: bekor qilinsa hech narsa o'zgarmaydi")
_sp.cmb_browser.setCurrentIndex(1)
_sp.btn_yt.click()
wait(lambda: ctx.yt_login.phase == "wait", name="login wait 2")
_login_go.set()
wait(lambda: ctx.yt_login.state == "idle" and ctx.yt_login.info() is not None, name="login done")
pump(50)
from app import downloader as _dl  # noqa: E402
check(ctx.settings.get("cookies_browser") == "file" and ctx.settings.get("cookies_file") == _bl.cookies_path()
      and _dl.COOKIES_FILE == _bl.cookies_path() and _sp.cmb_cookies.currentData() == "file",
      "YouTube hisobi: kirgach kukilar avtomatik ulandi")
check(_sp.lbl_yt.text().startswith("✓") and "Firefox" in _sp.lbl_yt.text() and not _sp.btn_yt_logout.isHidden(),
      "YouTube hisobi: 'Ulangan' holati va 'Chiqish' tugmasi")
shot("44_yt_login_ok")
ctx.login_offered = False
ctx.manager.login_needed.emit("Boshqa yopiq video")
pump(50)
check(win.update_bar.isVisible() and win.update_bar.mode == "login", "YouTube hisobi: kukilar eskirsa qayta taklif")
win.update_bar.hide()
_sp.btn_yt_logout.click()
pump(50)
check(ctx.settings.get("cookies_browser") == "" and not os.path.exists(_bl.cookies_path())
      and _sp.lbl_yt.text() == t("yt_not_connected") and _sp.cmb_cookies.currentData() == "",
      "YouTube hisobi: 'Chiqish' kukilarni o'chiradi")

# ---------------- Yuklashlar: hajm, tezlik, qolgan vaqt va saralash
from types import SimpleNamespace as _NS  # noqa: E402
from app.downloader import Item as _Item  # noqa: E402
from app.models import ST_DONE as _SD, ST_RUN as _SR, ST_WAIT as _SW  # noqa: E402
from app.rate import fmt_eta as _feta, fmt_size as _fsz  # noqa: E402
from app.models import Track as _Tr  # noqa: E402
import ui.downloads_page as _dpm  # noqa: E402
win.show_page(DOWNLOADS)
_dp = win.downloads
_done = [it for bb in ctx.manager.batches for it in bb.items if it.status == _SD and not bb.zip and it.path]
check(bool(_done) and all(it.size > 0 for it in _done), "Yuklashlar: tayyor fayl hajmi saqlanadi")
_bc = _dp.cards[_done[0].__dict__ and next(bb.id for bb in ctx.manager.batches if _done[0] in bb.items)]
_row = _bc.items[_done[0].track.video_id].text(2)
check(_fsz(_done[0].size) in _row, f"Yuklashlar: tayyor qatorda hajm ko'rinadi ({_row})")
_r1 = _Item(track=_Tr("r1", "Bir", ["A"]), status=_SR)
_r1.meter.update(0, 10 * 1024 * 1024, now=0.0)
_r1.meter.update(2 * 1024 * 1024, 10 * 1024 * 1024, now=1.0)
_det = _dpm.item_detail(_r1)
check(_det == f"2.0 MB / 10.0 MB · 2.0 MB/s · {_feta(4)}", f"Yuklashlar: qatorda hajm/tezlik/qolgan vaqt ({_det})")
_d1 = _Item(track=_Tr("r2", "Ikki", ["A"]), status=_SD, size=6 * 1024 * 1024)
_w1 = _Item(track=_Tr("r3", "Uch", ["A"]), status=_SW)
_br = _dpm.batch_rate(_NS(items=[_r1, _d1, _w1]))
check(_br["estimated"] and _br["total"] == 24 * 1024 * 1024 and _br["done"] == 8 * 1024 * 1024
      and abs(_br["eta"] - 8.0) < 0.01, f"Yuklashlar: partiya bo'yicha umumiy hajm va qolgan vaqt {_br}")
import dataclasses as _dc  # noqa: E402
_fbc = _dpm.BatchCard(_dc.replace(ctx.manager.batches[0], items=[_r1, _d1, _w1], finished=False), ctx.manager)
check("MB/s" in _fbc.stats.text() and "qoldi" in _fbc.stats.text(), f"Yuklashlar: kartada tezlik ({_fbc.stats.text()})")
_fbc.deleteLater()


def _set_sort(k):
    _dp.sort.setCurrentIndex(_dpm.SORTS.index(k))
    pump(20)


_bs = {bb.id: bb for bb in ctx.manager.batches if bb.id in _dp.cards}
_set_sort("old")
check(_dp.card_order() == [x.id for x in sorted(_bs.values(), key=lambda x: x.created)], "Saralash: avval eskilari")
check(ctx.settings.get("dl_sort") == "old", "Saralash: tanlov saqlanadi")
_set_sort("name")
check(_dp.card_order() == [x.id for x in sorted(_bs.values(), key=lambda x: x.name.casefold())], "Saralash: nomi bo'yicha")
_set_sort("big")
_tot = [_dpm.batch_rate(_bs[i])["total"] for i in _dp.card_order()]
_kn = [x for x in _tot if x]
check(_kn == sorted(_kn, reverse=True) and _tot[:len(_kn)] == _kn, f"Saralash: hajmi katta avval {_tot}")
_set_sort("new")
check(_dp.card_order() == [x.id for x in sorted(_bs.values(), key=lambda x: -x.created)], "Saralash: avval yangilari")
_dp._tab(1)
_set_sort("name")
_hn = [_dp.hist.topLevelItem(i).text(1).casefold() for i in range(_dp.hist.topLevelItemCount())]
check(len(_hn) > 1 and _hn == sorted(_hn, key=lambda x: x.strip(" -")), "Saralash: tarix nomi bo'yicha")
check(any(_dp.hist.topLevelItem(i).text(2).endswith("KB") for i in range(_dp.hist.topLevelItemCount())),
      "Tarix: hajm ustuni")
shot("46_history_sorted")
_set_sort("new")
_dp._tab(0)
shot("47_downloads_sizes")
check(all(not _c.toggles for _c in _dp.cards.values() if _c.batch.finished and _c.batch.complete),
      "Yuklashlar: tugagan partiyalarda ⏸ tugmalari yo'q")

# ---------------- Pleer: oqim ochilmasa zaxira yuklanayotganda xato chiqmasin (InvalidMedia + errorOccurred)
import ui.player as _plm  # noqa: E402
import ui.youtube_page as _ypm  # noqa: E402
from PySide6.QtMultimedia import QMediaPlayer as _QMP  # noqa: E402
from app.models import Track as _Tr  # noqa: E402
_jobs = []
_ra = (_plm.run_async, _ypm.run_async)
_plm.run_async = _ypm.run_async = lambda fn, *a, on_done=None, on_error=None, **k: _jobs.append((on_done, on_error))
_mp = win.player
from app import stream_proxy as _spx  # noqa: E402
ctx.settings.set("stream_fallback", "ask")
_mp.play_track(_Tr("abcdefghijk", "Sinov qo'shiq", ["Artist"]))
_jobs[-1][0]({"url": "https://rr1.googlevideo.com/videoplayback?id=1", "headers": {"User-Agent": "UA"}})
check(_mp.player.source().toString().startswith(f"http://127.0.0.1:{_spx.get().port}/s/"),
      "Mini-pleer: musiqa keshga yuklanmasdan ichki oqim serveri orqali ochiladi")
_mp._on_status(_QMP.MediaStatus.InvalidMedia)          # oqim ochilmadi -> keshga yuklash so'raladi
_mp._on_error(_QMP.Error.ResourceError, "media")       # o'sha xatoning ikkinchi signali
check(_mp.ask_box is not None and _mp.ask_box.isVisible() and len(_jobs) == 1
      and _mp.sub.text() == t("player_err", e="media"),
      "Mini-pleer: oqim ochilmasa keshga yuklash so'raladi (o'zi yuklamaydi)")
pump(30)
shot("47_cache_ask")
_mp.ask_box.yes_button.click()
check(_mp.sub.text() == t("cache_loading") and len(_jobs) == 2 and not _mp.ask_box.isVisible(),
      "Mini-pleer: 'Keshga yuklash' bosilsa zaxira boshlanadi")
_jobs[-1][1](RuntimeError("tarmoq yo'q"))
check(_mp.sub.text() != t("cache_loading") and not _mp._fallback_busy, "Mini-pleer: zaxira ham o'xshamasa xato ko'rsatiladi")
_jobs.clear()
_mp.play_track(_Tr("abcdefghijk", "Sinov qo'shiq", ["Artist"]))
_mp._on_status(_QMP.MediaStatus.InvalidMedia)
_mp.ask_box.checkBox().setChecked(True)
_mp.ask_box.reject()
check(ctx.settings.get("stream_fallback") == "never" and len(_jobs) == 1 and not _mp._fallback_busy,
      "Mini-pleer: rad etib 'Eslab qolish' -> sozlama 'never'")
_jobs.clear()
_mp.play_track(_Tr("abcdefghijk", "Sinov qo'shiq", ["Artist"]))
_mp._on_status(_QMP.MediaStatus.InvalidMedia)
check(_mp.ask_box is None and len(_jobs) == 1 and _mp.sub.text() == t("player_err", e="media"),
      "Mini-pleer: 'never' - faqat xato, so'ralmaydi")
ctx.settings.set("stream_fallback", "always")
_jobs.clear()
_mp.play_track(_Tr("abcdefghijk", "Sinov qo'shiq", ["Artist"]))
_mp._on_status(_QMP.MediaStatus.InvalidMedia)
check(_mp.ask_box is None and len(_jobs) == 2 and _mp.sub.text() == t("cache_loading"),
      "Mini-pleer: 'always' - so'ramasdan keshga yuklanadi")
ctx.settings.set("stream_fallback", "ask")
_mp.stop()
_jobs.clear()
_vp = win.watch.video
_vp.load("https://www.youtube.com/watch?v=abcdefghijk")
_jobs[-1][0]({"url": "https://manifest.googlevideo.com/api/manifest/hls_playlist/x", "protocol": "m3u8_native",
              "headers": {"User-Agent": "UA"}, "title": "Sinov video"})
check(_vp.player.source().toString().startswith(f"http://127.0.0.1:{_spx.get().port}/s/")
      and _vp.player.source().toString().endswith("index.m3u8"),
      "Video pleer: video keshga yuklanmasdan ichki oqim serveri orqali (HLS) ochiladi")
_vp._on_status(_QMP.MediaStatus.InvalidMedia)
_vp._on_error(_QMP.Error.ResourceError, "media")
check(_vp.ask_box is not None and _vp.ask_box.isVisible() and len(_jobs) == 1
      and "Sinov video" in _vp.ask_box.text() and _vp.msg.text() == t("video_err", e="media"),
      "Video pleer: oqim ochilmasa keshga yuklash so'raladi, xato bir marta")
_vp.ask_box.yes_button.click()
check(_vp.msg.text() == t("cache_loading") and len(_jobs) == 2 and _vp.stack.currentWidget() is _vp.msg,
      "Video pleer: 'Keshga yuklash' bosilsa zaxira boshlanadi")
_vp.load("https://www.youtube.com/watch?v=abcdefghijk")
_jobs[-1][0]({"url": "http://127.0.0.1:9/x.mp4"})
_vp._on_status(_QMP.MediaStatus.InvalidMedia)
_bx = _vp.ask_box
win._set_page(WATCH)
win.go_back()
check(_bx is not None and not _bx.isVisible() and not _vp._fallback_busy,
      "Video pleer: sahifadan chiqilsa savol oynasi yopiladi")
_vp.stop()
win.show_page(SETTINGS)
pump(50)
check(win.settings_page.cmb_sfb.itemData(win.settings_page.cmb_sfb.currentIndex()) == "ask",
      "Sozlama: 'Oqim ochilmasa' standart - so'rash")
win.settings_page.cmb_sfb.setCurrentIndex(win.settings_page.cmb_sfb.findData("never"))
check(ctx.settings.get("stream_fallback") == "never", "Sozlama: 'Oqim ochilmasa' saqlanadi")
ctx.settings.set("stream_fallback", "ask")
# video yuklanayotganda orqaga qaytildi: yuklash tugagach fonda o'ynamasligi kerak (asosiy va zaxira yo'l)
_plays = []
_orig_play = _vp.player.play
_vp.player.play = lambda: _plays.append(1)
for _path in ("stream", "fallback"):
    _jobs.clear()
    _plays.clear()
    win._set_page(WATCH)
    _vp.load("https://www.youtube.com/watch?v=abcdefghijk")
    win.go_back()
    if _path == "stream":
        _jobs[-1][0]({"url": "http://127.0.0.1:9/x.mp4"})
    else:
        ctx.settings.set("stream_fallback", "always")
        _jobs[-1][0]({"url": ""})               # oqim yo'q -> zaxira (keshga yuklash, so'ramasdan)
        _jobs[-1][0]("/yoq/video.mp4")
        ctx.settings.set("stream_fallback", "ask")
    check(not _plays, f"Video pleer: sahifadan chiqilgach yuklangan video fonda o'ynamaydi ({_path})")
_vp.toggle()
check(_plays == [1], "Video pleer: qaytib ▶ bosilsa o'ynaydi")
_plays.clear()
_vp.load("https://www.youtube.com/watch?v=abcdefghijk")
_jobs[-1][0]({"url": "http://127.0.0.1:9/x.mp4"})
check(_plays == [1], "Video pleer: sahifada turganda video o'zi boshlanadi")
_vp.player.play = _orig_play
_vp.stop()
# oyna qayta qurilib, eski pleer o'chirilgandan keyin kechikkan javob kelsa - xato bo'lmasin (1.4.0 error.log)
_jobs.clear()
ctx.settings.set("stream_fallback", "always")
_mp2 = _plm.MiniPlayer(ctx.settings)
_mp2.play_track(_Tr("zzzzzzzzzzz", "O'chadigan", ["A"]))
_mp2._on_status(_QMP.MediaStatus.InvalidMedia)
ctx.settings.set("stream_fallback", "ask")
import shiboken6 as _sb  # noqa: E402
_sb.delete(_mp2)
try:
    _jobs[-1][0]("/yoq/fayl.m4a")
    _jobs[-2][1](RuntimeError("x"))
    _ok_del = True
except RuntimeError as _e:
    _ok_del = False
    print("   ", _e)
check(_ok_del, "Mini-pleer: o'chirilgan pleerga kechikkan javob xato bermaydi")
_plm.run_async, _ypm.run_async = _ra

# ---------------- Sozlamalar -> Tozalash
from app.paths import cache_dir as _cd, partial_dir as _pd  # noqa: E402
_orph = os.path.join(_pd(), "smoke_orphan")
os.makedirs(_orph, exist_ok=True)
with open(os.path.join(_orph, "a.part"), "wb") as _f:
    _f.write(b"x" * 300_000)
_cl = win.settings_page
win.show_page(SETTINGS)
_cl.spots = {}
_cl.scan_clean()
wait(lambda: _cl.spots, 10, "clean scan")
check(set(_cl.spots) == {"cache", "partial", "update", "temp"} and _cl.spots["partial"].size >= 300_000
      and _cl.clean_rows["partial"]["btn"].isEnabled() and "partial" in _cl.clean_rows["partial"]["path"].text()
      and _cl.clean_rows["partial"]["size"].text() != _t("clean_scanning"),
      "Tozalash: papka, hajm va o'chirish tugmasi ko'rsatildi")
_cl.scroll.ensureWidgetVisible(_cl.btn_clean_all, 50, 50)
pump(100)
shot("46_settings_clean")
_cl.spots = {}
_cl.clean_rows["partial"]["btn"].click()
wait(lambda: _cl.spots, 10, "clean run")
check(not os.path.exists(_orph) and _cl.spots["partial"].size == 0
      and any(n.startswith("qss_") for n in os.listdir(_cd())), "Tozalash: chala fayl o'chdi, mavzu fayllari qoldi")
check(_t("clean_done", size="X").replace("X", "").strip() in _cl.lbl_clean.text(),
      "Tozalash: bo'shatilgan hajm yozildi")

# ---------------- O'z ramkamiz (Windows tizim sarlavhasi yo'q)
check(bool(win.windowFlags() & Qt.WindowType.FramelessWindowHint), "Ramka: tizim sarlavhasi o'chirilgan")
win.showNormal()
pump(50)
check(win.win_btns.isVisible() and win.win_btns.btn_max.property("win_icon") == "win_max"
      and all(g.isVisible() for g in win.grips.grips.values()) and win.contentsMargins().left() == 1,
      "Ramka: tugmalar, chet tutqichlari va 1 px chegara")
win.win_btns.btn_max.click()
pump(100)
check(win.isMaximized() and win.win_btns.btn_max.property("win_icon") == "win_restore"
      and not any(g.isVisible() for g in win.grips.grips.values()) and win.contentsMargins().left() == 0,
      "Ramka: yoyish tugmasi -> 'tiklash' belgisi, tutqichlar yashiringan")
shot("45_frame_max")
win.win_btns.btn_max.click()
pump(100)
check(not win.isMaximized(), "Ramka: qayta bosish oynani tiklaydi")

print(f"\n{len(CHECKS) - len(FAILS)}/{len(CHECKS)} tekshiruv o'tdi. Skrinshotlar: {SHOTS}")
win._force_close = True
win.close()
sys.exit(1 if FAILS else 0)
