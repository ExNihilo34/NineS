# Set up Claudia, the NineS ops line: a second Discord bot that relays your DMs to Claude on this PC,
# so you can ask Claude to check logs, fix code and restart NineS from your phone.
#  1. Installs Bun (the Discord skill runs on it) if it's missing
#  2. Saves the Claudia bot token (asked for here, never shown or sent anywhere)
#  3. Locks the bot to YOU only (your Discord ID is read from NineS's .env)
# NineS itself is not touched. Safe to run again.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$StateDir = Join-Path $env:USERPROFILE ".claude\channels\discord"
$EnvFile = Join-Path $StateDir ".env"
$AccessFile = Join-Path $StateDir "access.json"
$Utf8 = New-Object System.Text.UTF8Encoding($false)   # no BOM: the skill can't read files with one

function Read-DotEnv([string]$Path) {
    $vals = @{}
    if (Test-Path $Path) {
        foreach ($line in [IO.File]::ReadAllLines($Path)) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
                $vals[$Matches[1]] = $Matches[2].Trim().Trim('"').Trim("'")
            }
        }
    }
    return $vals
}

Write-Host ""
Write-Host "== Claudia (NineS ops line) setup ==" -ForegroundColor Cyan

# --- 1. Bun ---------------------------------------------------------------
$bunDir = Join-Path $env:USERPROFILE ".bun\bin"
if (-not (Get-Command bun -ErrorAction SilentlyContinue) -and -not (Test-Path (Join-Path $bunDir "bun.exe"))) {
    Write-Host "Installing Bun (official installer from bun.sh)..."
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://bun.sh/install.ps1 | iex"
    if (-not (Test-Path (Join-Path $bunDir "bun.exe"))) {
        Write-Host "X  Bun didn't install. Check your internet connection and run this again." -ForegroundColor Red
        exit 1
    }
}
# Make sure Bun is on your user PATH so the Claude app can find it.
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($userPath -split ';') -notcontains $bunDir) {
    [Environment]::SetEnvironmentVariable("Path", ($userPath.TrimEnd(';') + ";" + $bunDir), "User")
}
Write-Host "OK Bun is installed" -ForegroundColor Green

# --- 2. Your Discord ID (from NineS's settings) ------------------------------
$nineS = Read-DotEnv (Join-Path $Root ".env")
$myId = $nineS["DISCORD_DEFAULT_USER_ID"]
if (-not ($myId -match '^\d{15,22}$')) {
    Write-Host "X  Couldn't find your Discord user ID (DISCORD_DEFAULT_USER_ID) in NineS's .env." -ForegroundColor Red
    exit 1
}

