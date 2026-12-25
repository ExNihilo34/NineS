# Quick health report for NineS, safe to run any time (read-only: it changes nothing).
#   powershell -NoProfile -ExecutionPolicy Bypass -File windows\ops_status.ps1
#   ... -Brief        only the verdict and the check list, no log lines
#   ... -Lines 120    more log lines (default 30)
# 2.4.0: the verdict comes first ("NineS is OK" or what is wrong and what to do), then one line per check,
# then the newest log lines with anything that looks like a key hidden.
param([int]$Lines = 30, [switch]$Brief, [string]$Root = "")
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$TaskName = "NineS Travel Companion"
if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { $TaskName = "9S Travel Companion" }  # before the rename

$checks = New-Object System.Collections.ArrayList
$advice = New-Object System.Collections.ArrayList
function Add-Check([string]$Level, [string]$Name, [string]$Text, [string]$Fix = "") {
    [void]$checks.Add([pscustomobject]@{ Level = $Level; Name = $Name; Text = $Text })
    if ($Fix -and $Level -ne "OK") { [void]$advice.Add($Fix) }
}

# Only THIS install's processes (Python from this folder's .venv running run.py; this folder's loop script).
$venv = (Join-Path $Root ".venv") + "\"
$allPy = @(Get-CimInstance Win32_Process -Filter "Name like 'python%.exe'" -ErrorAction SilentlyContinue)
$py = @($allPy | Where-Object { $_.CommandLine -match 'run\.py' -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($venv, [System.StringComparison]::OrdinalIgnoreCase) })
$loopPath = Join-Path $Root "windows\service_loop.ps1"
$loop = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($loopPath, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 })
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue

# Which code runs: the version folder named in CURRENT, else this folder.
$codeRoot = $Root
$version = "this folder's own code"
$currentFile = Join-Path $Root "CURRENT"
if (Test-Path -LiteralPath $currentFile) {
    $name = (Get-Content -LiteralPath $currentFile -Raw -ErrorAction SilentlyContinue)
    if ($name) { $name = $name.Trim() }
    if ($name) {
        $candidate = Join-Path (Split-Path -Parent $Root) $name
        if (Test-Path -LiteralPath (Join-Path $candidate "run.py")) { $codeRoot = $candidate; $version = $name }
        else { Add-Check "PROBLEM" "Version" "CURRENT names '$name' but that folder has no run.py" "Write the name of an existing version folder into the CURRENT file, then run windows\restart_nines.ps1." }
    }
}
if ($codeRoot -ne $Root -or -not (Test-Path -LiteralPath $currentFile)) { Add-Check "OK" "Version" $version }

if (-not $task) { Add-Check "PROBLEM" "Background task" "not installed" "Run install_service_windows.bat once." }
elseif ($task.State -eq "Disabled") { Add-Check "PROBLEM" "Background task" "disabled" "Enable the task '$TaskName' in Task Scheduler." }
else { Add-Check "OK" "Background task" "$($task.State)" }

if ($loop.Count -gt 0) { Add-Check "OK" "Restart loop" "running (pid $($loop.ProcessId -join ', '))" }
else { Add-Check "PROBLEM" "Restart loop" "not running, so NineS would not come back after a crash" "Run windows\restart_nines.ps1 (it starts the background task again)." }

if ($py.Count -gt 0) {
    $started = $py[0].CreationDate
    $up = (Get-Date) - $started
    $upText = if ($up.TotalHours -ge 48) { "{0:N0} days" -f $up.TotalDays } elseif ($up.TotalMinutes -ge 90) { "{0:N0} h" -f $up.TotalHours } else { "{0:N0} min" -f $up.TotalMinutes }
    Add-Check "OK" "NineS process" "running for $upText (pid $($py.ProcessId -join ', '))"
} else {
    Add-Check "PROBLEM" "NineS process" "not running" "Run windows\restart_nines.ps1, then look at the log lines below for why it stopped."
}

# The heartbeat file is rewritten about once a minute, only while NineS is connected to Discord.
$healthFile = Join-Path $codeRoot "health.json"
if (Test-Path -LiteralPath $healthFile) {
    try {
        $beat = Get-Content -LiteralPath $healthFile -Raw | ConvertFrom-Json
        $age = [int]((Get-Date).ToUniversalTime() - ([datetime]$beat.ts).ToUniversalTime()).TotalSeconds
        if ($age -le 180) { Add-Check "OK" "Heartbeat" "version $($beat.version), $age s ago" }
        else { Add-Check "PROBLEM" "Heartbeat" "version $($beat.version), last beat $([int]($age / 60)) min ago (NineS is not connected to Discord)" "Wait two minutes (Discord reconnects by itself); if it stays old, run windows\restart_nines.ps1." }
    } catch { Add-Check "WATCH" "Heartbeat" "health.json could not be read just now" }
} else {
    Add-Check "WATCH" "Heartbeat" "no health.json yet (it appears once Discord is connected)"
}

# One slow answer is not an outage: a busy PC can hold a request for seconds. Only three misses in a row count.
function Test-Link([string]$Uri, [int]$Tries = 3, [int]$Seconds = 6, [int]$PauseMs = 1500) {
    for ($n = 1; $n -le $Tries; $n++) {
        try { $null = Invoke-RestMethod -Uri $Uri -TimeoutSec $Seconds; return $n } catch { if ($n -lt $Tries) { Start-Sleep -Milliseconds $PauseMs } }
    }
    return 0
}
$answered = Test-Link "http://127.0.0.1:8765/health"
if ($answered -eq 1) { Add-Check "OK" "Phone link server" "answering on port 8765" }
elseif ($answered) { Add-Check "OK" "Phone link server" "answering on port 8765 (slow just now: it took $answered tries)" }
else {
    Add-Check "PROBLEM" "Phone link server" "not answering on port 8765 (three tries)" "The phone cannot deliver its location until NineS runs again: windows\restart_nines.ps1."
}

$worst = if ($checks | Where-Object Level -eq "PROBLEM") { "PROBLEM" } elseif ($checks | Where-Object Level -eq "WATCH") { "WATCH" } else { "OK" }
$colors = @{ OK = "Green"; WATCH = "Yellow"; PROBLEM = "Red" }
$marks = @{ OK = "[ OK ]"; WATCH = "[look]"; PROBLEM = "[ !! ]" }
$headline = switch ($worst) {
    "OK" { "NineS is OK." }
    "WATCH" { "NineS is running; one thing is worth a look." }
    default { "NineS needs attention." }
}
Write-Host ""
Write-Host ("  " + $headline) -ForegroundColor $colors[$worst]
Write-Host ("  " + ("-" * 62))
foreach ($c in $checks) {
    Write-Host ("  " + $marks[$c.Level] + " ") -ForegroundColor $colors[$c.Level] -NoNewline
    Write-Host ("{0,-18} {1}" -f $c.Name, $c.Text)
}
if ($advice.Count -gt 0) {
    Write-Host ""
    Write-Host "  What to do:"
    $n = 1
    foreach ($a in ($advice | Select-Object -Unique)) { Write-Host ("   {0}. {1}" -f $n, $a); $n++ }
}
Write-Host ""
if ($Brief) { exit $(if ($worst -eq "PROBLEM") { 1 } else { 0 }) }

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
exit $(if ($worst -eq "PROBLEM") { 1 } else { 0 })
