# Install NineS as a background task on Windows:
#  - starts automatically when you sign in, with no window
#  - restarts itself if it crashes, and when you use /restart in Discord
#  - keeps the PC from going to sleep while NineS runs
# Logs: logs\nines.log   Remove: uninstall_service_windows.bat
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$TaskName = "NineS Travel Companion"
$Py = Join-Path $Root ".venv\Scripts\pythonw.exe"
$Loop = Join-Path $PSScriptRoot "service_loop.ps1"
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

if (-not (Test-Path $Py)) {
    Write-Host "X  Python environment not found. Run NineS.bat once first (it sets everything up)." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Host "X  .env is missing. Copy it over from the Mac (it holds your keys)." -ForegroundColor Red
    exit 1
}
$running = Get-NineSPython
# Remove the task from before the 9S -> NineS rename, if it's still there.
$legacy = Get-ScheduledTask -TaskName "9S Travel Companion" -ErrorAction SilentlyContinue
if ($legacy) {
    Write-Host "Removing the old '9S Travel Companion' task..."
    Stop-ScheduledTask -TaskName "9S Travel Companion" -ErrorAction SilentlyContinue
    @(Get-NineSLoop) + @(Get-NineSPython) |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Unregister-ScheduledTask -TaskName "9S Travel Companion" -Confirm:$false
    $running = $null
}
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($running -and -not $existing) {
    Write-Host "!  NineS is already running in a window. Close it (Ctrl+C) first, then run this again." -ForegroundColor Yellow
    exit 1
}
if ($existing) {
    Write-Host "Updating the existing NineS task..."
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    $running | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Loop`"" `
    -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "NineS AI travel companion (Discord bot + phone GPS server)" | Out-Null
Start-ScheduledTask -TaskName $TaskName

Start-Sleep -Seconds 8
$ok = Get-NineSPython
if ($ok) {
    Write-Host "OK  NineS is running in the background and will start every time you sign in." -ForegroundColor Green
} else {
    Write-Host "!  The task is installed but NineS isn't running yet. Check logs\nines.log and logs\service.err.log" -ForegroundColor Yellow
}
Write-Host "   Live log:  Get-Content `"$Root\logs\nines.log`" -Wait -Tail 30"
Write-Host "   Stop:      uninstall_service_windows.bat"
