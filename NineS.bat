: << 'POLYGLOT_EOF'
@echo off
REM 1.6.0 guard: inside a version folder (NineS_vX.Y.Z) this launcher does nothing.
for %%I in ("%~dp0.") do set "VFOLDER_NAME=%%~nxI"
if /i "%VFOLDER_NAME:~0,7%"=="NineS_v" (
  echo [NineS] %VFOLDER_NAME% is a version folder. Nothing in it is meant to be started directly.
  echo         NineS is started, stopped and updated from its home folder, the NineS folder next to this one.
  exit /b 0
)
REM ============================================================================
REM NineS.bat — Unified Executable AI Travel Companion (Windows .bat + macOS/Linux)
REM ============================================================================
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set PYTHONUTF8=1

if not exist ".venv\Scripts\python.exe" (
    echo [NineS] Creating Python virtual environment ^(.venv^)...
    where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
    if not exist ".venv\Scripts\python.exe" (
        echo [NineS] Couldn't create .venv. Install Python 3.11+ from https://www.python.org/downloads/windows/
        echo      and tick "Add python.exe to PATH" during setup, then run NineS.bat again.
        pause
        exit /b 1
    )
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)
REM Use the venv's Python directly (keeps working even if this folder is moved or renamed).
set "PY=.venv\Scripts\python.exe"

(schtasks /Query /TN "NineS Travel Companion" /FO LIST 2>nul & schtasks /Query /TN "9S Travel Companion" /FO LIST 2>nul) | find "Running" >nul
if not errorlevel 1 (
    echo [NineS] NineS is already running as a background task.
    echo      Live log: powershell Get-Content logs\nines.log -Wait -Tail 30
    echo      Stop it with uninstall_service_windows.bat to run it here instead.
    exit /b 0
)

if not exist ".env" (
    copy .env.example .env
    echo [NineS] Initialized .env from .env.example.
)

if "%~1"=="--debug" (
    echo [NineS] Running NineS Autonomous Debugging ^& Stress-Test Session...
    "%PY%" debug_session.py
    exit /b %ERRORLEVEL%
)

echo [NineS] Launching NineS AI Travel Companion ^(Discord Bot + Phone GPS Server^)...
"%PY%" run.py %*
exit /b %ERRORLEVEL%
POLYGLOT_EOF

# ============================================================================
# macOS / Linux Execution Block (Run via ./NineS.bat or ./NineS.bat --debug)
# ============================================================================
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "🛰️  [NineS] Unified Launcher active in: $SCRIPT_DIR"

if [ ! -x ".venv/bin/python3" ]; then
    echo "📦 [NineS] Creating Python virtual environment (.venv)..."
    python3 -m venv .venv
    .venv/bin/python3 -m pip install --upgrade pip
    .venv/bin/pip install -r requirements.txt
fi

if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "⚙️  [NineS] Initialized .env from .env.example."
fi

if [ "${1:-}" = "--debug" ]; then
    echo "🔍 [NineS] Running NineS Autonomous Debugging & Stress-Test Session..."
    exec .venv/bin/python3 debug_session.py "${@:2}"
fi

if launchctl print "gui/$(id -u)/com.nines.travel-companion" >/dev/null 2>&1; then
    echo "ℹ️  [NineS] NineS is already running as a background service."
    echo "    Live log: tail -f logs/nines.log   Stop it first with ./uninstall_service.sh to run it here."
    exit 0
fi

echo "🚀 [NineS] Starting NineS (Discord Bot + Phone GPS Server on port 8765)..."
exec .venv/bin/python3 run.py "$@"
