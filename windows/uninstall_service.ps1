# Stop the NineS background task and remove it.
# Removes the task under its current name and its name from before the 9S -> NineS rename.
$task = $null
foreach ($TaskName in @("NineS Travel Companion", "9S Travel Companion")) {
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($t) {
        $task = $t
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    }
}
# Stop the hidden loop and NineS itself.
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'service_loop\.ps1' -or ($_.Name -like 'python*' -and $_.CommandLine -match 'run\.py') } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if ($task) { Write-Host "NineS background task stopped and removed." } else { Write-Host "NineS background task wasn't installed." }
Write-Host "You can run NineS in a window again with NineS.bat"
