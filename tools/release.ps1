# GitHub Releases ga yangi versiya chiqarish.
# Ishlatish (loyiha papkasida):  powershell -ExecutionPolicy Bypass -File tools\release.ps1 [-Notes izoh.md]
# Talab: git va GitHub CLI (gh auth login qilingan), Python, Inno Setup (build.bat o'zi o'rnatadi).
# Qadamlar: versiya (app\paths.py APP_VERSION) -> git toza va push qilinganmi -> build.bat -> selftest ->
#           SHA256SUMS.txt -> "v<versiya>" relizi: Setup + Portable + SHA256SUMS.txt.
param([string]$Notes = "")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:Path = "C:\Program Files\Git\cmd;C:\Program Files\GitHub CLI;" + $env:Path

$ver = (Select-String app\paths.py -Pattern 'APP_VERSION = "([^"]+)"').Matches[0].Groups[1].Value
$tag = "v$ver"
Write-Host "Versiya: $ver"

if (git status --porcelain) { throw "Commit qilinmagan o'zgarishlar bor. Avval commit qiling." }
git fetch -q origin
if ((git rev-parse HEAD) -ne (git rev-parse "@{u}")) { throw "Commitlar GitHub'ga push qilinmagan. Avval: git push" }
gh release view $tag 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { throw "$tag relizi allaqachon bor. app\paths.py va installer.iss da versiyani oshiring." }

Write-Host "Yig'ilmoqda (5-10 daqiqa)..."
cmd /c "build.bat < nul" | Select-String "TAYYOR|XATO"
$setup = "dist\MusicYukla-Setup-$ver.exe"
$portable = "dist\MusicYukla-Portable.exe"
if (-not (Test-Path $setup)) { throw "$setup yig'ilmadi" }

Remove-Item dist\MusicYukla\selftest.txt -ErrorAction SilentlyContinue
$p = Start-Process dist\MusicYukla\MusicYukla.exe -ArgumentList "--selftest" -PassThru -Wait
$res = Get-Content dist\MusicYukla\selftest.txt -Encoding utf8 | Select-Object -Last 1
Remove-Item dist\MusicYukla\selftest.txt -ErrorAction SilentlyContinue
if ($p.ExitCode -ne 0 -or $res -ne "NATIJA: OK") { throw "Selftest o'tmadi: $res" }

$sums = "dist\SHA256SUMS.txt"
Get-FileHash $setup, $portable -Algorithm SHA256 |
    ForEach-Object { "{0} *{1}" -f $_.Hash.ToLower(), (Split-Path $_.Path -Leaf) } |
    Set-Content $sums -Encoding ascii

$noteArgs = if ($Notes) { @("--notes-file", $Notes) } else { @("--generate-notes") }
gh release create $tag $setup $portable $sums --target (git rev-parse HEAD) --title "MusicYukla $ver" --latest @noteArgs
Write-Host "TAYYOR: $(gh release view $tag --json url --jq .url)"
