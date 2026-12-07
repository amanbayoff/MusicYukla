# YuklaPro — AI yordamchilar uchun yo'riqnoma (AGENTS.md = CLAUDE.md, mazmuni bir xil)

## Loyiha nima qiladi
Windows ilovasi (PySide6): YouTube Music'dan artist qo'shiqlarini MP3 (320 kbps, ID3v2.3, muqova) qilib yuklaydi,
YouTube video/audio va havolalardan (TikTok, Instagram, Pinterest...) yuklaydi. "YouTube" bo'limi va musiqa
pleeri - ichki brauzer (Qt WebEngine, `ui\web.py`). yt-dlp, ytmusicapi, ffmpeg, mutagen.
Navbat diskda saqlanadi (yopilsa/o'chsa davom etadi), ⏸/▶, "Internet kutilmoqda", ovozni tenglash (-14 LUFS),
Windows bildirishnomasi, autostart. Versiya: `app\paths.py` APP_VERSION (hozir 1.5.1).

## Papkalar va asosiy fayllar
- `main.py` — kirish nuqtasi, `--selftest`, `--resume`, `--minimized`, qayta ishga tushirish (`perform_restart`).
- `app\downloader.py` — navbat dvigateli (`DownloadManager`, `Item`, `Batch`), MP3/audio kodlash, loudnorm, teglar.
- `app\media.py` — YouTube qidiruv, havola tahlili, video/audio/rasm yuklash (`process_media`).
- `app\queue_store.py` — `%APPDATA%\YuklaPro\queue.json` (atomik), chala fayllar `%LOCALAPPDATA%\YuklaPro\partial`.
- `app\errors.py` — xato tasnifi: `is_network`, `is_throttle`, `is_outdated`, `friendly`.
- `app\power.py` — hammasi yuklangach uxlatish/o'chirish.
- `app\selfupdate.py` — dastur ichidagi delta yangilanish (manifest.json, patch, fayllarni almashtirish);
  `ui\app_update.py` holati, `tools\make_update.py` relizda update.json va patch'larni yasaydi.
- `app\sponsorblock.py` (SponsorBlock API), `app\ytm.py` (YouTube Music), `config.py` (sozlamalar), `history.py`, `updater.py` (yt-dlp yangilash),
  `autostart.py` (HKCU Run), `i18n.py` (barcha matnlar uz/ru), `models.py`, `textutil.py`, `paths.py`.
- `ui\` — oynalar: `main_window.py`, `downloads_page.py`, `settings_page.py`, `web.py` (ichki brauzer: `BrowserPage`,
  musiqa pleeri dvigateli `WebAudio` + nazoratchi, reklama bloklash/SponsorBlock skripti, kirish kukilari),
  `player.py`, `mediakeys.py` (media tugmalar), `notifier.py` (bildirishnoma, tray menyu)...
- `tests\` — pytest + `smoke_ui.py`; `tests\real\` — haqiqiy jarayon sinovlari.
- `tools\fetch_ffmpeg.ps1` — shared ffmpeg yuklash. `YuklaPro.spec` — PyInstaller. `installer.iss` — Inno Setup.
- `PROGRESS.md` — ish jurnali va holat. `CHANGELOG.md` — versiyalar tarixi (GitHub Release tavsifi shundan,
  `tools\release_notes.py`; o'zgarsa `release-notes.yml` eski relizlarni ham yangilaydi).

## Yig'ish
`build.bat`: venv + requirements -> `bin\` ga ffmpeg (shared) va deno -> PyInstaller (`dist\YuklaPro\` papka va
`dist\YuklaPro-Portable.exe`) -> Inno Setup (`dist\YuklaPro-Setup-<versiya>.exe`; topilmasa winget bilan o'rnatadi).

## Testlar (har o'zgarishdan keyin)
```
.venv\Scripts\python.exe -m pytest tests -q
set QT_QPA_PLATFORM=offscreen & set MUSICYUKLA_NO_FIRSTRUN=1 & .venv\Scripts\python.exe tests\smoke_ui.py
dist\YuklaPro\YuklaPro.exe --selftest        (yonida selftest.txt, oxirida NATIJA: OK)
.venv\Scripts\python.exe tests\real\rt_kill.py   (va rt_net, rt_pause, rt_restart, rt_youtube — tests\real\README.md)
```
Bulut sessiyasida (Linux, "YuklaPro" muhiti `.venv` ni o'zi tayyorlaydi; .exe/selftest bu yerda yo'q):
```
.venv/bin/python -m pytest tests -q
QT_QPA_PLATFORM=offscreen MUSICYUKLA_NO_FIRSTRUN=1 .venv/bin/python tests/smoke_ui.py
```
Testlar haqiqiy %APPDATA% va haqiqiy Run kalitiga tegmaydi (APPDATA almashtiriladi, `MUSICYUKLA_RUN_KEY`).

## Ish qoidalari
- Boshlashdan oldin `PROGRESS.md` va `git log --oneline -20`, `git status` ni o'qi; xotiraga tayanma.
- Band/vazifa: `[ ]` -> `[~]` -> testlar o'tsa `[x]` + 1-3 qator izoh + commit. Testlar o'tmagan kodni commit qilma.
- Ikki marta tuzalmasa: PROGRESS.md ga "TO'XTADI: sabab" yoz va foydalanuvchiga ayt.
- Interfeys matnlari faqat o'zbek va rus tilida, faqat `app\i18n.py` orqali. Dizayn: mavjud uslub, qorong'i/yorug' mavzu.
- Har yangi funksiyaga test.
- Har commitdan keyin `git push` (repo: github.com/amanbayoff/YuklaPro, private).
- Reliz: versiyani oshir (`app\paths.py`, `installer.iss`) va `CHANGELOG.md` ga foydalanuvchi tilida bo'lim yoz
  (reliz tavsifi shundan olinadi; testda tekshiriladi) -> commit + `main` ga push. GitHub Actions "Release" o'zi
  ishga tushadi (APP_VERSION o'zgarsa), Windows serverda yig'adi, selftest qiladi va GitHub Release chiqaradi.
  Qo'lda: Actions -> Release -> Run workflow. Foydalanuvchi `main` ga to'g'ridan-to'g'ri push qilishga ruxsat bergan.

## Ma'lum muammolar va cheklovlar
- YouTube tez-tez o'zgaradi: yt-dlp ilova ichidan yangilanadi (`%APPDATA%\YuklaPro\ytdlp\`).
- Haqiqiy uyqu rejimi, Wi-Fi uzilishi, YouTube 429 faqat simulyatsiya bilan sinalgan; bildirishnoma ekranda qo'lda tekshirilmagan.
- Tinch yozuvlarda tenglash sekin (+~13 s, dinamik loudnorm); odatiy qo'shiqda +0.7-0.9 s.
- Portable .exe har ochilishda butun dasturni %TEMP% ga ochadi (1.5.0 dan ichki brauzer bilan kattaroq); installer tezroq.
- Ichki brauzer: haqiqiy youtube.com va musiqa pleeri (yashirin sahifa) faqat Windows'da qo'lda tekshiriladi; testlar
  lokal soxta sahifada (`tests\test_web.py`, smoke). Linux/root'da `QTWEBENGINE_DISABLE_SANDBOX=1` kerak (testlar o'zi qo'yadi).
- GitHub yuklashlari ba'zan osilib qoladi: build.bat'da vaqt cheklovi va qayta urinish bor.
- Kukilar: Brave/Chrome/Edge/Opera kukilarini yt-dlp Windows'da o'qiy olmaydi (App-Bound Encryption, "Failed to decrypt
  with DPAPI"). Ishonchli yo'l - `app\cookies.py`: cookies.txt fayli (yoki Firefox). Sozlamalarda "Tekshirish" bor.
- Offscreen skrinshotlarda shrift yo'q (kvadratlar) — bu normal.