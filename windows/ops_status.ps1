# Quick health report for NineS, safe to run any time (read-only).
# Used by Claude on the NineS Ops line; you can run it too:
#   powershell -NoProfile -ExecutionPolicy Bypass -File windows\ops_status.ps1
param([int]$Lines = 30)
$Root = Split-Path -Parent $PSScriptRoot
$TaskName = "NineS Travel Companion"
if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { $TaskName = "9S Travel Companion" }  # before the rename

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
$loop = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match 'service_loop\.ps1' }
$py = Get-CimInstance Win32_Process -Filter "Name like 'python%.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'run\.py' }

"Background task : " + $(if ($task) { $task.State } else { "NOT INSTALLED" })
"Restart loop    : " + $(if ($loop) { "running (pid $($loop.ProcessId -join ', '))" } else { "not running" })
"NineS process      : " + $(if ($py) { "running (pid $($py.ProcessId -join ', '), started $($py[0].CreationDate))" } else { "NOT RUNNING" })
try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:8765/health" -TimeoutSec 5
    "Web server      : OK " + ($h | ConvertTo-Json -Compress -Depth 4)
} catch { "Web server      : not answering ($($_.Exception.Message))" }

function Show-Tail([string]$Name) {
    $f = Join-Path $Root "logs\$Name"
    if (Test-Path $f) {
        ""
        "--- last $Lines lines of logs\$Name ---"
        # Hide anything that looks like a secret before printing.
        Get-Content $f -Tail $Lines -ErrorAction SilentlyContinue | ForEach-Object {
            $_ -replace '(?i)(token|key|secret|password)(["'':= ]+)[^\s"''&,]+', '$1$2[hidden]' `
               -replace '[A-Za-z0-9_\-]{24,}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{20,}', '[hidden-token]' `
               -replace 'sk-ant-[A-Za-z0-9_\-]+', '[hidden-key]' `
               -replace 'AIza[0-9A-Za-z_\-]{30,}', '[hidden-key]'
        }
    }
}
Show-Tail "service.err.log"
Show-Tail "nines.log"
