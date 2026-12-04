# Stop the NineS background task and remove it.
# Removes the task under its current name and its name from before the 9S -> NineS rename.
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
$task = $null
foreach ($TaskName in @("NineS Travel Companion", "9S Travel Companion")) {
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($t) {
        $task = $t
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    }
}
# Stop the hidden loop and NineS itself (this install's only).
@(Get-NineSLoop) + @(Get-NineSPython) |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if ($task) { Write-Host "NineS background task stopped and removed." } else { Write-Host "NineS background task wasn't installed." }
Write-Host "You can run NineS in a window again with NineS.bat"
