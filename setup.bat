@echo off
rem Check this PC and install what DubThai needs (opens the setup window).
rem  setup.bat console  = same steps in this window (for developers)
cd /d "%~dp0"
if /i "%1"=="console" (
  powershell -NoProfile -ExecutionPolicy Bypass -File installer\setup.ps1 -Console
  pause
) else (
  start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File installer\setup.ps1
)
