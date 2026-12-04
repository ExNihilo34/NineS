@echo off
REM 1.6.0 guard: inside a version folder (NineS_vX.Y.Z) this launcher does nothing.
for %%I in ("%~dp0.") do set "VFOLDER_NAME=%%~nxI"
if /i "%VFOLDER_NAME:~0,7%"=="NineS_v" (
  echo [NineS] %VFOLDER_NAME% is a version folder. Nothing in it is meant to be started directly.
  echo         NineS is started, stopped and updated from its home folder, the NineS folder next to this one.
  exit /b 0
)
REM Double-click to run NineS in the background on Windows (starts at sign-in, auto-restarts).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\install_service.ps1"
pause
