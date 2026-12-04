@echo off
REM 1.6.0 guard: inside a version folder (NineS_vX.Y.Z) this launcher does nothing.
for %%I in ("%~dp0.") do set "VFOLDER_NAME=%%~nxI"
if /i "%VFOLDER_NAME:~0,7%"=="NineS_v" (
  echo [NineS] %VFOLDER_NAME% is a version folder. Nothing in it is meant to be started directly.
  echo         NineS is started, stopped and updated from its home folder, the NineS folder next to this one.
  exit /b 0
)
@echo off & copy /y "%~dp0windows\rename_to_nines.ps1" "%TEMP%\rename_to_nines.ps1" >nul & cd /d "%TEMP%" & powershell -NoProfile -ExecutionPolicy Bypass -File "%TEMP%\rename_to_nines.ps1" -Root "%~dp0." & pause & exit /b
REM ^ Everything runs from the line above (from a temporary copy), so this folder can be renamed while it runs.
REM Double-click once to rename 9S to NineS on this PC: stops it, renames the folder, starts it again.
