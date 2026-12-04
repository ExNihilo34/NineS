# Restart NineS without any prompts (used by Claude on the NineS Ops line; you can run it too).
#   powershell -NoProfile -ExecutionPolicy Bypass -File windows\restart_nines.ps1
# Normal: ends the NineS process; the background loop starts it again with the latest code.
# If the loop itself is gone, it restarts the whole background task instead.
$Root = Split-Path -Parent $PSScriptRoot
$TaskName = "NineS Travel Companion"
if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { $TaskName = "9S Travel Companion" }  # before the rename

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $task) {
    "NineS's background task isn't installed. Run install_service_windows.bat once."
    exit 1
}
$loop = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match 'service_loop\.ps1' }
$py = Get-CimInstance Win32_Process -Filter "Name like 'python%.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'run\.py' }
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
    $new = Get-CimInstance Win32_Process -Filter "Name like 'python%.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'run\.py' -and $oldPids -notcontains $_.ProcessId }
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
