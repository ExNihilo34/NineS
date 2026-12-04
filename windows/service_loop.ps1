# Runs NineS over and over: if it crashes or you use /restart in Discord, it comes back
# 10 seconds later with the latest code. Started hidden by the "NineS Travel Companion"
# scheduled task (see install_service_windows.bat).
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:NINES_SERVICE = "1"      # tells NineS it's the background service (/restart allowed)
$env:PYTHONUTF8 = "1"         # emoji-safe output on Windows
$Py = Join-Path $Root ".venv\Scripts\pythonw.exe"   # pythonw = no console window
New-Item -ItemType Directory -Force -Path (Join-Path $Root "logs") | Out-Null
$Crash = Join-Path $Root "logs\service.err.log"       # restarts and problems (kept)
$StdErr = Join-Path $Root "logs\service.stderr.log"   # Python's error output from the last run

while ($true) {
    if (-not (Test-Path $Py)) {
        Add-Content $Crash "$(Get-Date -Format s) .venv missing: run NineS.bat once to create it."
        Start-Sleep -Seconds 60
        continue
    }
    $p = Start-Process -FilePath $Py -ArgumentList "run.py" -WorkingDirectory $Root `
        -NoNewWindow -PassThru -Wait -RedirectStandardError $StdErr
    Add-Content $Crash "$(Get-Date -Format s) NineS exited with code $($p.ExitCode); restarting in 10s"
    Start-Sleep -Seconds 10
}
