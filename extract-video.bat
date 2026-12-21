@echo off
chcp 65001 >nul
setlocal
title Video Content Extractor
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
  echo [ERROR] Python environment is missing. Run scripts\setup-backend.ps1 first.
  pause
  exit /b 1
)

if "%~1"=="" (
  set /p "URL=请输入视频链接（粘贴后回车）: "
  if not defined URL (
    echo No URL entered.
    pause
    exit /b 1
  )
  "backend\.venv\Scripts\python.exe" "extract_video.py" "%URL%" --open
) else (
  "backend\.venv\Scripts\python.exe" "extract_video.py" %* --open
)

if errorlevel 1 (
  echo.
  echo Extraction failed. Read the message above.
  pause
)
endlocal
