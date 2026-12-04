# One-time move from 9S to NineS on this PC:
#  1. stops the background task (old "9S" name or new "NineS" name)
#  2. moves the old 9S-named files into _to_delete\ (nothing is deleted)
#  3. renames the folder ...\9S to ...\NineS and fixes the Python environment's stored paths
#  4. installs and starts the "NineS Travel Companion" background task from the new folder
# If the folder can't be renamed, NineS is started again where it is, so it's never left offline.
param([Parameter(Mandatory = $true)][string]$Root)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path ($Root.TrimEnd('\', '.'))).Path.TrimEnd('\')
$Parent = Split-Path -Parent $Root
$New = Join-Path $Parent "NineS"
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

Write-Host ""
Write-Host "== Renaming 9S to NineS ==" -ForegroundColor Cyan

# --- 1. Stop the background task -------------------------------------------
foreach ($name in @("9S Travel Companion", "NineS Travel Companion")) {
    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
    }
}
@(Get-NineSLoop) + @(Get-NineSPython) |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
Write-Host "OK Stopped the background task"

# --- 2. Old 9S-named files -> _to_delete\ ------------------------------------
$trash = Join-Path $Root "_to_delete"
$moved = @()
foreach ($pair in @(@("9S.bat", "NineS.bat"), @("9S-ops.bat", "NineS-ops.bat"),
                    @("windows\restart_9s.ps1", "windows\restart_nines.ps1"))) {
    $old = Join-Path $Root $pair[0]; $replacement = Join-Path $Root $pair[1]
    if ((Test-Path $old) -and (Test-Path $replacement)) {
        New-Item -ItemType Directory -Force -Path $trash | Out-Null
        Move-Item -Force $old (Join-Path $trash (Split-Path -Leaf $old))
        $moved += $pair[0]
    }
}
if ($moved) { Write-Host "OK Moved old files to _to_delete\ : $($moved -join ', ')" }

# --- 3. Rename the folder -----------------------------------------------------
$target = $Root
if ((Split-Path -Leaf $Root) -ne "NineS") {
    if (Test-Path $New) {
        Write-Host "!  $New already exists, so the folder stays as $Root." -ForegroundColor Yellow
    } else {
        $ok = $false
        for ($i = 1; $i -le 5 -and -not $ok; $i++) {
            try { Rename-Item -Path $Root -NewName "NineS"; $ok = $true }
            catch { Start-Sleep -Seconds 3 }
        }
        if ($ok) {
            $target = $New
            Write-Host "OK Folder renamed to $New" -ForegroundColor Green
            # The Python environment remembers its folder in a few text files; point them at the new one.
            foreach ($f in @(".venv\pyvenv.cfg", ".venv\Scripts\activate.bat", ".venv\Scripts\Activate.ps1",
                             ".venv\Scripts\activate", ".venv\Scripts\deactivate.bat")) {
                $p = Join-Path $New $f
                if (Test-Path $p) {
                    $text = [IO.File]::ReadAllText($p)
                    $fixed = $text.Replace($Root, $New)
                    if ($fixed -ne $text) { [IO.File]::WriteAllText($p, $fixed, (New-Object System.Text.UTF8Encoding($false))) }
                }
            }
        } else {
            Write-Host "!  Windows wouldn't rename the folder: something has it open (a terminal or Explorer" -ForegroundColor Yellow
            Write-Host "   window inside it, or an editor). Close those and run rename_to_NineS.bat again." -ForegroundColor Yellow
            Write-Host "   Starting NineS again in the old folder for now..." -ForegroundColor Yellow
        }
    }
}

# --- 4. Start NineS from wherever it now lives ----------------------------------
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $target "windows\install_service.ps1")

Write-Host ""
if ($target -eq $New) {
    Write-Host "Done. NineS now lives in $New" -ForegroundColor Cyan
    Write-Host "Tell Claude it's done: Claude needs your OK to open the renamed folder."
}
