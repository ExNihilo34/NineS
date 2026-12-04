@echo off
REM 1.6.0 guard: inside a version folder (NineS_vX.Y.Z) this launcher does nothing.
for %%I in ("%~dp0.") do set "VFOLDER_NAME=%%~nxI"
if /i "%VFOLDER_NAME:~0,7%"=="NineS_v" (
  echo [NineS] %VFOLDER_NAME% is a version folder. Nothing in it is meant to be started directly.
  echo         NineS is started, stopped and updated from its home folder, the NineS folder next to this one.
  exit /b 0
)
REM Heartbeat patch check for NineS (2026-11-08). Steps, all logged to logs\claude_heartbeat_check.txt:
REM   1. compile run.py, bot.py, heartbeat.py
REM   2. run debug_session.py (NineS's own offline test suite; all phases must pass)
REM   3. only if both passed: restart NineS with windows\restart_nines.ps1 (about 15 s off Discord)
REM Nothing is restarted if a check fails. Originals are in _backup_before_claude\heartbeat\.
cd /d "%~dp0"
if not exist logs mkdir logs
set "LOG=logs\claude_heartbeat_check.txt"
set PYTHONUTF8=1
echo === NineS heartbeat check %date% %time% === > "%LOG%"
echo [1/3] compile >> "%LOG%"
.venv\Scripts\python.exe -m py_compile run.py bot.py heartbeat.py >> "%LOG%" 2>&1
if errorlevel 1 (echo COMPILE FAILED - nothing restarted >> "%LOG%" & goto show)
echo compile OK >> "%LOG%"
echo [2/3] debug_session.py >> "%LOG%"
.venv\Scripts\python.exe debug_session.py >> "%LOG%" 2>&1
if errorlevel 1 (echo DEBUG SESSION FAILED - nothing restarted >> "%LOG%" & goto show)
echo debug session OK >> "%LOG%"
echo [3/3] restart >> "%LOG%"
powershell -NoProfile -ExecutionPolicy Bypass -File windows\restart_nines.ps1 >> "%LOG%" 2>&1
echo restart script exit code %errorlevel% >> "%LOG%"
timeout /t 20 /nobreak >nul
if exist health.json (echo health.json present: >> "%LOG%" & type health.json >> "%LOG%" & echo. >> "%LOG%") else (echo health.json NOT present yet >> "%LOG%")
:show
echo === done %date% %time% === >> "%LOG%"
type "%LOG%"
pause
