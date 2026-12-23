# Runs NineS over and over: if it crashes or you use /restart in Discord, it comes back
# 10 seconds later with the latest code. Started hidden by the "NineS Travel Companion"
# scheduled task (see install_service_windows.bat).
#
# WHICH code runs is decided by the CURRENT file in this folder (the "home" folder). An installer
# (tools\install_nines.py) writes the name of a version folder into it (for example "NineS_v2.0.0",
# a folder next to this one); a rollback writes the old name back. No CURRENT file, or a folder
# that is missing, means this folder's own code runs.
# A version folder is prepared before it starts: it gets a copy of this folder's .env (kept in
# sync), and its data, logs and proposals folders are junctions (links) to the ones here, so
# switching versions never loses or splits the live data. health.json is written inside the
# folder that is running; the installer watches that file after an install.
# Anything copied into a version folder by a build that is in the way is moved to its
# _to_delete folder; nothing is deleted.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:NINES_SERVICE = "1"      # tells NineS it's the background service (/restart allowed)
$env:PYTHONUTF8 = "1"         # emoji-safe output on Windows
$Py = Join-Path $Root ".venv\Scripts\pythonw.exe"   # pythonw = no console window
New-Item -ItemType Directory -Force -Path (Join-Path $Root "logs") | Out-Null
$Crash = Join-Path $Root "logs\service.err.log"       # restarts and problems (kept)
$StdErr = Join-Path $Root "logs\service.stderr.log"   # Python's error output from the last run

function Get-CodeRoot {
    # The folder whose run.py should run: the one CURRENT names when it exists, else this folder.
    $file = Join-Path $Root "CURRENT"
    if (Test-Path -LiteralPath $file) {
        $name = Get-Content -LiteralPath $file -Raw -ErrorAction SilentlyContinue
        if ($name) { $name = $name.Trim() }
        if ($name) {
            if ([System.IO.Path]::IsPathRooted($name)) { $candidate = $name }
            else { $candidate = Join-Path (Split-Path -Parent $Root) $name }
            if (Test-Path -LiteralPath (Join-Path $candidate "run.py")) {
                return (Resolve-Path -LiteralPath $candidate).Path
            }
            Add-Content $Crash "$(Get-Date -Format s) CURRENT names '$name' but there is no run.py there; running this folder's own code instead."
        }
    }
    return $Root
}

function Prepare-VersionFolder([string]$CodeRoot) {
    # Give a version folder the live .env and the shared data/logs/proposals folders (junctions to this folder).
    if ($CodeRoot -eq $Root) { return }
    $src = Join-Path $Root ".env"
    $dst = Join-Path $CodeRoot ".env"
    if (Test-Path -LiteralPath $src) {
        $copy = -not (Test-Path -LiteralPath $dst)
        if (-not $copy) {
            $copy = (Get-Item -LiteralPath $src).LastWriteTimeUtc -gt (Get-Item -LiteralPath $dst).LastWriteTimeUtc
        }
        if ($copy) { Copy-Item -LiteralPath $src -Destination $dst -Force }
    }
    $park = Join-Path $CodeRoot "_to_delete"
    foreach ($name in @("data", "logs", "proposals")) {
        $target = Join-Path $Root $name
        $link = Join-Path $CodeRoot $name
        if (-not (Test-Path -LiteralPath $target)) { New-Item -ItemType Directory -Force -Path $target | Out-Null }
        if (Test-Path -LiteralPath $link) {
            $item = Get-Item -LiteralPath $link -Force
            if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { continue }   # already a link
            # A real folder copied in by the build: park it (never delete), then link.
            New-Item -ItemType Directory -Force -Path $park | Out-Null
            $parked = Join-Path $park ("{0}-{1}" -f $name, (Get-Date -Format "yyyyMMdd-HHmmss"))
            Move-Item -LiteralPath $link -Destination $parked -Force
            Add-Content $Crash "$(Get-Date -Format s) moved $link to $parked (replaced by a link to $target)"
        }
        New-Item -ItemType Junction -Path $link -Target $target | Out-Null
        Add-Content $Crash "$(Get-Date -Format s) linked $link -> $target"
    }
}

while ($true) {
    if (-not (Test-Path $Py)) {
        Add-Content $Crash "$(Get-Date -Format s) .venv missing: run NineS.bat once to create it."
        Start-Sleep -Seconds 60
        continue
    }
    $CodeRoot = Get-CodeRoot
    try { Prepare-VersionFolder $CodeRoot }
    catch { Add-Content $Crash "$(Get-Date -Format s) could not prepare $CodeRoot - $($_.Exception.Message)" }
    Add-Content $Crash "$(Get-Date -Format s) starting NineS from $CodeRoot"
    # 3.15.1: wait for NineS itself. "-Wait" also waits for everything NineS started, and its connection to the
    # Oracle computer (ssh) outlives it on purpose: after a crash or /restart the loop then waited for hours.
    $p = Start-Process -FilePath $Py -ArgumentList "run.py" -WorkingDirectory $CodeRoot `
        -NoNewWindow -PassThru -RedirectStandardError $StdErr
    $null = $p.Handle          # without this the exit code is lost
    $p.WaitForExit()
    Add-Content $Crash "$(Get-Date -Format s) NineS exited with code $($p.ExitCode); restarting in 10s"
    Start-Sleep -Seconds 10
}
