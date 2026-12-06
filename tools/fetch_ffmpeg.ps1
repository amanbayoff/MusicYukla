# ffmpeg + ffprobe ni "shared" yig'ma sifatida bin\ ga yuklaydi: ikkalasi bitta DLL to'plamini (avcodec, avformat...)
# ishlatadi. Afzal manba: BtbN FFmpeg-Builds, eng yangi release "win64-gpl-shared" (zip, libmp3lame bor).
# Bo'lmasa: BtbN master shared, oxirida gyan.dev statik "essentials" (eski usul, DLL'siz).
# Ishlatish: powershell -NoProfile -ExecutionPolicy Bypass -File tools\fetch_ffmpeg.ps1 -Bin bin
param([string]$Bin = "bin")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = "Tls12"

function Get-File([string]$Url, [string]$Out) {
    # GitHub yuklashlari ba'zan 0 baytda osilib qoladi: har urinish 300 s bilan cheklangan, 3 marta
    for ($i = 1; $i -le 3; $i++) {
        Remove-Item $Out -Force -ErrorAction SilentlyContinue
        & curl.exe -fL --connect-timeout 30 --speed-limit 51200 --speed-time 30 --max-time 300 -s -o $Out $Url
        if ($LASTEXITCODE -eq 0 -and (Test-Path $Out) -and (Get-Item $Out).Length -gt 1MB) { return $true }
        Write-Host "  urinish $i bo'lmadi (curl $LASTEXITCODE): $Url"
    }
    try {
        Invoke-WebRequest -Uri $Url -OutFile $Out -TimeoutSec 300 -UseBasicParsing
        return ((Get-Item $Out).Length -gt 1MB)
    } catch { return $false }
}

$sources = @()
try {
    $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest" `
        -Headers @{ "User-Agent" = "MusicYukla-build" } -TimeoutSec 30
    $best = $rel.assets | Where-Object { $_.name -match '^ffmpeg-n(\d+)\.(\d+)-latest-win64-gpl-shared-[\d.]+\.zip$' } |
        Sort-Object { [int]($_.name -replace '^ffmpeg-n(\d+)\.(\d+).*', '$1') * 1000 + [int]($_.name -replace '^ffmpeg-n(\d+)\.(\d+).*', '$2') } |
        Select-Object -Last 1
    if ($best) { $sources += $best.browser_download_url }
} catch { Write-Host "  GitHub API: $($_.Exception.Message)" }
$sources += "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl-shared.zip"
$sources += "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"

New-Item -ItemType Directory -Force $Bin | Out-Null
$zip = Join-Path $Bin "ff.zip"
$tmp = Join-Path $Bin "ff"
foreach ($u in $sources) {
    Write-Host "  $u"
    if (-not (Get-File $u $zip)) { continue }
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive -Force $zip $tmp
    $exe = Get-ChildItem -Recurse $tmp -Filter ffmpeg.exe | Select-Object -First 1
    if (-not $exe) { continue }
    # eski (statik yoki boshqa versiya) fayllar aralashmasin
    Get-ChildItem $Bin -File | Where-Object { $_.Name -match '^(ffmpeg|ffprobe)\.exe$|^(avcodec|avformat|avutil|avfilter|avdevice|swscale|swresample|postproc)-\d+\.dll$' } |
        Remove-Item -Force
    Copy-Item $exe.FullName $Bin
    Copy-Item (Join-Path $exe.DirectoryName "ffprobe.exe") $Bin
    Get-ChildItem $exe.DirectoryName -Filter *.dll | Copy-Item -Destination $Bin   # shared bo'lsa DLL'lar
    Remove-Item $tmp, $zip -Recurse -Force
    $dlls = @(Get-ChildItem $Bin -Filter "av*.dll").Count
    $marker = Join-Path $Bin ".ffmpeg-static"
    if ($dlls) { Remove-Item $marker -Force -ErrorAction SilentlyContinue } else { Set-Content $marker "shared yig'ma yuklanmadi" }
    Write-Host ("  OK: " + $(if ($dlls) { "shared yig'ma ($dlls ta av*.dll)" } else { "statik yig'ma" }))
    exit 0
}
Remove-Item $tmp, $zip -Recurse -Force -ErrorAction SilentlyContinue
exit 1
