# Haqiqiy sinovlar (8-band)

Haqiqiy `main.py` jarayoni, alohida APPDATA/LOCALAPPDATA va lokal Range server bilan. Har biri o'zi tozalaydi.

```
.venv\Scripts\python.exe tests\real\rt_kill.py      # majburiy o'ldirish -> .part qolgan joyidan (baytlar)
.venv\Scripts\python.exe tests\real\rt_net.py       # server uziladi -> "Internet kutilmoqda" -> qaytgach davom
.venv\Scripts\python.exe tests\real\rt_pause.py     # ⏸ -> yopish -> qayta ochish -> to'xtatilgan qoladi -> ▶
.venv\Scripts\python.exe tests\real\rt_restart.py   # yt-dlp'dan keyin "Qayta ishga tushirish" navbatni yo'qotmaydi
.venv\Scripts\python.exe tests\real\rt_youtube.py   # haqiqiy YouTube: 10 qo'shiq, yopib-ochish (internet kerak)
```
`app_driver.py` haqiqiy oynadagi haqiqiy tugmalarni (⏸/▶, "Qayta ishga tushirish") bosadi.