# --- 3. Bot token ---------------------------------------------------------
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$existing = Read-DotEnv $EnvFile
$token = $null
if ($existing["DISCORD_BOT_TOKEN"]) {
    $keep = Read-Host "A Claudia token is already saved. Keep it? (Y/n)"
    if ($keep -notmatch '^[nN]') { $token = $existing["DISCORD_BOT_TOKEN"] }
}
while (-not $token) {
    Write-Host ""
    Write-Host "Paste the token of the NEW Claudia bot (Developer Portal > your Claudia app > Bot > Reset Token)."
    Write-Host "Right-click pastes. Nothing will show while you paste; press Enter after."
    $sec = Read-Host "Token" -AsSecureString
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)).Trim().Trim('"')
    if ($plain.Length -lt 50 -or $plain -notmatch '^[A-Za-z0-9_\-\.]+$') {
        Write-Host "!  That doesn't look like a bot token. Try again." -ForegroundColor Yellow
    } elseif ($plain -eq $nineS["DISCORD_BOT_TOKEN"]) {
        Write-Host "!  That's NineS's own token. The ops line needs its own bot, or both would answer every message." -ForegroundColor Yellow
    } else {
        $token = $plain
    }
}
# Keep any other settings in the file; write Unix line endings (the skill ignores lines ending in CR).
$existing["DISCORD_BOT_TOKEN"] = $token
$envText = (($existing.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Value)" }) -join "`n") + "`n"
[IO.File]::WriteAllText($EnvFile, $envText, $Utf8)
# Only your Windows account may read the token file.
icacls $EnvFile /inheritance:r /grant:r "$($env:USERNAME):(F)" | Out-Null
Write-Host "OK Token saved (only your Windows account can read it)" -ForegroundColor Green

# --- 4. Lock access to you only -------------------------------------------
$access = [ordered]@{ dmPolicy = "allowlist"; allowFrom = @(); groups = @{}; pending = @{} }
if (Test-Path $AccessFile) {
    try {
        $old = [IO.File]::ReadAllText($AccessFile) | ConvertFrom-Json
        foreach ($p in $old.PSObject.Properties) { $access[$p.Name] = $p.Value }
    } catch { Write-Host "!  Old access.json was unreadable; starting fresh." -ForegroundColor Yellow }
}
$access["dmPolicy"] = "allowlist"
$access["allowFrom"] = @(@($access["allowFrom"]) + $myId | Where-Object { $_ } | Select-Object -Unique)
$access["pending"] = @{}

# --- 5. Server channels: #zapp and #nines (when @mentioned), #claudia (every message) ----
# Looked up by name with the Claudia bot's own token. Only YOU can trigger it in any of them.
$wanted = [ordered]@{ "zapp" = $true; "nines" = $true; "claudia" = $false }   # name = requireMention
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$hdr = @{ Authorization = "Bot $token" }
$ua = "DiscordBot (https://github.com/anthropics/claude-plugins-official, 1.0)"  # PS 5.1 rejects User-Agent in -Headers
$groups = @{}
if ($access["groups"]) {
    foreach ($p in ([pscustomobject]$access["groups"]).PSObject.Properties) { $groups[$p.Name] = $p.Value }
}
$found = @{}
try {
    # PS 5.1 returns JSON arrays as one object; ForEach-Object unrolls them.
    $guilds = @((Invoke-RestMethod -Uri "https://discord.com/api/v10/users/@me/guilds" -Headers $hdr -UserAgent $ua) | ForEach-Object { $_ })
    $guild = $guilds | Where-Object { $_.name -match '^agents$' } | Select-Object -First 1
    if (-not $guild -and $guilds.Count -eq 1) { $guild = $guilds[0] }
    if (-not $guild) {
        Write-Host "!  The Claudia bot isn't in your Agents server yet. Invite it (see the instructions Claude gave you), then run this again." -ForegroundColor Yellow
    } else {
        $chans = @((Invoke-RestMethod -Uri "https://discord.com/api/v10/guilds/$($guild.id)/channels" -Headers $hdr -UserAgent $ua) | ForEach-Object { $_ })
        foreach ($name in $wanted.Keys) {
            $alts = @($name); if ($name -eq "nines") { $alts += "9s" }   # #9s before the NineS rename
            $c = $chans | Where-Object { $_.type -eq 0 -and $alts -contains $_.name } | Select-Object -First 1
            if ($c) { $found[$name] = $c.id }
        }
    }
} catch {
    Write-Host "!  Couldn't reach Discord with that token ($($_.Exception.Message)). Is it the right token?" -ForegroundColor Yellow
}
foreach ($name in $wanted.Keys) {
    if ($found[$name]) {
        $groups[$found[$name]] = [ordered]@{ requireMention = $wanted[$name]; allowFrom = @($myId) }
        $mode = if ($wanted[$name]) { "answers when you @mention it" } else { "answers every message from you" }
        Write-Host "OK #$name : $mode" -ForegroundColor Green
    } else {
        Write-Host "!  #$name not found in the Agents server (create it or check the name, then run this again)" -ForegroundColor Yellow
    }
}
$access["groups"] = $groups
[IO.File]::WriteAllText($AccessFile, ($access | ConvertTo-Json -Depth 6), $Utf8)
Write-Host "OK Locked to your Discord account only (nobody else can trigger it)" -ForegroundColor Green

Write-Host ""
Write-Host "All set. Last step: fully QUIT the Claude app (right-click its tray icon > Quit)" -ForegroundColor Cyan
Write-Host "and open it again so it picks up Bun and the token. Then tell Claude it's done."
