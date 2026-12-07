@echo off
rem YuklaPro: Windows 10/11 da bitta .exe yig'ish.
rem Talab: Python 3.11+ (python.org dan, "Add to PATH" belgilangan) va internet.
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 goto :nopython

if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 goto :err
call ".venv\Scripts\activate.bat"

echo [1/5] Kutubxonalar o'rnatilmoqda...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
if errorlevel 1 goto :err

if not exist bin mkdir bin

echo [2/5] ffmpeg (shared: ffmpeg va ffprobe bitta DLL to'plamini ishlatadi)...
rem eski statik ffmpeg (DLL'siz, har biri ~105 MB) bo'lsa - shared yig'maga almashtiriladi
if exist "bin\ffmpeg.exe" if exist "bin\avcodec-*.dll" goto :ffok
if exist "bin\ffmpeg.exe" if exist "bin\.ffmpeg-static" goto :ffok
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\fetch_ffmpeg.ps1" -Bin bin
if not exist "bin\ffmpeg.exe" goto :noffmpeg
:ffok
"bin\ffmpeg.exe" -hide_banner -encoders 2>nul | findstr /C:"libmp3lame" >nul
if errorlevel 1 goto :nolame

echo [3/5] deno (YouTube uchun JavaScript yechuvchi)...
if exist "bin\deno.exe" goto :denook
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; $u='https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip'; for ($i=1; $i -le 3; $i++) { & curl.exe -fL --connect-timeout 30 --speed-limit 51200 --speed-time 30 --max-time 300 -s -o 'bin\deno.zip' $u; if ($LASTEXITCODE -eq 0) { break } }; if ($LASTEXITCODE -ne 0) { Invoke-WebRequest -Uri $u -OutFile 'bin\deno.zip' -TimeoutSec 300 }; Expand-Archive -Force 'bin\deno.zip' 'bin'; Remove-Item -Force 'bin\deno.zip'"
if not exist "bin\deno.exe" echo   OGOHLANTIRISH: deno yuklanmadi. .exe usiz ham yig'iladi, lekin ba'zi videolar yuklanmasligi mumkin.
:denook

for /f "usebackq delims=" %%v in (`python -c "from app.paths import APP_VERSION; print(APP_VERSION)"`) do set "APPVER=%%v"
echo [4/5] PyInstaller: dist\YuklaPro\ va dist\YuklaPro-Portable.exe yig'ilmoqda...
rem eski 1.0.0 dagi bitta fayl nomi chalkashtirmasin
if exist "dist\YuklaPro.exe" del /q "dist\YuklaPro.exe"
pyinstaller --noconfirm --clean YuklaPro.spec
if errorlevel 1 goto :err
rem manifest.json: har faylning SHA256 - ilova ichidagi yangilanish faqat o'zgarganlarini yuklaydi
python tools\make_update.py manifest dist\YuklaPro %APPVER%
if errorlevel 1 goto :err

echo.
echo TAYYOR: %cd%\dist\YuklaPro\YuklaPro.exe  (papka - installer uchun)
echo TAYYOR: %cd%\dist\YuklaPro-Portable.exe  (bitta fayl - istalgan kompyuterga ko'chirib ishga tushirish mumkin)

rem CI sinovi (windows-tests.yml): installer kerak emas
if defined YUKLAPRO_NO_INSTALLER exit /b 0
echo [5/5] Inno Setup: o'rnatuvchi (installer) yig'ilmoqda...
call :findiscc
if not defined ISCC (
    where winget >nul 2>nul && winget install -e --id JRSoftware.InnoSetup --silent --accept-package-agreements --accept-source-agreements
    call :findiscc
)
if not defined ISCC (
    echo   OGOHLANTIRISH: Inno Setup topilmadi, installer yig'ilmadi. https://jrsoftware.org/isdl.php
    pause
    exit /b 0
)
"%ISCC%" /Q /DAppVersion=%APPVER% installer.iss
if errorlevel 1 goto :err
echo TAYYOR: %cd%\dist\YuklaPro-Setup-%APPVER%.exe
pause
exit /b 0

:findiscc
set "ISCC="
for %%p in ("%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe") do if not defined ISCC if exist "%%~p" set "ISCC=%%~p"
if not defined ISCC for /f "delims=" %%p in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%p"
exit /b 0

:nopython
echo Python 3.11 yoki yangisi topilmadi. https://www.python.org/downloads/ dan o'rnating ("Add python.exe to PATH" ni belgilang).
pause
exit /b 1
:noffmpeg
echo ffmpeg yuklab bo'lmadi. ffmpeg.exe ni qo'lda bin\ papkasiga qo'ying va build.bat ni qayta ishga tushiring.
pause
exit /b 1
:nolame
echo bin\ffmpeg.exe da libmp3lame yo'q. Boshqa ffmpeg build (masalan gyan.dev "essentials") qo'ying.
pause
exit /b 1
:err
echo XATO: yig'ish to'xtadi. Yuqoridagi xabarni o'qing.
pause
exit /b 1
