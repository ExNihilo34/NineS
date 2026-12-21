# Restart NineS without any prompts (used by Claude on the NineS Ops line; you can run it too).
#   powershell -NoProfile -ExecutionPolicy Bypass -File windows\restart_nines.ps1
# Normal: ends the NineS process; the background loop starts it again with the latest code (the
# version folder named in CURRENT). If the loop itself is gone, or with -Full (used by the installer
# when the loop script changed), it restarts the whole background task instead.
param([switch]$Full)
$Root = Split-Path -Parent $PSScriptRoot
# Only THIS install's processes: Python from this folder's .venv running run.py (plus the interpreter that the
# venv's launcher starts), and this folder's own service_loop.ps1. Another app's "python run.py", or another
# agent's restart loop, is never touched.
function Get-NineSPython {
    $venv = (Join-Path $Root ".venv") + "\"
    $all = @(Get-CimInstance Win32_Process -Filter "Name like 'python%.exe'" -ErrorAction SilentlyContinue)
    $mine = @($all | Where-Object { $_.CommandLine -match 'run\.py' -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($venv, [System.StringComparison]::OrdinalIgnoreCase) })
    $ids = @($mine | ForEach-Object { $_.ProcessId })
    $mine + @($all | Where-Object { $ids -contains $_.ParentProcessId -and $ids -notcontains $_.ProcessId })
}
function Get-NineSLoop {
    $loopPath = Join-Path $Root "windows\service_loop.ps1"
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($loopPath, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 }
}
$TaskName = "NineS Travel Companion"
if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { $TaskName = "9S Travel Companion" }  # before the rename

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $task) {
    "NineS's background task isn't installed. Run install_service_windows.bat once."
    exit 1
}
$loop = Get-NineSLoop
if ($Full -and $loop) {
    $loop | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    $loop = $null
}
$py = Get-NineSPython
$oldPids = @($py | ForEach-Object { $_.ProcessId })

if ($loop) {
    "Stopping NineS (pid $($oldPids -join ', ')); the restart loop will bring it back in about 10 seconds..."
    $py | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
} else {
    "Restart loop wasn't running; restarting the whole background task..."
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    $py | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
    Start-ScheduledTask -TaskName $TaskName
}

# Wait up to 45 s for a NEW NineS process and its web server.
$deadline = (Get-Date).AddSeconds(45)
$new = $null
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 3
    $new = Get-NineSPython | Where-Object { $oldPids -notcontains $_.ProcessId }
    if ($new) {
        try { Invoke-RestMethod -Uri "http://127.0.0.1:8765/health" -TimeoutSec 3 | Out-Null; break } catch {}
    }
}
if ($new) {
    "OK NineS restarted (pid $($new.ProcessId -join ', '))."
} else {
    "!  NineS hasn't come back after 45 seconds. Check: windows\ops_status.ps1"
    exit 1
}
