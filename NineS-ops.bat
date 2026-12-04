@echo off
REM 1.6.0 guard: inside a version folder (NineS_vX.Y.Z) this launcher does nothing.
for %%I in ("%~dp0.") do set "VFOLDER_NAME=%%~nxI"
if /i "%VFOLDER_NAME:~0,7%"=="NineS_v" (
  echo [NineS] %VFOLDER_NAME% is a version folder. Nothing in it is meant to be started directly.
  echo         NineS is started, stopped and updated from its home folder, the NineS folder next to this one.
  exit /b 0
)
REM Backup way to run the NineS Ops line: a Claude Code terminal session that receives your
REM Discord messages. Only needed if DMs to NineS Ops get no answer through the Claude app.
REM Leave this window open; close it to take the ops line offline.
cd /d "%~dp0"
where claude >nul 2>nul
if errorlevel 1 (
  echo Claude Code isn't installed on this PC yet. Install it, then run this again:
  echo     powershell -c "irm https://claude.ai/install.ps1 ^| iex"
  echo Then inside Claude Code, once:  /plugin install discord@claude-plugins-official
  pause
  exit /b 1
)
REM Claudia always answers with the cheapest model (Haiku).
claude --model haiku --channels plugin:discord@claude-plugins-official
pause
