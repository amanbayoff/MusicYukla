# MusicYukla

Artistning barcha qo'shiqlarini YouTube Music'dan topib, tanlab yoki hammasini bitta tugma bilan
MP3 (320 kbps, ID3v2.3 teg + muqova) qilib yuklaydigan Windows ilovasi. Xohlasangiz hammasi bitta
`Artist.zip` ga yig'iladi. Mashina magnitolalari uchun moslangan.

## .exe yig'ish (Windows 10/11)

1. [Python 3.11+](https://www.python.org/downloads/) o'rnating ("Add python.exe to PATH" ni belgilang).
2. Shu papkada `build.bat` ni ikki marta bosing. U kutubxonalarni o'rnatadi, ffmpeg (`tools\fetch_ffmpeg.ps1`:
   BtbN "gpl-shared" yig'masi — `ffmpeg.exe` va `ffprobe.exe` bitta DLL to'plamini ishlatadi; bo'lmasa gyan.dev statik
   yig'masi) va `deno.exe` ni `bin\` ga yuklab oladi va ilovani yig'adi (taxminan 5–10 daqiqa). Natija:
   - `dist\MusicYukla-Setup-1.1.1.exe` — o'rnatuvchi (tavsiya etiladi). Ichida "bitta papka" (onedir) yig'masi bor:
     tez ochiladi (~0.5 s), chunki har ochilishda hech narsa vaqtinchalik papkaga ochilmaydi.
   - `dist\MusicYukla-Portable.exe` — ko'chma bitta fayl, o'rnatish shart emas. Har ochilishda ~400 MB ni `%TEMP%`
     ga ochadi, shuning uchun sekinroq ochiladi (~2.5 s).
   - `dist\MusicYukla\` — o'rnatuvchi ichiga kiradigan papka.
3. O'rnatuvchi [Inno Setup 6](https://jrsoftware.org/isdl.php) bilan yig'iladi (Inno Setup bo'lmasa, `build.bat`
   `winget` bilan o'rnatishga urinadi; skript: `installer.iss`).

Tekshirish: `MusicYukla.exe --selftest` (yoki `MusicYukla-Portable.exe --selftest`; ffmpeg/MP3 va video dekodlash,
GPU ishlatilsa "GPU dekodlash: d3d11va" deb yoziladi) (yonida `selftest.txt` paydo bo'ladi, oxirida `NATIJA: OK`).

## Toza kompyuterda qayta tiklash (installersiz)

1. [Git](https://git-scm.com/download/win) va [Python 3.11+](https://www.python.org/downloads/) ni o'rnating
   ("Add python.exe to PATH" ni belgilang).
2. Repo'ni yuklang (yopiq repo — GitHub hisobingizga kirgan bo'lishingiz kerak):
   `git clone https://github.com/amanbayoff/MusicYukla.git` va `cd MusicYukla`.
3. `build.bat` ni ishga tushiring. U hamma narsani o'zi yuklab oladi (kutubxonalar, ffmpeg, deno, Inno Setup) va
   `dist\MusicYukla-Setup-1.1.1.exe`, `dist\MusicYukla-Portable.exe` ni yig'adi (5–10 daqiqa, internet kerak).
4. Tayyor: installerni o'rnating yoki portable .exe ni oching. Tekshirish: `MusicYukla.exe --selftest`.
## Yangi versiyani GitHub Releases ga chiqarish

1. `app\paths.py` (APP_VERSION) va `installer.iss` (AppVersion) da versiyani oshiring, masalan `1.1.2`.
2. O'zgarishlarni commit va push qiling: `git add -A`, `git commit -m "..."`, `git push`.
3. `powershell -ExecutionPolicy Bypass -File tools
elease.ps1` — skript yig'adi, selftest qiladi va
   `v1.1.2` relizini yaratadi (Setup + Portable + SHA256SUMS.txt). O'z izohingiz bilan: `-Notes izoh.md`.

Relizlar: https://github.com/amanbayoff/MusicYukla/releases (yopiq repo — faqat ruxsati borlar ko'radi).

## Yangi versiyani GitHub Releases ga chiqarish

1. `app\paths.py` (APP_VERSION) va `installer.iss` (AppVersion) da versiyani oshiring, masalan `1.1.2`.
2. O'zgarishlarni commit va push qiling: `git add -A`, `git commit -m "..."`, `git push`.
3. `powershell -ExecutionPolicy Bypass -File tools\release.ps1` — skript yig'adi, selftest qiladi va
   `v1.1.2` relizini yaratadi (Setup + Portable + SHA256SUMS.txt). O'z izohingiz bilan: `-Notes izoh.md`.

Relizlar: https://github.com/amanbayoff/MusicYukla/releases (yopiq repo — faqat ruxsati borlar ko'radi).
Yangi reliz GitHub'ning o'zida: Actions -> "Release" -> "Run workflow" (versiya `app\paths.py` dan olinadi).

## Foydalanish

- **Bosh sahifa** — O'zbekiston / Qozog'iston / Rossiya top qo'shiqlari (Top 10 / Top 50). Davlat uchun
  YouTube Music chart bo'lmasa, avtomatik ravishda ommabop top-playlist ko'rsatiladi (sahifada "Manba" yozilgan).
- **Qidiruv** — lotin yoki kirill ("Bojalar" / "Божалар"). Artistni bossangiz uning sahifasi ochiladi.
- **Artist sahifasi** — Songs + albomlar + singllar + kliplar, dublikatsiz. Albom kartasini bossangiz ro'yxat
  shu albomga filtrlanadi.
- Qatorni bosish = belgilash. ▶ — eshitib ko'rish, ⬇ — bittasini yuklash, ⋮ (yoki o'ng tugma) — menyu.
- Pastki panel: "ZIP qilish", "Tartib raqami", "Majburan qayta yuklash", "Tanlanganlarni yuklash", "Hammasini yuklash".
- **YouTube** — video qidiruv va kategoriyalar (Musiqa, Yangi kliplar, Podkastlar...). Bir xil qo'shiq turli
  kanallarda bo'lsa, faqat bittasi qoladi: eng ko'p ko'rilgani (teng bo'lsa — uzunrog'i). Kartani bossangiz video
  ilova ichida ochiladi (F — to'liq ekran, Probel — pauza, "Keyingi videolar"). Pastki panelda format:
  Video (sifat 2160…360, MP4/WEBM/MKV) yoki Faqat audio (MP3/M4A/OPUS/FLAC/WAV, bitreyt) yoki Original.
- **Havoladan yuklash** — Instagram, TikTok, Pinterest, VK, Odnoklassniki, Facebook, X, Snapchat, SoundCloud,
  YouTube playlist va yt-dlp qo'llaydigan boshqa saytlar havolalarini qo'ying (bir nechtasini birdan ham bo'ladi),
  "Tahlil qilish" → kerakli fayllarni belgilang → format tanlang → yuklang. Video, audio va rasm (Pinterest/Instagram).
  Qidiruv maydoniga havola qo'ysangiz ham shu bo'limga o'tadi.
- **Yuklashlar** — navbat, progress, xatolar ro'yxati, "Xatolarni qayta urinish", "Papkani ochish", tarix.
  Har qatorda ⏸/▶ (to'xtatish/davom ettirish), tepada "Hammasini to'xtatish", "Hammasini davom ettirish",
  "Hammasini bekor qilish". To'xtatilganda chala fayl saqlanadi, bekor qilinganda o'chadi.
- **Navbat yo'qolmaydi** — navbat doim `%APPDATA%\MusicYukla\queue.json` ga yoziladi. Dastur yopilsa, majburan
  o'chirilsa yoki kompyuter o'chsa, keyingi ochilishda tugallanmaganlar qolgan joyidan davom etadi (yt-dlp `.part`
  faylidan; MP3 ga aylantirish uzilsa faqat shu qadam qayta bajariladi). To'xtatilganlar to'xtatilgan holda qoladi.
  Chala fayllar: `%LOCALAPPDATA%\MusicYukla\partial`, 7 kundan eskilari o'chiriladi.
- **Internet uzilsa** — element "Internet kutilmoqda" bo'ladi va aloqa qaytgach o'zi davom etadi (har 15–30 s
  tekshiriladi, kompyuter uyqudan uyg'onganda darhol). Haqiqiy xatolar (video o'chirilgan, havola yo'q) — "xato".
- **Ovozni tenglash** — barcha audio yuklashlar (MP3/M4A/OPUS/FLAC/WAV) bir xil balandlikda: EBU R128, -14 LUFS,
  true peak -1 dB. Bitreyt, teglar va muqova saqlanadi; videolarga qo'llanmaydi.
- **Bildirishnoma** — partiya tugaganda, oyna orqada bo'lsa, Windows bildirishnomasi ("Bojalar: 12 ta tayyor,
  1 ta xato"); bosilsa "Yuklashlar" ochiladi.
- **Sozlamalar** — papka, til, mavzu, MP3 sifati, parallel soni (standart: protsessor oqimlari / 2, 2 dan 6 gacha), "Ochilganda davom ettirish", "Ovozni tenglash", "Bildirishnoma", "Windows bilan birga ishga tushish" (kichraytirilgan holda; o'chirishda installer yozuvni olib tashlaydi), standart holatlar, kirill→lotin (eski magnitolalar uchun),
  brauzer cookie'lari (Instagram/yopiq videolar uchun), yt-dlp ni yangilash.

Fayllar: `Musiqa\MusicYukla\<Artist>\Artist - Qo'shiq.mp3` yoki `Musiqa\MusicYukla\<Artist>.zip`.
Sozlamalar va tarix: `%APPDATA%\MusicYukla\`. Xatolar logi: `%APPDATA%\MusicYukla\error.log`.

## YouTube ishlamay qolsa

YouTube tez-tez o'zgaradi. Ilova yt-dlp yangilanishini har 24 soatda jim tekshiradi (ochiq turganida ham;
Sozlamalarda o'chirsa bo'ladi). Yuklash "Sign in to confirm", "nsig", "HTTP 403" yoki "Requested format is not
available" xatosini bersa, yuqorida "Yangilash" taklifi chiqadi. Yangi versiya yuklangach "Qayta ishga tushirish"
tugmasi chiqadi (yangi versiya `%APPDATA%\MusicYukla\ytdlp\` ga tushadi, .exe ni qayta yig'ish shart emas).
Qo'lda: Sozlamalar → "Hozir yangilash".

Ko'p yuklashda YouTube "HTTP 429" yoki "Sign in to confirm" desa, ilova o'sha partiyada bir vaqtdagi yuklashlarni 2 taga
tushiradi, hamma 30–60 s kutadi va qo'shiq 3 martagacha qayta uriniladi.
"Bot emasligingizni tasdiqlang" yoki Instagram "kirish kerak" desa: Sozlamalar → "Brauzer cookie'lari" da
o'sha saytga kirgan brauzerni tanlang (Chrome/Edge ochiq bo'lsa cookie o'qilmasligi mumkin — Firefox ishonchliroq).

## Dasturchilar uchun

```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt pytest
python main.py
python -m pytest tests            # nom tozalash, dublikat, ffmpeg/ID3, ZIP, navbat, ⏸/▶, internet, tenglash
python tests\real\rt_kill.py      # haqiqiy jarayon sinovlari (tests\real\README.md)
python tests\smoke_ui.py shots    # interfeys (soxta ma'lumot bilan) + skrinshotlar
```

Tuzilma: `app/` — mantiq (ytm.py qidiruv/artist/chart, downloader.py yuklash/ZIP, textutil.py nom tozalash,
models.py dublikat filtri, history.py, updater.py, i18n.py, queue_store.py navbat fayli, autostart.py, errors.py
xato turlari), `ui/` — PySide6 interfeys (notifier.py bildirishnoma), `tests/` — sinovlar. Ish jurnali: `PROGRESS.md`.

Eslatma: faqat o'zingiz huquqiga ega bo'lgan yoki shaxsiy foydalanishga ruxsat etilgan kontentni yuklang.
