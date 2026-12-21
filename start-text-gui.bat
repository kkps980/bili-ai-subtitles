@echo off
chcp 65001 >nul
setlocal
title Video to Text - Local Web GUI
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
  echo [ERROR] Python environment is missing. Run scripts\setup-backend.ps1 first.
  pause
  exit /b 1
)

echo Starting the local video-to-text web page...
echo It will open in your default browser. Keep this window open; press Ctrl+C to stop.
"backend\.venv\Scripts\python.exe" "backend\videopack\webgui.py" --open %*
if errorlevel 1 pause
endlocal
