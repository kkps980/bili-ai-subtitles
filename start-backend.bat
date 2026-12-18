@echo off
chcp 65001 >nul
setlocal
title Bili AI Subtitles - Local Backend
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0backend"

if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] Python environment is missing.
  echo Run scripts\setup-backend.ps1 once in PowerShell first.
  pause
  exit /b 1
)

if not exist "data\models\faster-whisper-small\model.bin" (
  echo [ERROR] Speech model is missing.
  echo Run scripts\setup-model.ps1 once in PowerShell first.
  pause
  exit /b 1
)

echo Starting Bili AI Subtitles backend on http://127.0.0.1:8765 ...
echo Keep this window open while watching Bilibili videos. Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" server.py
if errorlevel 1 (
  echo.
  echo Backend stopped with an error. Read the messages above.
  pause
)
endlocal
