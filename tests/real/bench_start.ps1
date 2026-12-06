param([string]$Exe, [int]$Runs = 4, [int]$IdleSec = 15)
# Oyna paydo bo'lguncha vaqt (ms) va 15 s dan keyingi xotira. 1-ishga tushirish = "sovuq" (yig'ish/o'rnatishdan keyin birinchi),
# qolganlari = "issiq". Natija: CSV qatorlari.
$env:MUSICYUKLA_NO_FIRSTRUN = "1"
$name = [IO.Path]::GetFileNameWithoutExtension($Exe)
Get-Process $name -ErrorAction SilentlyContinue | Stop-Process -Force -Confirm:$false
Start-Sleep 2
for ($i = 1; $i -le $Runs; $i++) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process $Exe -PassThru
    $ms = -1
    while ($sw.ElapsedMilliseconds -lt 60000) {
        $w = Get-Process $name -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle }
        if ($w) { $ms = $sw.ElapsedMilliseconds; break }
        Start-Sleep -Milliseconds 15
    }
    Start-Sleep $IdleSec
    $procs = Get-Process $name -ErrorAction SilentlyContinue
    $ws = ($procs | Measure-Object WorkingSet64 -Sum).Sum / 1MB
    $priv = ($procs | Measure-Object PrivateMemorySize64 -Sum).Sum / 1MB
    "{0},{1},{2:N0},{3:N0},{4}" -f $i, $ms, $ws, $priv, $procs.Count
    $procs | Stop-Process -Force -Confirm:$false
    Start-Sleep 3
}
